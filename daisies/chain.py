from __future__ import annotations

import json as _json
import keyword
from ast import literal_eval
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from datetime import date, datetime, time
from decimal import Decimal
from difflib import get_close_matches
from enum import Enum
from inspect import getattr_static, isbuiltin, ismethoddescriptor
from math import isfinite
from numbers import Number
from threading import Lock
from typing import Any, TypeVar, overload

from .sniff import isdictlike, isiterable, islistlike, isnestable

T = TypeVar("T")

_MISSING = object()
_UNSET = object()

# What a coercion callable raises when the value it got is the wrong shape for
# it. ValueError alone is not enough: Decimal("abc") raises
# decimal.InvalidOperation (an ArithmeticError), int(float("inf")) raises
# OverflowError, and a callable that reaches into the value — v["amount"],
# v.isoformat() — raises LookupError or AttributeError. Those are all "the
# vendor sent something else", which is exactly what Daisies absorbs.
# Deliberately not a bare Exception: a genuine bug inside a coercion callable
# (a NameError, a RecursionError) should still surface rather than quietly
# turning into the default.
_COERCION_FAILURES = (TypeError, ValueError, ArithmeticError, LookupError, AttributeError)

# String tokens recognized by Chain.value(bool) after stripping whitespace and
# lowercasing. Any other string is treated as a coercion failure instead of
# silently returning True via Python's bool("false").
_BOOL_STRINGS: dict[str, bool] = {
    "true": True,
    "1": True,
    "yes": True,
    "on": True,
    "false": False,
    "0": False,
    "no": False,
    "off": False,
    "": False,
}

# Container and string coercions that would otherwise silently "succeed" on the
# wrong shape (e.g. str({...}) -> Python repr, list("urgent") -> characters,
# list({...}) -> keys, dict([("a", 1)]) -> mapping from a list).
_SEQUENCE_COERCIONS = (list, tuple, set, frozenset)
_BYTE_TYPES = (bytes, bytearray, memoryview)


def _matches_coercion_kind(type_: Callable[[Any], Any], wrapped: Any) -> bool:
    if type_ is str:
        return not isnestable(wrapped) and not isinstance(wrapped, _BYTE_TYPES)
    if any(type_ is candidate for candidate in _SEQUENCE_COERCIONS):
        return islistlike(wrapped) and not isinstance(wrapped, _BYTE_TYPES)
    if type_ is dict:
        return isdictlike(wrapped)
    return True


def _parse_iso_datetime(value: str) -> datetime:
    if value.endswith(("Z", "z")):
        parsed = datetime.fromisoformat(f"{value[:-1]}+00:00")
        if parsed.tzinfo is None:
            raise ValueError
        return parsed
    return datetime.fromisoformat(value)


def _parse_iso_time(value: str) -> time:
    # Python 3.10 does not accept Z; lowercase z needs normalizing too.
    if value.endswith(("Z", "z")):
        value = f"{value[:-1]}+00:00"
    if "Z" in value or "z" in value:
        raise ValueError
    return time.fromisoformat(value)


# The only key types json.dumps will take. Anything else raises TypeError, and
# its `default=` hook is never consulted for keys — see _json_safe.
_JSON_KEY_TYPES = (str, int, float, bool, type(None))

# Ambient strictness, for code that navigates data it did not wrap itself.
# A ContextVar rather than a module global so a strict region stays confined to
# the thread — or the async task — that opened it.
_STRICT: ContextVar[bool] = ContextVar("daisies_strict", default=False)

# An unset context inherits the process default; None explicitly mutes it.
_ON_MISSING: ContextVar[Any] = ContextVar("daisies_on_missing", default=_UNSET)


class _ObserverRegistration:
    __slots__ = ("callback", "active", "previous")

    def __init__(self, callback: Callable[[str], Any] | None) -> None:
        self.callback = callback
        self.active = True
        self.previous: _ObserverRegistration | None = None


# Each registration has its own identity, even when callbacks are identical.
_DEFAULT_ON_MISSING = _ObserverRegistration(None)
_OBSERVER_LOCK = Lock()


class MissingPathError(Exception):
    """Raised for a missing path by strict mode or :meth:`Chain.require`.

    The message includes :meth:`Chain.trace` and, when available, a nearby key
    or the parent type at the first failed hop.
    """


class CoercionError(MissingPathError):
    """Raised in strict mode when a resolved value cannot be converted.

    An explicit ``default`` handles the failure without raising. Catch
    ``MissingPathError`` for either missing paths or failed conversions.
    """


@contextmanager
def strict() -> Iterator[None]:
    """Navigate strictly for the duration of the block.

    Every :class:`Chain` that hasn't pinned its own mode reads this, so it
    works on data someone else wrapped::

        with daisies.strict():
            payload.user.emial.value()  # raises MissingPathError

    Reentrant and scoped to the current thread or async task; leaving the
    block restores whatever was in force before it.
    """
    token = _STRICT.set(True)
    try:
        yield
    finally:
        _STRICT.reset(token)


class _MissingObserver:
    """The handle :func:`on_missing` hands back. See there for what it does."""

    __slots__ = ("_token", "_registration", "_previous")

    def __init__(self, callback: Callable[[str], Any] | None) -> None:
        global _DEFAULT_ON_MISSING
        self._token = None
        self._registration = _ObserverRegistration(callback)
        with _OBSERVER_LOCK:
            self._previous = _DEFAULT_ON_MISSING
            _DEFAULT_ON_MISSING = self._registration

    def _restore_default(self) -> None:
        global _DEFAULT_ON_MISSING
        with _OBSERVER_LOCK:
            self._registration.active = False
            self._registration.previous = self._previous
            # Skip registrations that became scoped while a later handle was
            # being created. Never restore one of those as a process default.
            while not _DEFAULT_ON_MISSING.active:
                _DEFAULT_ON_MISSING = _DEFAULT_ON_MISSING.previous

    def __enter__(self) -> None:
        self._restore_default()
        self._token = _ON_MISSING.set(self._registration.callback)
        return None

    def __exit__(self, *exc_info: Any) -> None:
        if self._token is None:
            self._restore_default()
        else:
            _ON_MISSING.reset(self._token)


def on_missing(callback: Callable[[str], Any] | None) -> _MissingObserver:
    """Call ``callback`` for failed navigation hops and value conversions.

    Daisies survives a field the vendor stopped sending by returning ``None``
    — which also means nobody finds out. This is the signal: register once at
    startup and every miss becomes a countable, loggable event naming the
    field that went away::

        daisies.on_missing(lambda path: metrics.increment("daisies.missing", path))

    The callback receives the failing hop as a string in the same notation
    :meth:`Chain.trace` uses (``"user.address"``, ``"users[3].email"``), so the
    same path always groups together. Only the *first* failure in a chain fires
    — ``data.user.address.city`` with no ``address`` reports ``user.address``
    once, not three misses for one absent field.

    Each failed ``value(type_)`` attempt reports a separate event with the
    conversion name, such as ``"user.age (int)"``, even with a default.

    Strictly observational: it never changes what navigation returns, anything
    the callback raises is swallowed rather than surfacing at the call site,
    and a callback that navigates missing data itself won't re-enter. When no
    observer is registered the cost is a context lookup and a default lookup.

    A bare call sets the process default, including for existing worker threads.
    Pass ``None`` to unregister that default. Callbacks may run concurrently in
    multiple threads and must protect any shared state they update.

    The return value can be used as a context manager instead, overriding the
    default only in the current thread or async context. ``None`` mutes that
    context. Leaving the block restores its previous observer::

        with daisies.on_missing(seen.append):
            ...
    """
    return _MissingObserver(callback)


def _notify_missing(path: tuple[str, ...]) -> None:
    """Hand one failed hop to the registered observer, if there is one."""
    callback = _ON_MISSING.get()
    if callback is _UNSET:
        callback = _DEFAULT_ON_MISSING.callback
    if callback is None:
        return

    # Muting the observer for the duration keeps a callback that navigates
    # missing data of its own from calling itself back.
    token = _ON_MISSING.set(None)
    try:
        callback(_render_path(path))
    except Exception:
        # An observer is a bystander; a broken one must not break the data
        # access it was watching.
        pass
    finally:
        _ON_MISSING.reset(token)


class Chain:
    __slots__ = (
        "_wrapped",
        "_exists",
        "_path",
        "_missed_at",
        "_strict",
        "_view",
        "_pending_missing",
        "_coercion_failed",
        "_missed_parent",
    )

    _wrapped: Any
    _exists: bool
    _path: tuple[str, ...]
    _missed_at: tuple[str, ...] | None
    _strict: bool | None
    _coercion_failed: str | None

    def __init__(self, obj: Any = None, *, strict: bool | None = None) -> None:
        self._exists = obj is not _MISSING
        self._wrapped = None if obj is _MISSING else obj
        # Trace bookkeeping: the steps walked to get here, and the prefix of
        # those steps that first failed to resolve. Freshly wrapping an object
        # makes a root — it has walked nowhere and has nothing to explain.
        self._path = ()
        self._missed_at = None
        self._missed_parent: Any = _UNSET
        # None pins nothing and defers to the ambient ``daisies.strict()``
        # region, if any; True or False pin this chain either way.
        self._strict = strict
        self._view: tuple[Any, str] | Callable[..., Any] | None = None
        self._pending_missing = False
        self._coercion_failed = None

    def _use_as_data(self) -> None:
        """Report an ambiguous method name once its node is used as data."""
        if self._pending_missing:
            self._pending_missing = False
            _notify_missing(self._path)

    def _fail_if_strict(self) -> None:
        """Refuse to hand back a stand-in for a hop that never resolved.

        Only unwrapping goes through here. Navigation itself stays silent so a
        strict chain behaves identically right up to the moment it would have
        quietly substituted ``None``, ``{}``, ``[]``, or ``"null"``.
        """
        self._use_as_data()
        if self._exists:
            return

        strict_here = _STRICT.get() if self._strict is None else self._strict
        if strict_here:
            raise MissingPathError(self.trace() + self._missing_hint())

    def _missing_hint(self) -> str:
        """Inspect only when raising; diagnostics must not break safe navigation."""
        if self._missed_at is None or self._missed_parent is None:
            return ""
        parent = self._missed_parent
        if not isdictlike(parent):
            name = type(parent).__name__
            article = "an" if name[0].lower() in "aeiou" else "a"
            return f" ({_render_path(self._missed_at[:-1])} is {article} {name})"
        try:
            step = self._missed_at[-1]
            key = step[1:] if step.startswith(".") else literal_eval(step[1:-1])
            if isinstance(key, str):
                matches = get_close_matches(key, (key for key in parent.keys() if isinstance(key, str)), n=1)
                if matches:
                    return f" (did you mean {matches[0]!r}?)"
        except Exception:
            # Broken keys() or unusual bracket operands add no hint.
            pass
        return ""

    def __repr__(self) -> str:
        return repr(self._wrapped)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        if self._view is not None:
            if isinstance(self._view, tuple):
                source, name = self._view
                return (lambda: _dict_view(source, name))(*args, **kwargs)
            return self._view(*args, **kwargs)
        self._fail_if_strict()
        if callable(self._wrapped):
            return self._wrapped(*args, **kwargs)

        return self._wrapped

    @overload
    def value(self) -> Any: ...
    @overload
    def value(self, *, default: T) -> Any | T: ...
    @overload
    def value(self, type_: Callable[[Any], T]) -> T | None: ...
    @overload
    def value(self, type_: Callable[[Any], T], *, default: T) -> T: ...

    def value(
        self,
        type_: Callable[[Any], Any] | None = None,
        *,
        default: Any = _UNSET,
    ) -> Any:
        """Unwrap the value, optionally coercing it and defaulting the gaps.

        Naming a ``default`` is how you say an absence is expected, so it is
        honoured even in strict mode; asking for the bare value in a strict
        region raises :class:`MissingPathError` instead.

        A coercion that fails records a trace and notifies ``on_missing`` with
        the path suffixed by its conversion name, e.g. ``user.age (int)``.
        Without an explicit default, strict mode raises :class:`CoercionError`;
        otherwise it falls back. See :data:`_COERCION_FAILURES` for what counts
        as a failure. Built-in ``str``, ``list``, ``tuple``, ``set``,
        ``frozenset``, and ``dict`` coercions also reject mismatched container
        kinds rather than returning a Python repr, string characters, or
        mapping keys. Strings passed to ``value(bool)`` are matched
        case-insensitively (ignoring surrounding whitespace) against
        ``true``/``1``/``yes``/``on`` and ``false``/``0``/``no``/``off``/``""``;
        any other text counts as a coercion failure, while non-strings keep
        Python's ``bool()``. Floats passed to ``value(Decimal)`` are converted
        via ``Decimal(str(value))`` so JSON numbers preserve their decimal
        representation instead of their binary float expansion, while ``int``,
        ``str``, and ``Decimal`` inputs stay on the verbatim path. Strings
        passed to ``value(datetime)`` or ``value(date)`` are parsed via
        ``datetime.fromisoformat()`` after normalizing a trailing ``Z``/``z`` to
        ``+00:00`` (taking ``.date()`` for ``date``). Strings passed to
        ``value(time)`` use ``time.fromisoformat()`` with the same suffix
        normalization. Invalid text follows the coercion failure rules;
        non-string inputs stay on the verbatim path. If a class conversion
        fails but the value is already an instance of that class, return it
        unchanged without reporting a failure. Successful conversions still run normally.
        A ``type_``
        that is not callable at all is a bug in the calling code, not a shape
        the data arrived in, so it raises :class:`TypeError` — even for a
        missing node, and before strict mode gets a say.
        """
        if type_ is not None and not callable(type_):
            raise TypeError(
                f".value() takes a callable to coerce with, got {type_!r}; "
                f"to supply a default write .value(default={type_!r})"
            )
        self._use_as_data()
        has_default = default is not _UNSET
        if not has_default:
            self._fail_if_strict()
            default = None
        wrapped = self._wrapped
        if wrapped is None:
            return default
        if type_ is None:
            return wrapped
        self._coercion_failed = None
        try:
            if type_ is bool and isinstance(wrapped, str):
                return _BOOL_STRINGS[wrapped.strip().lower()]
            if type_ is Decimal and isinstance(wrapped, float):
                return Decimal(str(wrapped))
            if (type_ is datetime or type_ is date) and isinstance(wrapped, str):
                parsed = _parse_iso_datetime(wrapped)
                return parsed.date() if type_ is date else parsed
            if type_ is time and isinstance(wrapped, str):
                return _parse_iso_time(wrapped)
            if not _matches_coercion_kind(type_, wrapped):
                raise TypeError
            return type_(wrapped)
        except _COERCION_FAILURES:
            if isinstance(type_, type) and isinstance(wrapped, type_):
                return wrapped
            # Diagnostics must not introduce a new exception when a caller's
            # converter metadata or the value's repr cannot be read.
            try:
                name = getattr(type_, "__name__", type(type_).__name__)
                if not isinstance(name, str):
                    name = type(type_).__name__
            except Exception:
                name = type(type_).__name__
            try:
                value_repr = repr(wrapped)
            except Exception:
                value_repr = "<unrepresentable>"
            self._coercion_failed = f"{name}({value_repr}) failed"
            # Notify after recording the failure so observers can inspect it.
            # A conversion is a distinct event from a missing navigation hop.
            _notify_missing((_render_path(self._path) + f" ({name})",))
            strict_here = _STRICT.get() if self._strict is None else self._strict
            if strict_here and not has_default:
                raise CoercionError(self.trace()) from None
            return default

    def json(self, indent: int | None = None, **kwargs: Any) -> str:
        """Serialize the wrapped value to a JSON string.

        Never raises: a missing or ``None`` wrapped value serializes to
        ``"null"``. Dates and times use ISO format, sets become arrays, and
        enums use their values. Other unsupported values use their string
        form rather than raising ``TypeError``. Pass your own ``default=`` to
        override these conversions. With ``cls=``, the encoder's ``default``
        runs first; values it refuses with ``TypeError`` get the same
        conversions. An explicit ``default=`` takes precedence over ``cls=``.
        Unsupported dict keys keep their string fallback — see
        :func:`_json_safe`, which also covers data that refers back to
        itself. With ``allow_nan=False``, non-finite floats (``NaN``,
        ``Infinity``, ``-Infinity``) degrade to ``null`` as values and to
        their string form as dict keys rather than raising ``ValueError``.
        Extra keyword arguments are forwarded to
        :func:`json.dumps`, so ``chain.json(indent=2, sort_keys=True)`` works.
        """
        self._fail_if_strict()
        builtin_default = "default" not in kwargs
        unwrap_defaults = False
        if builtin_default:
            encoder_cls = kwargs.get("cls")
            if encoder_cls is None:
                kwargs["default"] = _json_default
                unwrap_defaults = True
            else:
                # Use the configured encoder instance so its default method
                # can read options such as indent and ensure_ascii.
                repair = {
                    "stringify_keys": bool(kwargs.get("sort_keys")),
                    "skipkeys": bool(kwargs.get("skipkeys")),
                    "allow_nan": bool(kwargs.get("allow_nan", True)),
                    "unwrap_defaults": True,
                }

                class FallbackEncoder(encoder_cls):
                    def default(self, obj: Any) -> Any:
                        try:
                            return super().default(obj)
                        except TypeError:
                            parent_default = super().default

                            def enum_default(value: Any) -> Any:
                                try:
                                    return parent_default(value)
                                except TypeError:
                                    return _json_default(value)

                            def set_default(value: Any) -> Any:
                                try:
                                    return parent_default(value)
                                except TypeError:
                                    return value

                            # Converted containers may hold keys or cycles
                            # the encoder would reject, so repair them too.
                            return _json_safe(
                                _json_default(obj), enum_default=enum_default, set_default=set_default, **repair
                            )

                kwargs["cls"] = FallbackEncoder
        try:
            return _json.dumps(self._wrapped, indent=indent, **kwargs)
        except (TypeError, ValueError):
            # Four shapes refuse to serialize before `default=` ever gets a
            # look in: a key that isn't a string or number, mixed key types
            # under `sort_keys=True`, non-finite floats under
            # `allow_nan=False`, and data that refers back to itself.
            # Repairing those and trying once more keeps the promise at the
            # door while costing the ordinary payload nothing.
            return _json.dumps(
                _json_safe(
                    self._wrapped,
                    stringify_keys=bool(kwargs.get("sort_keys")),
                    skipkeys=bool(kwargs.get("skipkeys")),
                    allow_nan=bool(kwargs.get("allow_nan", True)),
                    unwrap_defaults=unwrap_defaults,
                ),
                indent=indent,
                **kwargs,
            )

    def dict(self) -> dict[Any, Any]:
        """Return the wrapped value as a plain ``dict``.

        Includes public object fields, without copying nested values.
        Returns an empty dict when the wrapped value has no fields, keeping
        with the library's never-raise philosophy.
        """
        self._fail_if_strict()
        if isdictlike(self._wrapped):
            return dict(self._wrapped)

        return _object_fields(self._wrapped)

    def list(self) -> list[Any]:
        """Return the wrapped value as a plain ``list``.

        Returns an empty list when the wrapped value isn't list-like — strings
        and dicts don't count — keeping with the never-raise philosophy.
        """
        self._fail_if_strict()
        if islistlike(self._wrapped):
            return list(self._wrapped)

        return []

    def exists(self) -> bool:
        """Return whether navigation resolved to a value.

        Falsy values and an explicit ``None`` still exist. Only a failed key,
        index, or attribute lookup is missing.
        """
        self._use_as_data()
        return self._exists

    def is_missing(self) -> bool:
        """Return whether navigation failed to resolve this node."""
        self._use_as_data()
        return not self._exists

    def require(self) -> Chain:
        """Raise for a missing path; otherwise return this same node.

        Checks presence only: explicit ``None`` and other falsy values pass.
        Strictness stays unchanged, so later fields can still be optional.
        """
        self._use_as_data()
        if not self._exists:
            raise MissingPathError(self.trace() + self._missing_hint())
        return self

    def fallback(self, fallback: Any, *, on_none: bool = False) -> Chain:
        """Use ``fallback`` when missing, or also when null with ``on_none=True``.

        The fallback may be another :class:`Chain` or a plain value. The
        result always remains wrapped so navigation can continue.
        """
        self._use_as_data()
        if self._exists and not (on_none and self._wrapped is None):
            return self

        if isinstance(fallback, Chain):
            return fallback

        replacement = Chain(fallback)
        # A literal fallback is a fresh root with no path to report, but it is
        # still part of this navigation, so it keeps the mode it was pinned to.
        replacement._strict = self._strict
        return replacement

    def pluck(self, *keys: Any) -> Chain:
        """Return a wrapped dict of just ``keys``, skipping the ones that aren't there.

        A whitelist projection for building a small outbound payload out of a
        big, untrusted one::

            >>> Chain({"id": 7, "email": "a@b.c", "secret": "x"}).pluck("id", "email").dict()
            {'id': 7, 'email': 'a@b.c'}

        Keys come back in the order you asked for them. A key that is absent is
        skipped rather than filled in with ``None``, so a present-but-null
        field stays distinguishable from one that was never sent. Each skipped
        key notifies ``on_missing`` with its bracket path off the source node.
        The projection still resolves, including in strict mode. In
        keeping with the never-raise philosophy, a missing node or a value that
        has no public fields plucks to an empty dict — in a strict region, plucking
        off a hop that never resolved raises instead. The result stays wrapped,
        so it composes straight into ``.dict()``, ``.json()``, or further
        navigation.
        """
        source = self.dict()
        picked: dict[Any, Any] = {}
        for key in keys:
            try:
                if key in source:
                    picked[key] = source[key]
                    continue
            except TypeError:
                # An unhashable key can never be in a mapping. Skipping it keeps
                # the promise that navigation never raises at the caller.
                pass
            self._navigate(f"[{key!r}]", _MISSING)

        return self._navigate(f".pluck({', '.join(repr(key) for key in keys)})", picked)

    def trace(self) -> str:
        """Explain in one line how navigation got here, and where it stopped.

        Built for dropping straight into a log line when a chain came back
        empty and you need to know which hop was to blame::

            >>> Chain({"user": {}}).user.address.city.trace()
            'user.address.city: missing at user.address'

        A node that resolved reports the path it walked instead, and an
        explicit ``None`` says so, so a key that is present but null stays
        distinguishable from one that was never there. A failed hop past
        ``None`` also names the null parent. Tracing is pure
        bookkeeping and never changes what navigation returns. On this same
        node, the last attempted conversion adds its failure until another
        conversion succeeds; navigation and bare reads leave the value intact.
        """
        path = _render_path(self._path)
        null_parent = ""
        if self._missed_at is not None and self._missed_parent is None:
            null_parent = f" ({_render_path(self._missed_at[:-1])} is None)"
        if self._missed_at == self._path:
            # The very hop you asked for is the one that failed; naming it
            # twice would just pad the log line.
            return f"{path}: missing{null_parent}"
        if self._missed_at is not None:
            return f"{path}: missing at {_render_path(self._missed_at)}{null_parent}"
        if self._wrapped is None:
            return f"{path}: resolved (None)"
        if self._coercion_failed is not None:
            return f"{path}: resolved, but {self._coercion_failed}"

        return f"{path}: resolved"

    def tree(self, *, max_depth: int = 6, max_items: int = 50) -> str:
        """Render the *shape* of the wrapped data as a terse, copy-pasteable tree.

        Tuned for exploring an unfamiliar payload rather than dumping every
        value: it shows keys, value types, list lengths, and a sample primitive
        at each leaf. Lists of dicts show their first element as a representative
        rather than every item. Deep or wide structures are truncated via
        ``max_depth`` and ``max_items``.

        Returns the tree as a string, so you typically ``print`` it::

            >>> print(Chain({"user": {"name": "Ada", "age": 36}}).tree())
            dict
            └─ user: dict
               ├─ name: str = 'Ada'
               └─ age: int = 36

        Never raises on odd input, in keeping with the library's philosophy.
        """
        self._use_as_data()
        lines: list[str] = []
        _tree_walk(None, self._wrapped, "", True, True, 0, max_depth, max_items, lines)
        return "\n".join(lines)

    def __str__(self) -> str:
        return str(self._wrapped)

    def __format__(self, format_spec: str) -> str:
        self._fail_if_strict()
        if not self._exists:
            return ""
        return format(self._wrapped, format_spec)

    def __hash__(self) -> int:
        self._use_as_data()
        return hash(self._wrapped)

    def __dir__(self) -> list[str]:
        # What `data.user.<TAB>` offers in a REPL or notebook: the Chain's own
        # methods plus whatever the wrapped value would let dotted navigation
        # reach. Introspection only — nothing in navigation consults this.
        names = set(object.__dir__(self))
        wrapped = self._wrapped

        try:
            if isdictlike(wrapped):
                # Hard keywords use the trailing-underscore spelling;
                # other keys still need to be valid dotted identifiers.
                names.update(
                    key + "_" if keyword.iskeyword(key) else key
                    for key in wrapped.keys()
                    if isinstance(key, str) and key.isidentifier()
                )
            elif self._exists and wrapped is not None:
                names.update(dir(wrapped))
        except Exception:
            # A partial mapping without keys(), or an object whose own __dir__
            # raises: completion just offers less, it never breaks the REPL.
            pass

        return sorted(names)

    def _navigate(self, step: str, obj: Any, *, view: tuple[Any, str] | Callable[..., Any] | None = None) -> Chain:
        """Wrap the result of one navigation hop, carrying the trace path along.

        The path grows by ``step``, and ``_missed_at`` latches onto the *first*
        hop that failed, so ``.trace()`` can still name it however far
        navigation carried on afterwards.
        """
        chain = Chain(obj, strict=self._strict)
        chain._view = view
        chain._path = self._path + (step,)
        chain._missed_at = self._missed_at
        chain._missed_parent = self._missed_parent
        if chain._missed_at is None and obj is _MISSING:
            chain._missed_at = chain._path
            chain._missed_parent = self._wrapped
            if view is None:
                _notify_missing(chain._path)
            else:
                chain._pending_missing = True

        return chain

    def __getattr__(self, name: str) -> Chain:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)

        wrapped = self._wrapped
        step = f".{name}"
        mapping = isdictlike(wrapped)
        got = _MISSING
        read_failed = False
        if mapping:
            got = wrapped.get(name, _MISSING)
            if got is _MISSING and name.endswith("_") and keyword.iskeyword(name[:-1]):
                key = name[:-1]
                got = wrapped.get(key, _MISSING)
                step = f"[{key!r}]"
        elif self._exists and wrapped is not None:
            try:
                got = getattr(wrapped, name, _MISSING)
            except _COERCION_FAILURES:
                # A property may fail while reading data of the wrong shape.
                read_failed = True

        # Frameworks ask about these names to inspect callable/display behavior.
        # Real data still wins; absent probes must not navigate or consume a
        # deferred method node as data (which would itself notify the observer).
        if got is _MISSING and (
            name.startswith(("_ipython_", "_repr_")) or name in ("do_not_call_in_templates", "alters_data")
        ):
            raise AttributeError(name)

        self._use_as_data()
        if read_failed:
            return self._navigate(step, _MISSING)
        if got is not _MISSING:
            if not mapping and isbuiltin(got):
                member = getattr_static(wrapped, name, None)
                # Builtin type methods are callable access, not fields.
                # Inspect without invoking descriptors again; stored
                # attributes and Python overrides still count as data.
                if ismethoddescriptor(member) or isinstance(member, staticmethod):
                    return self._navigate(step, _MISSING, view=got)
            # Real keys and attributes win over the dict-view proxies.
            return self._navigate(step, got)

        if mapping and name in ("keys", "values", "items"):
            return self._navigate(step, _MISSING, view=(self, name))

        # keys()/values()/items() stay null-tolerant off anything else: a
        # missing node, a None, or a value that has no such attribute answers
        # with an empty list rather than raising.
        if name in ("keys", "values", "items"):
            return self._navigate(step, lambda: _dict_view(self, name))

        return self._navigate(step, _MISSING)

    def __getitem__(self, key: Any) -> Chain:
        self._use_as_data()
        item = _MISSING
        wrapped = self._wrapped
        if self._exists and (isdictlike(wrapped) or isiterable(wrapped)):
            try:
                item = wrapped[key]
            except _COERCION_FAILURES:
                # Match property reads and value conversion: absorb data-shape
                # failures, while errors such as RuntimeError still surface.
                pass

        if item is _MISSING and self._exists and isinstance(key, str) and wrapped is not None:
            if not isinstance(wrapped, (str, Number)) and not isnestable(wrapped):
                try:
                    item = getattr(wrapped, key, _MISSING)
                except _COERCION_FAILURES:
                    # Match dotted property reads, including their error boundary.
                    pass

        return self._navigate(f"[{key!r}]", item)

    def __iter__(self) -> Iterator[Chain]:
        self._fail_if_strict()
        # Yield wrapped items so navigation continues through a loop without
        # re-wrapping (e.g. ``for row in chain.users: row.name``). Wrapped items
        # still compare equal to their raw values, so ``sorted``/``==``/``in``
        # keep working. Check strict mode here rather than in a generator body
        # so even iter(missing) reports the unresolved path immediately.
        if isdictlike(self._wrapped):
            return (self._navigate(f"[{key!r}]", key) for key in self._wrapped.keys())
        if islistlike(self._wrapped):
            return (self._navigate(f"[{index}]", item) for index, item in enumerate(self._wrapped))

        return iter(())

    def __contains__(self, item: Any) -> bool:
        self._fail_if_strict()
        # Keep native membership rules (including invalid search operands) for
        # containers, while treating a scalar as an empty collection.
        if not isiterable(self._wrapped) and not isdictlike(self._wrapped):
            return False

        return item in self._wrapped

    def __len__(self) -> int:
        self._fail_if_strict()
        try:
            return len(self._wrapped)
        except TypeError:
            return 0

    def __bool__(self) -> bool:
        self._use_as_data()
        return bool(self._wrapped)

    def __eq__(self, other: object) -> bool:
        self._use_as_data()
        return self._wrapped == self.__maybe_unwrap(other)

    def __ne__(self, other: object) -> bool:
        self._use_as_data()
        return self._wrapped != self.__maybe_unwrap(other)

    def _check_operands(self, other: Any) -> None:
        # Check before any None/zero shortcut can hide a missing operand.
        self._fail_if_strict()
        if isinstance(other, Chain):
            other._fail_if_strict()

    def _arithmetic_result(self, operation: str, value: Any, other: Any = None) -> Chain:
        """Keep the receiver's mode and path, and the first missing operand.

        Arithmetic can compute a stand-in from missing data. Keep that value
        for tolerant reads without claiming that its inputs all existed.
        """
        result = self._navigate(f".{operation}()", value)
        source = self
        if self._exists and isinstance(other, Chain) and not other._exists:
            source = other
        if not source._exists:
            result._exists = False
            result._missed_at = source._missed_at
            result._missed_parent = source._missed_parent
        return result

    def __gt__(self, other: Any) -> bool:
        self._check_operands(other)
        comparison = self._wrapped
        if comparison is None:
            comparison = 0

        return comparison > other

    def __ge__(self, other: Any) -> bool:
        self._check_operands(other)
        comparison = self._wrapped
        if comparison is None:
            comparison = 0

        return comparison >= other

    def __lt__(self, other: Any) -> bool:
        self._check_operands(other)
        comparison = self._wrapped
        if comparison is None:
            comparison = 0

        return comparison < other

    def __le__(self, other: Any) -> bool:
        self._check_operands(other)
        comparison = self._wrapped
        if comparison is None:
            comparison = 0

        return comparison <= other

    def __neg__(self) -> Chain:
        self._fail_if_strict()
        value = 0 if self._wrapped is None else self._wrapped
        return self._arithmetic_result("__neg__", -value)

    def __pos__(self) -> Chain:
        self._fail_if_strict()
        value = 0 if self._wrapped is None else self._wrapped
        return self._arithmetic_result("__pos__", +value)

    def __abs__(self) -> Chain:
        self._fail_if_strict()
        value = 0 if self._wrapped is None else self._wrapped
        return self._arithmetic_result("__abs__", abs(value))

    def __round__(self, ndigits: int | None = None) -> Chain:
        self._fail_if_strict()
        value = 0 if self._wrapped is None else self._wrapped
        result = round(value) if ndigits is None else round(value, ndigits)
        return self._arithmetic_result("__round__", result)

    def __add__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None:
            return self._arithmetic_result("__add__", self.__maybe_unwrap(other), other)

        value = self.__maybe_unwrap(other)
        if value is None:
            return self._arithmetic_result("__add__", self._wrapped, other)

        return self._arithmetic_result("__add__", self._wrapped + value, other)

    def __sub__(self, other: Any) -> Chain:
        self._check_operands(other)
        value = self.__maybe_unwrap(other)
        if self._wrapped is None:
            return self._arithmetic_result("__sub__", None if value is None else -value, other)

        if value is None:
            return self._arithmetic_result("__sub__", self._wrapped, other)

        return self._arithmetic_result("__sub__", self._wrapped - value, other)

    def __mul__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None or not other:
            return self._arithmetic_result("__mul__", 0, other)

        return self._arithmetic_result("__mul__", self._wrapped * self.__maybe_unwrap(other), other)

    def __truediv__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None or not other:
            return self._arithmetic_result("__truediv__", 0, other)

        return self._arithmetic_result("__truediv__", self._wrapped / self.__maybe_unwrap(other), other)

    def __floordiv__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None or not other:
            return self._arithmetic_result("__floordiv__", 0, other)

        return self._arithmetic_result("__floordiv__", self._wrapped // self.__maybe_unwrap(other), other)

    def __mod__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None or not other:
            return self._arithmetic_result("__mod__", 0, other)

        return self._arithmetic_result("__mod__", self._wrapped % self.__maybe_unwrap(other), other)

    def __pow__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None or self.__maybe_unwrap(other) is None:
            return self._arithmetic_result("__pow__", 0, other)

        return self._arithmetic_result("__pow__", self._wrapped ** self.__maybe_unwrap(other), other)

    def __radd__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None:
            return self._arithmetic_result("__radd__", self.__maybe_unwrap(other), other)

        return self._arithmetic_result("__radd__", self.__maybe_unwrap(other) + self._wrapped, other)

    def __rsub__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None:
            return self._arithmetic_result("__rsub__", self.__maybe_unwrap(other), other)

        return self._arithmetic_result("__rsub__", self.__maybe_unwrap(other) - self._wrapped, other)

    def __rmul__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None or not other:
            return self._arithmetic_result("__rmul__", 0, other)

        return self._arithmetic_result("__rmul__", self.__maybe_unwrap(other) * self._wrapped, other)

    def __rtruediv__(self, other: Any) -> Chain:
        self._check_operands(other)
        if not self._wrapped:
            return self._arithmetic_result("__rtruediv__", 0, other)

        return self._arithmetic_result("__rtruediv__", self.__maybe_unwrap(other) / self._wrapped, other)

    def __rfloordiv__(self, other: Any) -> Chain:
        self._check_operands(other)
        if not self._wrapped:
            return self._arithmetic_result("__rfloordiv__", 0, other)

        return self._arithmetic_result("__rfloordiv__", self.__maybe_unwrap(other) // self._wrapped, other)

    def __rmod__(self, other: Any) -> Chain:
        self._check_operands(other)
        if not self._wrapped:
            return self._arithmetic_result("__rmod__", 0, other)

        return self._arithmetic_result("__rmod__", self.__maybe_unwrap(other) % self._wrapped, other)

    def __rpow__(self, other: Any) -> Chain:
        self._check_operands(other)
        if self._wrapped is None:
            return self._arithmetic_result("__rpow__", 0, other)

        return self._arithmetic_result("__rpow__", self.__maybe_unwrap(other) ** self._wrapped, other)

    def __int__(self) -> int:
        self._fail_if_strict()
        if self._wrapped is None:
            return 0

        return int(self._wrapped)

    def __float__(self) -> float:
        self._fail_if_strict()
        if self._wrapped is None:
            return 0.0

        return float(self._wrapped)

    def __index__(self) -> int:
        self._fail_if_strict()
        if self._wrapped is None:
            return 0

        return self._wrapped.__index__()

    @staticmethod
    def __maybe_unwrap(obj: Any) -> Any:
        if isinstance(obj, Chain):
            obj._use_as_data()
            return obj._wrapped

        return obj


def _json_default(value: Any) -> Any:
    """Convert common Python values, keeping a string fallback for the rest."""
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, (set, frozenset)):
        return list(value)
    if isinstance(value, Enum):
        return value.value
    return str(value)


def _json_key(key: Any, *, allow_nan: bool = True) -> str:
    """Render a dict key to the exact string :func:`json.dumps` emits for it.

    Used on the repair path when ``sort_keys=True`` hits mixed key types that
    Python cannot compare directly. Matching ``json.dumps`` keeps ``True`` /
    ``False`` / ``None`` as ``"true"`` / ``"false"`` / ``"null"`` rather than
    turning them into ``"True"`` / ``"False"`` / ``"None"``. When
    ``allow_nan=False``, non-finite floats degrade to ``str(key)`` rather than
    raising ``ValueError``.
    """
    if isinstance(key, str):
        return key
    if key is None:
        return "null"
    if isinstance(key, bool):
        return "true" if key else "false"
    if isinstance(key, int):
        return str(key)
    if isinstance(key, float):
        if not allow_nan and not isfinite(key):
            return str(key)
        return _json.dumps(key, allow_nan=allow_nan)
    return str(key)


def _json_safe(
    value: Any,
    *,
    stringify_keys: bool = False,
    skipkeys: bool = False,
    allow_nan: bool = True,
    unwrap_defaults: bool = False,
    enum_default: Callable[[Any], Any] = _json_default,
    set_default: Callable[[Any], Any] | None = None,
) -> Any:
    """Rebuild ``value`` into something :func:`json.dumps` will accept.

    Only the shapes ``dumps`` rejects outright are rewritten. A dict key that
    isn't a string, number, bool, or ``None`` becomes its string form, so a
    ``date`` reads as ``"2026-07-09"`` on either side of the colon. When
    ``allow_nan=False``, a non-finite ``float`` value degrades to ``None``
    (JSON ``null``) and a non-finite ``float`` dict key degrades to its string
    form. When ``stringify_keys`` is set (for ``sort_keys=True``), every dict
    key is normalized via :func:`_json_key` so mixed key types can be sorted
    without raising ``TypeError``; ``skipkeys=True`` still drops unsupported
    keys. A container that contains itself becomes its string form too, rather
    than the ``ValueError`` ``dumps`` raises for a circular reference; tracking
    only the current ancestors leaves shared containers intact.

    When ``unwrap_defaults`` is set (the built-in :func:`_json_default` is in
    use), ``Enum`` members are unwrapped to their ``.value`` and ``set`` /
    ``frozenset`` containers are traversed as lists so non-JSON keys or cycles
    inside them are repaired too. ``enum_default`` preserves a custom encoder's
    handling of enum members inside those containers. ``set_default`` does the
    same for nested sets, retaining the original container when refused so cycle
    tracking keeps its identity. Everything else is passed straight through, so
    a caller's own ``default=`` still sees exactly the values it would have seen.
    """
    # Iterator frames keep the walk off Python's call stack and use space
    # proportional to depth, without copying an ancestor set at every level.
    container_types: tuple[type[Any], ...] = (
        (dict, list, tuple, set, frozenset) if unwrap_defaults else (dict, list, tuple)
    )
    result: list[Any] = []
    stack = [(iter([(None, value)]), result, None)]
    ancestors: set[int] = set()
    while stack:
        items, output, source_id = stack[-1]
        try:
            key, item = next(items)
        except StopIteration:
            stack.pop()
            if source_id is not None:
                ancestors.remove(source_id)
            continue

        if isinstance(output, dict) and skipkeys and not isinstance(key, _JSON_KEY_TYPES):
            continue

        if unwrap_defaults:
            while isinstance(item, Enum):
                item = enum_default(item)
            if set_default is not None and isinstance(item, (set, frozenset)):
                item = set_default(item)

        # Only dict/list/tuple (plus set/frozenset when default conversions run).
        is_container = isinstance(item, container_types)
        if id(item) in ancestors:
            repaired = str(item)
        elif is_container:
            repaired = {} if isinstance(item, dict) else []
        elif not allow_nan and isinstance(item, float) and not isfinite(item):
            repaired = None
        else:
            repaired = item

        if isinstance(output, dict):
            if stringify_keys:
                safe_key = _json_key(key, allow_nan=allow_nan)
            elif isinstance(key, _JSON_KEY_TYPES) and (allow_nan or not (isinstance(key, float) and not isfinite(key))):
                safe_key = key
            else:
                safe_key = str(key)
            output[safe_key] = repaired
        else:
            output.append(repaired)

        if is_container and id(item) not in ancestors:
            ancestors.add(id(item))
            children = iter(item.items()) if isinstance(item, dict) else enumerate(item)
            stack.append((children, repaired, id(item)))

    return result[0]


def _dict_view(source: Chain, name: str) -> list[Any]:
    """Return a plain list with raw keys and Chain-wrapped values.

    Null-tolerant: a value that isn't dict-like (a missing ``None`` node, a
    string, a list, a scalar) yields ``[]`` instead of raising, so the
    ``keys()``/``values()``/``items()`` proxies never break a chain.
    """
    wrapped = source._wrapped
    mapping = isdictlike(wrapped)
    fields = wrapped if mapping else _object_fields(wrapped)
    if name == "keys":
        return list(fields.keys())
    # Use items for values too: it supplies each value's key, including on
    # duck mappings that omit values(). Object fields follow attribute paths.
    entries = [(key, source._navigate(f"[{key!r}]" if mapping else f".{key}", value)) for key, value in fields.items()]
    if name == "values":
        return [value for _, value in entries]
    return entries


def _render_path(steps: tuple[str, ...]) -> str:
    """Render recorded navigation steps the way you would have written them."""
    if not steps:
        return "<root>"

    return "".join(steps).removeprefix(".")


def _short_repr(value: Any, limit: int = 40) -> str:
    """A single-line, length-bounded repr for use as a leaf sample."""
    text = repr(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def _object_fields(value: Any) -> dict[str, Any]:
    """Read declared or stored public data, without running arbitrary properties.

    Pydantic's declared field names work without importing Pydantic. Read each
    value through getattr, just like navigation, rather than model_dump, which
    can apply aliases, serializers, and recursive conversion.
    """
    if isinstance(value, type):
        return {}
    try:
        names = list(vars(value))
    except Exception:
        names = []
    if is_dataclass(value):
        names = [field.name for field in fields(value)] + names
    try:
        declared = getattr(type(value), "model_fields", None)
        if isinstance(declared, dict):
            names = list(declared) + names
        for cls in type(value).__mro__:
            slots = vars(cls).get("__slots__", ())
            names.extend([slots] if isinstance(slots, str) else slots)
    except Exception:
        # Broken metadata must not prevent reading ordinary stored fields.
        pass
    result = {}
    for name in dict.fromkeys(names):
        if not isinstance(name, str) or name.startswith("_"):
            continue
        try:
            item = getattr(value, name)
        except Exception:
            continue
        if not callable(item):
            result[name] = item
    return result


def _describe_node(value: Any, depth: int, max_depth: int) -> tuple[str, list[tuple[str, Any]] | None]:
    """Return a ``(descriptor, children)`` pair for one node.

    ``descriptor`` is the text shown on the node's own line; ``children`` is a
    list of ``(label, value)`` pairs to recurse into, or ``None`` for a leaf
    (scalar, empty container, or a container truncated by ``max_depth``).
    """
    if value is None:
        return "None", None
    # bool is a subclass of int, so it must be checked first.
    if isinstance(value, bool):
        return f"bool = {value}", None
    if isdictlike(value):
        if len(value) == 0:
            return "dict (empty)", None
        if depth >= max_depth:
            return f"dict {{…}} ({len(value)} keys)", None
        return "dict", [(str(k), v) for k, v in value.items()]
    object_fields = _object_fields(value)
    if object_fields:
        name = type(value).__name__
        if depth >= max_depth:
            return f"{name} {{…}} ({len(object_fields)} fields)", None
        return name, list(object_fields.items())
    if islistlike(value):
        items = list(value)
        count = len(items)
        if count == 0:
            return "list[0]", None
        element_types = {type(item) for item in items}
        all_scalar = all(not isnestable(item) and not _object_fields(item) and item is not None for item in items)
        if all_scalar and len(element_types) == 1:
            type_name = next(iter(element_types)).__name__
            return f"list[{count}] of {type_name} (e.g. {_short_repr(items[0])})", None
        if depth >= max_depth:
            return f"list[{count}] [...]", None
        # Show the first element as a representative of the whole list.
        return f"list[{count}]", [("[0]", items[0])]
    if isinstance(value, (int, float)):
        return f"{type(value).__name__} = {value}", None
    return f"{type(value).__name__} = {_short_repr(value)}", None


def _tree_walk(
    label: str | None,
    value: Any,
    prefix: str,
    is_last: bool,
    is_root: bool,
    depth: int,
    max_depth: int,
    max_items: int,
    lines: list[str],
) -> None:
    descriptor, children = _describe_node(value, depth, max_depth)
    if is_root:
        # The root has no key, so it renders as just its own descriptor.
        lines.append(descriptor)
        child_prefix = ""
    else:
        connector = "└─ " if is_last else "├─ "
        lines.append(f"{prefix}{connector}{label}: {descriptor}")
        child_prefix = prefix + ("   " if is_last else "│  ")

    if not children:
        return

    shown = children[:max_items]
    hidden = len(children) - len(shown)
    for index, (child_label, child_value) in enumerate(shown):
        child_is_last = index == len(shown) - 1 and hidden == 0
        _tree_walk(
            child_label,
            child_value,
            child_prefix,
            child_is_last,
            False,
            depth + 1,
            max_depth,
            max_items,
            lines,
        )
    if hidden:
        lines.append(f"{child_prefix}└─ … (+{hidden} more)")
