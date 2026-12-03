from collections import UserDict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from types import MappingProxyType
import copy
import pickle
import unittest
from uuid import UUID

from daisies import Chain, CoercionError, MissingPathError, on_missing, strict


class TestCoercionDiagnostics(unittest.TestCase):
    def test_failure_explains_the_conversion_without_changing_the_value(self):
        age = Chain({"user": {"age": "old"}}).user.age
        seen = []
        with on_missing(seen.append):
            assert age.value(int, default=0) == 0
        assert seen == ["user.age (int)"]
        assert age.trace() == "user.age: resolved, but int('old') failed"
        assert age.exists()
        assert not age.is_missing()
        assert age.value() == "old"
        assert age() == "old"
        assert age.trace() == "user.age: resolved, but int('old') failed"

    def test_strict_failure_is_a_missing_path_error_with_a_distinct_type(self):
        age = Chain({"user": {"age": "old"}}, strict=True).user.age
        seen = []
        with on_missing(seen.append):
            with self.assertRaises(CoercionError) as caught:
                age.value(int)
        assert isinstance(caught.exception, MissingPathError)
        assert str(caught.exception) == age.trace() == "user.age: resolved, but int('old') failed"
        assert seen == ["user.age (int)"]
        assert age.value() == "old"

    def test_ambient_strictness_and_pinned_tolerance(self):
        with strict():
            with self.assertRaises(CoercionError):
                Chain("old").value(int)
            assert Chain("old", strict=False).value(int) is None

    def test_explicit_defaults_cover_failure_in_strict_mode(self):
        age = Chain("old", strict=True)
        with on_missing(lambda path: None):
            assert age.value(int, default=0) == 0
            assert age.value(int, default=None) is None
        assert age.trace() == "<root>: resolved, but int('old') failed"

    def test_success_clears_the_previous_conversion_failure(self):
        age = Chain("3.5")
        seen = []
        with on_missing(seen.append):
            assert age.value(int) is None
            assert age.value(float) == 3.5
        assert age.trace() == "<root>: resolved"
        assert seen == ["<root> (int)"]

    def test_each_failed_attempt_reports_its_own_conversion(self):
        age = Chain({"users": [{"age": "old"}]}).users[0].age
        seen = []
        with on_missing(seen.append):
            age.value(int)
            age.value(float)
        assert seen == ["users[0].age (int)", "users[0].age (float)"]
        assert age.trace() == "users[0].age: resolved, but float('old') failed"

    def test_missing_and_null_do_not_attempt_a_conversion(self):
        data = Chain({"age": None})
        seen = []
        with on_missing(seen.append):
            assert data.age.value(int) is None
            missing = data.absent
            assert missing.value(int) is None
        assert seen == ["absent"]
        assert data.age.trace() == "age: resolved (None)"
        assert missing.trace() == "absent: missing"
        with self.assertRaises(MissingPathError) as caught:
            Chain({}, strict=True).absent.value(int)
        assert type(caught.exception) is MissingPathError

    def test_callable_instances_and_lambdas_have_conversion_names(self):
        class ParseAge:
            def __call__(self, value):
                return int(value)

        age = Chain("old")
        seen = []
        with on_missing(seen.append):
            age.value(ParseAge())
            assert age.trace() == "<root>: resolved, but ParseAge('old') failed"
            age.value(lambda value: int(value))
        assert seen == ["<root> (ParseAge)", "<root> (<lambda>)"]

    def test_diagnostics_do_not_raise_on_broken_repr_or_name(self):
        class OddValue:
            def __repr__(self):
                raise RuntimeError("no repr")

        class OddConverter:
            @property
            def __name__(self):
                raise RuntimeError("no name")

            def __call__(self, value):
                raise ValueError("wrong shape")

        node = Chain(OddValue())
        assert node.value(OddConverter(), default=0) == 0
        assert node.trace() == "<root>: resolved, but OddConverter(<unrepresentable>) failed"

    def test_broken_observers_do_not_change_conversion_results(self):
        def broken(path):
            raise RuntimeError(path)

        with on_missing(broken):
            assert Chain("old").value(int, default=0) == 0
            with self.assertRaises(CoercionError):
                Chain("old", strict=True).value(int)

    def test_observer_conversion_does_not_reenter(self):
        seen = []

        def observe(path):
            seen.append(path)
            Chain("old").value(int)

        with on_missing(observe):
            Chain("old").value(int)
        assert seen == ["<root> (int)"]

    def test_navigation_does_not_inherit_another_nodes_failed_conversion(self):
        data = Chain({"user": {"age": "old"}})
        user = data.user
        assert user.value(int) is None
        assert user.age.trace() == "user.age: resolved"
        assert data.user.trace() == "user: resolved"

    def test_nonstring_callable_name_uses_the_class_name(self):
        class ParseAge:
            __name__ = None

            def __call__(self, value):
                raise ValueError("wrong shape")

        age = Chain("old")
        assert age.value(ParseAge()) is None
        assert age.trace() == "<root>: resolved, but ParseAge('old') failed"

    def test_all_conversion_failure_families_raise_in_strict_mode(self):
        for failure in (TypeError, ValueError, ArithmeticError, LookupError, AttributeError):

            def convert(value):
                raise failure("wrong shape")

            with self.subTest(failure=failure):
                with self.assertRaises(CoercionError):
                    Chain("old", strict=True).value(convert)

    def test_observer_can_inspect_the_failed_conversion(self):
        age = Chain("old")
        traces = []
        with on_missing(lambda path: traces.append(age.trace())):
            age.value(int)
        assert traces == ["<root>: resolved, but int('old') failed"]

    def test_copy_and_pickle_preserve_diagnostics_and_original_value(self):
        age = Chain({"user": {"age": "old"}}, strict=True).user.age
        age.value(int, default=0)
        for restored in (copy.copy(age), copy.deepcopy(age), pickle.loads(pickle.dumps(age))):
            assert restored.trace() == "user.age: resolved, but int('old') failed"
            assert restored.value() == "old"
            with self.assertRaises(CoercionError):
                restored.value(int)


class TestValueBare(unittest.TestCase):
    """`.value()` with no arguments returns the wrapped value, or None when missing."""

    def test_returns_wrapped_scalar(self):
        assert Chain(42).value() == 42
        assert Chain("hello").value() == "hello"
        assert Chain(True).value() is True
        assert Chain(False).value() is False

    def test_returns_wrapped_container(self):
        assert Chain([1, 2, 3]).value() == [1, 2, 3]
        assert Chain({"a": 1}).value() == {"a": 1}

    def test_returns_none_for_missing_key(self):
        assert Chain({"a": 1}).missing.value() is None

    def test_returns_none_for_none_wrapped(self):
        assert Chain(None).value() is None

    def test_does_not_invoke_callable(self):
        # `.value()` is a terminal "give me the typed value" call — unlike `()`,
        # it should not invoke a callable wrapped value.
        calls = []

        def sentinel():
            calls.append(1)
            return "called"

        assert Chain(sentinel).value() is sentinel
        assert calls == []
        # Sanity check: the function does run when invoked directly.
        sentinel()
        assert calls == [1]


class TestValueWithDefault(unittest.TestCase):
    """`.value(default=X)` returns X when the wrapped value is None."""

    def test_default_used_when_missing(self):
        assert Chain({"a": 1}).missing.value(default="fallback") == "fallback"

    def test_default_used_when_wrapped_is_none(self):
        assert Chain(None).value(default="fallback") == "fallback"

    def test_default_ignored_when_value_present(self):
        assert Chain("real").value(default="fallback") == "real"

    def test_default_ignored_for_falsy_but_present_values(self):
        # Empty string, zero, False are all valid values — not "missing".
        assert Chain("").value(default="fallback") == ""
        assert Chain(0).value(default=99) == 0
        assert Chain(False).value(default=True) is False
        assert Chain([]).value(default=[1]) == []

    def test_default_can_be_none_explicitly(self):
        assert Chain(None).value(default=None) is None


class TestValueWithCoercion(unittest.TestCase):
    """`.value(type_)` coerces the wrapped value through the callable."""

    def test_int_coercion(self):
        assert Chain("42").value(int) == 42
        assert Chain(42.7).value(int) == 42

    def test_float_coercion(self):
        assert Chain("3.14").value(float) == 3.14
        assert Chain(7).value(float) == 7.0

    def test_str_coercion(self):
        assert Chain(42).value(str) == "42"

    def test_decimal_coercion(self):
        assert Chain("1.5").value(Decimal) == Decimal("1.5")

    def test_custom_callable_coercion(self):
        assert Chain("hello").value(str.upper) == "HELLO"
        assert Chain([1, 2, 3]).value(len) == 3

    def test_coercion_returns_none_for_missing(self):
        assert Chain({"a": 1}).missing.value(int) is None

    def test_coercion_returns_none_for_none_wrapped(self):
        assert Chain(None).value(int) is None

    def test_coercion_failure_returns_none_without_default(self):
        # Library philosophy: never raise — failed coercion falls back rather
        # than propagating the ValueError/TypeError.
        assert Chain("not a number").value(int) is None
        assert Chain("not a float").value(float) is None


class TestValueCoercionNeverRaises(unittest.TestCase):
    """Every way a coercion can reject the value falls back instead of raising.

    `ValueError`/`TypeError` are only two of the families: `Decimal("abc")`
    raises `decimal.InvalidOperation`, an `ArithmeticError`.
    """

    def test_decimal_conversion_failure_falls_back(self):
        assert Chain({"amt": "abc"}).amt.value(Decimal, default=Decimal("0")) == Decimal("0")
        assert Chain("abc").value(Decimal) is None

    def test_overflow_falls_back(self):
        assert Chain(float("inf")).value(int, default=0) == 0

    def test_zero_division_falls_back(self):
        assert Chain(0).value(lambda v: 100 / v, default=-1) == -1

    def test_lookup_failure_falls_back(self):
        assert Chain({"a": 1}).value(lambda v: v["b"], default="none") == "none"
        assert Chain([]).value(lambda v: v[0], default="none") == "none"

    def test_attribute_failure_falls_back(self):
        # A date-shaped coercion applied to the string the vendor actually sent.
        assert Chain("2026-09-16").value(lambda v: v.isoformat(), default="n/a") == "n/a"

    def test_bug_in_coercion_callable_still_surfaces(self):
        # Absorbing a wrong-shaped value is the promise; hiding a broken
        # callable is not. A programming error propagates as usual.
        def broken(_value):
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            Chain("42").value(broken, default=0)


class TestValueAlreadyTyped(unittest.TestCase):
    def test_failed_constructors_keep_typed_values_without_diagnostics(self):
        @dataclass
        class Money:
            amount: int
            currency: str

        values = (
            datetime(2026, 10, 23, 12, tzinfo=timezone.utc),
            date(2026, 10, 23),
            time(12, 30),
            timedelta(days=2),
            UUID("12345678-1234-5678-1234-567812345678"),
            Money(10, "USD"),
        )
        for raw in values:
            for strict_mode in (False, True):
                with self.subTest(type=type(raw), strict=strict_mode):
                    node = Chain({"item": raw}, strict=strict_mode).item
                    seen = []
                    with on_missing(seen.append):
                        assert node.value(type(raw)) is raw
                        assert node.value(type(raw), default="DEFAULT") is raw
                    assert seen == []
                    assert node.trace() == "item: resolved"

    def test_successful_constructors_still_convert_and_copy(self):
        assert type(Chain(True).value(int)) is int
        assert Chain(True).value(int) == 1
        for raw in ([1], {"a": 1}):
            result = Chain(raw).value(type(raw))
            assert result == raw
            assert result is not raw

    def test_subclass_instance_survives_failed_base_constructor(self):
        class Timestamp(datetime):
            pass

        raw = Timestamp(2026, 10, 23)
        assert Chain(raw).value(datetime) is raw

    def test_success_clears_previous_conversion_failure(self):
        raw = date(2026, 10, 23)
        node = Chain(raw)
        assert node.value(int) is None
        assert "failed" in node.trace()
        assert node.value(date) is raw
        assert node.trace() == "<root>: resolved"

    def test_failed_callable_is_not_a_type_fallback(self):
        def convert(value):
            raise TypeError("wrong shape")

        with self.assertRaises(CoercionError):
            Chain(date(2026, 10, 23), strict=True).value(convert)

    def test_class_programming_errors_still_surface(self):
        class Broken:
            def __init__(self, value=None):
                if value is not None:
                    raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            Chain(Broken()).value(Broken)


class TestValueRejectsNonCallableType(unittest.TestCase):
    """A positional default — `.value("guest")` — is a bug, not a shape the data arrived in.

    `"guest"(wrapped)` raises `TypeError`, which `_COERCION_FAILURES` would
    otherwise swallow into the implicit `None` default, losing a present value
    and never applying the intended default. Refuse it up front instead.
    """

    def assert_rejects(self, chain, type_):
        with self.assertRaises(TypeError) as caught:
            chain.value(type_)
        message = str(caught.exception)
        assert message == (
            f".value() takes a callable to coerce with, got {type_!r}; "
            f"to supply a default write .value(default={type_!r})"
        )

    def test_string_on_present_value_raises(self):
        self.assert_rejects(Chain({"user": {"name": "Ada"}}).user.name, "Unknown")

    def test_int_on_present_value_raises(self):
        self.assert_rejects(Chain({"user": {"age": 30}}).user.age, 0)

    def test_string_and_int_on_none_wrapped_value_raise(self):
        self.assert_rejects(Chain({"role": None}).role, "guest")
        self.assert_rejects(Chain(None), 0)

    def test_string_and_int_on_missing_node_raise(self):
        # A missing node would otherwise make the slip look like a legitimate None.
        self.assert_rejects(Chain({"user": {}}).user.missing, "guest")
        self.assert_rejects(Chain({"user": {}}).user.missing, 0)

    def test_raises_even_with_an_explicit_default(self):
        with self.assertRaises(TypeError):
            Chain({"name": "Ada"}).name.value("Unknown", default="x")

    def test_raises_before_strict_mode_reports_the_miss(self):
        # The calling code's bug outranks the data's gap.
        with self.assertRaises(TypeError):
            Chain({"user": {}}, strict=True).user.missing.value("guest")

    def test_keyword_default_and_callables_still_work(self):
        data = Chain({"user": {"name": "Ada", "age": "30", "role": None}})
        assert data.user.role.value(default="guest") == "guest"
        assert data.user.missing.value(default="guest") == "guest"
        assert data.user.name.value() == "Ada"
        assert data.user.age.value(int) == 30
        assert data.user.age.value(int, default=0) == 30
        assert data.user.age.value(Decimal) == Decimal("30")
        assert data.user.age.value(str.upper) == "30"
        assert data.user.name.value(lambda v: v.lower()) == "ada"
        assert data.user.missing.value(int, default=0) == 0
        # A class is callable; a bound method is callable; None means "no coercion".
        assert data.user.name.value(None) == "Ada"


class TestValueWithCoercionAndDefault(unittest.TestCase):
    """`.value(type_, default=X)` coerces, falling back to X on missing or coercion failure."""

    def test_default_used_when_missing(self):
        assert Chain({"a": 1}).missing.value(int, default=0) == 0

    def test_default_used_when_wrapped_is_none(self):
        assert Chain(None).value(int, default=-1) == -1

    def test_default_used_when_coercion_fails(self):
        assert Chain("abc").value(int, default=0) == 0
        assert Chain("xyz").value(float, default=1.5) == 1.5

    def test_coercion_succeeds_when_value_is_convertible(self):
        assert Chain("42").value(int, default=0) == 42

    def test_typed_default_with_real_navigation(self):
        # The motivating use case from the TODO: replace `or "default"` chains.
        data = Chain({"user": {"role": None, "age": "30"}})
        assert data.user.role.value(default="guest") == "guest"
        assert data.user.age.value(int, default=0) == 30
        assert data.user.missing.value(default="n/a") == "n/a"


class TestValueBoolCoercion(unittest.TestCase):
    """`.value(bool)` parses stringly-typed booleans instead of calling `bool(str)`."""

    def test_truthy_strings_coerce_to_true(self):
        for raw in ("true", "True", "TRUE", "1", "yes", "Yes", "YES", "on", "On", "ON", " true ", "\tYES\n", " 1 "):
            with self.subTest(raw=raw):
                assert Chain(raw).value(bool) is True
                assert Chain(raw).value(bool, default=False) is True

    def test_falsy_strings_coerce_to_false(self):
        for raw in (
            "false",
            "False",
            "FALSE",
            "0",
            "no",
            "No",
            "NO",
            "off",
            "Off",
            "OFF",
            "",
            " false ",
            "\nOff\t",
            " 0 ",
            "   ",
        ):
            with self.subTest(raw=raw):
                assert Chain(raw).value(bool) is False
                assert Chain(raw).value(bool, default=True) is False

    def test_unrecognized_strings_fall_back_as_coercion_failures(self):
        for raw in ("maybe", "invalid", "2", "-1", "t", "f", "y", "n", "none", "null"):
            with self.subTest(raw=raw):
                assert Chain(raw).value(bool) is None
                assert Chain(raw).value(bool, default=False) is False
                assert Chain(raw).value(bool, default=True) is True

    def test_unrecognized_string_reports_diagnostics_and_notifies_observer(self):
        flag = Chain({"pagination": {"has_more": "maybe"}}).pagination.has_more
        seen = []
        with on_missing(seen.append):
            assert flag.value(bool, default=False) is False
        assert seen == ["pagination.has_more (bool)"]
        assert flag.trace() == "pagination.has_more: resolved, but bool('maybe') failed"
        assert flag.exists()
        assert not flag.is_missing()
        assert flag.value() == "maybe"
        assert flag.value(str) == "maybe"
        assert flag.trace() == "pagination.has_more: resolved"

    def test_strict_mode_with_string_booleans(self):
        assert Chain({"flag": "true"}, strict=True).flag.value(bool) is True
        assert Chain({"flag": "false"}, strict=True).flag.value(bool) is False
        assert Chain({"flag": ""}, strict=True).flag.value(bool) is False

        flag = Chain({"pagination": {"has_more": "maybe"}}, strict=True).pagination.has_more
        seen = []
        with on_missing(seen.append):
            with self.assertRaises(CoercionError) as caught:
                flag.value(bool)
        assert isinstance(caught.exception, MissingPathError)
        assert str(caught.exception) == "pagination.has_more: resolved, but bool('maybe') failed"
        assert seen == ["pagination.has_more (bool)"]

        assert flag.value(bool, default=False) is False
        assert flag.value(bool, default=None) is None

        with strict():
            with self.assertRaises(CoercionError):
                Chain("maybe").value(bool)
            assert Chain("maybe", strict=False).value(bool) is None

    def test_missing_and_none_skip_bool_conversion(self):
        data = Chain({"has_more": None})
        seen = []
        with on_missing(seen.append):
            assert data.has_more.value(bool, default=False) is False
            assert data.missing.value(bool, default=False) is False
        assert seen == ["missing"]
        assert data.has_more.trace() == "has_more: resolved (None)"
        with self.assertRaises(MissingPathError) as caught:
            Chain({}, strict=True).missing.value(bool)
        assert type(caught.exception) is MissingPathError

    def test_non_strings_keep_python_bool_rules(self):
        for raw, expected in (
            (True, True),
            (False, False),
            (1, True),
            (0, False),
            (2, True),
            (-1, True),
            (0.0, False),
            (0.5, True),
            ([], False),
            ([0], True),
            ({}, False),
            ({"a": 1}, True),
            (b"", False),
            (b"false", True),
        ):
            with self.subTest(raw=raw):
                assert Chain(raw).value(bool) is expected

    def test_custom_callable_wrapping_bool_is_untouched(self):
        assert Chain("false").value(lambda v: bool(v)) is True

    def test_string_subclass_and_cookbook_pagination_shape(self):
        class Tag(str):
            pass

        assert Chain(Tag("false")).value(bool, default=True) is False
        assert Chain(Tag("yes")).value(bool, default=False) is True

        page = Chain({"pagination": {"has_more": "false"}})
        assert page.pagination.has_more.value(bool, default=False) is False
        next_page = Chain({"pagination": {"has_more": "true"}})
        assert next_page.pagination.has_more.value(bool, default=False) is True


class TestValueContainerKindCoercion(unittest.TestCase):
    """`.value(str)`, sequence types, and `.value(dict)` reject mismatched container kinds."""

    class DuckMapping:
        def __init__(self, data):
            self._data = data

        def get(self, key, default=None):
            return self._data.get(key, default)

        def keys(self):
            return self._data.keys()

        def items(self):
            return self._data.items()

        def __getitem__(self, key):
            return self._data[key]

        def __len__(self):
            return len(self._data)

    class ListLikeIterable:
        def __init__(self, items):
            self.items = items

        def __iter__(self):
            return iter(self.items)

    def test_str_rejects_containers_and_bytes(self):
        cases = [
            {"first": "Ada", "last": "Lovelace"},
            UserDict({"first": "Ada"}),
            MappingProxyType({"first": "Ada"}),
            self.DuckMapping({"first": "Ada"}),
            ["1 Main St", "Austin"],
            ("1 Main St", "Austin"),
            {"a", "b"},
            frozenset({"a"}),
            range(3),
            self.ListLikeIterable(["a", "b"]),
            b"hi",
            bytearray(b"hi"),
            memoryview(b"hi"),
        ]
        for value in cases:
            with self.subTest(value=value):
                node = Chain({"field": value}).field
                seen = []
                with on_missing(seen.append):
                    assert node.value(str, default="") == ""
                    assert node.value(str) is None
                assert seen == ["field (str)", "field (str)"]
                assert node.trace() == f"field: resolved, but str({value!r}) failed"
                assert node.exists()
                assert not node.is_missing()
                assert node.value() == value

    def test_str_allows_strings_and_scalars(self):
        class NamedStr(str):
            pass

        class Scalar:
            def __str__(self):
                return "scalar-text"

        assert Chain("Ada").value(str) == "Ada"
        assert Chain("").value(str, default="fallback") == ""
        assert Chain(NamedStr("Ada")).value(str) == "Ada"
        assert Chain(42).value(str) == "42"
        assert Chain(3.14).value(str) == "3.14"
        assert Chain(True).value(str) == "True"
        assert Chain(Decimal("1.5")).value(str) == "1.5"
        assert Chain(Scalar()).value(str) == "scalar-text"

    def test_sequence_coercions_reject_strings_bytes_mappings_and_scalars(self):
        rejected = [
            "urgent",
            "",
            b"hi",
            bytearray(b"hi"),
            memoryview(b"hi"),
            {"a": 1, "b": 2},
            {},
            UserDict({"a": 1}),
            MappingProxyType({"a": 1}),
            self.DuckMapping({"a": 1}),
            42,
            True,
        ]
        for target in (list, tuple, set, frozenset):
            sentinel = target(["fallback"])
            for value in rejected:
                with self.subTest(target=target.__name__, value=value):
                    node = Chain({"tags": value}).tags
                    seen = []
                    with on_missing(seen.append):
                        assert node.value(target, default=sentinel) == sentinel
                        assert node.value(target) is None
                    assert seen == [f"tags ({target.__name__})", f"tags ({target.__name__})"]
                    assert node.trace() == f"tags: resolved, but {target.__name__}({value!r}) failed"

    def test_sequence_coercions_allow_listlike_iterables(self):
        sources = [
            ["a", "b"],
            ("a", "b"),
            {"a", "b"},
            frozenset({"a", "b"}),
            self.ListLikeIterable(["a", "b"]),
        ]
        for target in (list, tuple, set, frozenset):
            for source in sources:
                with self.subTest(target=target.__name__, source=type(source).__name__):
                    result = Chain({"tags": source}).tags.value(target, default=target())
                    assert isinstance(result, target)
                    assert set(result) == {"a", "b"}

        assert Chain(range(3)).value(list) == [0, 1, 2]
        assert Chain(iter([1, 2])).value(tuple) == (1, 2)
        assert Chain([]).value(list, default=["x"]) == []
        # Unhashable items inside a list still fail set/frozenset cleanly.
        assert Chain([{"a": 1}]).value(set, default=set()) == set()
        assert Chain([{"a": 1}]).value(frozenset, default=frozenset()) == frozenset()

    def test_dict_rejects_non_mappings(self):
        rejected = [
            [("a", 1)],
            ["ab", "cd"],
            [],
            (("a", 1),),
            {"a", "b"},
            frozenset({"a"}),
            "ab",
            "",
            b"hi",
            bytearray(b"hi"),
            memoryview(b"hi"),
            42,
            object(),
        ]
        for value in rejected:
            with self.subTest(value=value):
                node = Chain({"meta": value}).meta
                seen = []
                with on_missing(seen.append):
                    assert node.value(dict, default={"fallback": True}) == {"fallback": True}
                    assert node.value(dict) is None
                assert seen == ["meta (dict)", "meta (dict)"]
                assert node.trace() == f"meta: resolved, but dict({value!r}) failed"

    def test_dict_allows_mappings_and_duck_mappings(self):
        assert Chain({"a": 1}).value(dict) == {"a": 1}
        assert Chain({}).value(dict, default={"x": 1}) == {}
        assert Chain(UserDict({"a": 1})).value(dict) == {"a": 1}
        assert Chain(MappingProxyType({"a": 1})).value(dict) == {"a": 1}
        assert Chain(self.DuckMapping({"a": 1})).value(dict) == {"a": 1}

    def test_strict_mode_and_recovery_match_other_coercion_failures(self):
        name = Chain({"name": {"first": "Ada"}}, strict=True).name
        with self.assertRaises(CoercionError) as caught:
            name.value(str)
        assert str(caught.exception) == "name: resolved, but str({'first': 'Ada'}) failed"
        assert name.value(str, default="") == ""
        assert name.value(dict) == {"first": "Ada"}
        assert name.trace() == "name: resolved"

        with strict():
            with self.assertRaises(CoercionError):
                Chain({"tags": "urgent"}).tags.value(list)
            with self.assertRaises(CoercionError):
                Chain({"tags": {"a": 1}}).tags.value(set)
            with self.assertRaises(CoercionError):
                Chain({"meta": [("a", 1)]}).meta.value(dict)
            assert Chain({"tags": "urgent"}).tags.value(list, default=[]) == []

    def test_other_callables_are_untouched_and_identity_checked(self):
        class WeirdEqCallable:
            def __eq__(self, other):
                raise AssertionError("__eq__ should not be consulted")

            def __call__(self, value):
                return f"ok:{value}"

        assert Chain({"a": 1}).value(WeirdEqCallable()) == "ok:{'a': 1}"
        assert Chain("hello").value(str.upper) == "HELLO"


class TestValueDecimalFloatCoercion(unittest.TestCase):
    """`.value(Decimal)` on a float uses `Decimal(str(x))` instead of binary expansion."""

    def test_float_coerces_via_shortest_decimal_string(self):
        cases = [
            (19.99, Decimal("19.99")),
            (0.1, Decimal("0.1")),
            (0.2, Decimal("0.2")),
            (0.3, Decimal("0.3")),
            (-12.34, Decimal("-12.34")),
            (0.0, Decimal("0.0")),
            (1e-7, Decimal("1e-07")),
            (1e20, Decimal("1e+20")),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                result = Chain({"amount": raw}).amount.value(Decimal, default=Decimal("0"))
                assert result == expected
                assert str(result) == str(expected)

    def test_json_number_amount_sums_and_serializes_cleanly(self):
        import json

        inv = Chain(json.loads('{"amount": 19.99}'))
        amount = inv.amount.value(Decimal, default=Decimal("0"))
        assert amount == Decimal("19.99")
        assert sum(amount for _ in range(10)) == Decimal("199.90")
        assert Chain({"amount": amount}).json() == '{"amount": "19.99"}'

    def test_special_floats_convert_via_str(self):
        inf_val = Chain(float("inf")).value(Decimal)
        neg_inf_val = Chain(float("-inf")).value(Decimal)
        nan_val = Chain(float("nan")).value(Decimal)
        neg_zero_val = Chain(-0.0).value(Decimal)
        assert inf_val.is_infinite() and inf_val > 0
        assert neg_inf_val.is_infinite() and neg_inf_val < 0
        assert nan_val.is_nan()
        assert neg_zero_val == Decimal("0") and neg_zero_val.is_signed()

    def test_non_float_inputs_stay_on_verbatim_path(self):
        assert Chain(19).value(Decimal) == Decimal(19)
        assert str(Chain(19).value(Decimal)) == "19"
        assert Chain("19.99").value(Decimal) == Decimal("19.99")
        assert str(Chain("19.90").value(Decimal)) == "19.90"
        assert str(Chain(Decimal("19.90")).value(Decimal)) == "19.90"
        assert Chain(True).value(Decimal) == Decimal(1)

    def test_strict_mode_and_diagnostics_on_float(self):
        inv = Chain({"amount": 19.99}, strict=True)
        node = inv.amount
        seen = []
        with on_missing(seen.append):
            assert node.value(Decimal) == Decimal("19.99")
        assert seen == []
        assert node.trace() == "amount: resolved"

    def test_missing_none_and_invalid_inputs_unchanged(self):
        assert Chain({"amount": None}).amount.value(Decimal, default=Decimal("0")) == Decimal("0")
        assert Chain({}).amount.value(Decimal, default=Decimal("0")) == Decimal("0")
        assert Chain({"amount": "abc"}).amount.value(Decimal, default=Decimal("0")) == Decimal("0")
        assert Chain({"amount": {}}).amount.value(Decimal, default=Decimal("0")) == Decimal("0")

        with self.assertRaises(MissingPathError):
            Chain({}, strict=True).amount.value(Decimal)

        bad = Chain({"amount": "abc"}, strict=True).amount
        with self.assertRaises(CoercionError) as caught:
            bad.value(Decimal)
        assert str(caught.exception) == "amount: resolved, but Decimal('abc') failed"

    def test_float_subclass_with_unparseable_str_falls_back(self):
        class WeirdFloat(float):
            def __str__(self) -> str:
                return "not-a-decimal"

        node = Chain({"amount": WeirdFloat(1.5)}).amount
        seen = []
        with on_missing(seen.append):
            assert node.value(Decimal, default=Decimal("0")) == Decimal("0")
        assert seen == ["amount (Decimal)"]
        assert node.trace() == "amount: resolved, but Decimal(1.5) failed"

    def test_custom_callable_and_decimal_subclass_are_untouched(self):
        class SubDecimal(Decimal):
            pass

        # Identity check: only exact `Decimal` gets the float-via-str special case.
        assert Chain(19.99).value(lambda v: Decimal(v)) == Decimal(19.99)
        assert Chain(19.99).value(SubDecimal) == SubDecimal(19.99)


class TestValueDatetimeAndDate(unittest.TestCase):
    """`.value(datetime)` and `.value(date)` parse ISO 8601 strings."""

    def test_datetime_parses_iso_strings_including_z_suffix(self):
        utc_expected = datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
        assert Chain({"created_at": "2026-10-15T12:00:00Z"}).created_at.value(datetime) == utc_expected
        assert Chain({"created_at": "2026-10-15T12:00:00z"}).created_at.value(datetime) == utc_expected
        assert Chain({"created_at": "2026-10-15T12:00:00+00:00"}).created_at.value(datetime) == utc_expected
        assert Chain("2026-10-15T12:00:00.123456Z").value(datetime) == datetime(
            2026, 10, 15, 12, 0, 0, 123456, tzinfo=timezone.utc
        )
        assert Chain("2026-10-15T12:00:00+02:00").value(datetime) == datetime(
            2026, 10, 15, 12, 0, tzinfo=timezone(timedelta(hours=2))
        )
        assert Chain("2026-10-15T12:00:00").value(datetime) == datetime(2026, 10, 15, 12, 0)
        assert Chain("2026-10-15 12:00:00").value(datetime) == datetime(2026, 10, 15, 12, 0)
        assert Chain("2026-10-15").value(datetime) == datetime(2026, 10, 15, 0, 0)

    def test_date_parses_iso_date_and_datetime_strings(self):
        expected = date(2026, 10, 15)
        for raw in (
            "2026-10-15",
            "2026-10-15T12:00:00Z",
            "2026-10-15T12:00:00z",
            "2026-10-15T23:30:00+02:00",
            "2026-10-15 00:00:00",
        ):
            with self.subTest(raw=raw):
                result = Chain({"born_on": raw}).born_on.value(date)
                assert result == expected
                assert type(result) is date

    def test_strict_mode_and_diagnostics_on_valid_iso_strings(self):
        data = Chain({"created_at": "2026-10-15T12:00:00Z", "born_on": "2026-10-15"}, strict=True)
        dt_node = data.created_at
        d_node = data.born_on
        seen = []
        with on_missing(seen.append):
            assert dt_node.value(datetime) == datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc)
            assert d_node.value(date) == date(2026, 10, 15)
        assert seen == []
        assert dt_node.trace() == "created_at: resolved"
        assert d_node.trace() == "born_on: resolved"

    def test_invalid_strings_fall_back_and_report_diagnostics(self):
        sentinel = object()
        for raw in ("", "not-a-date", "2026-13-45", "2026-10-15Z", "10/15/2026", "Z", "z", " 2026-10-15 "):
            for target, label in ((datetime, "datetime"), (date, "date")):
                with self.subTest(raw=raw, target=label):
                    node = Chain({"when": raw}).when
                    seen = []
                    with on_missing(seen.append):
                        assert node.value(target) is None
                        assert node.value(target, default=sentinel) is sentinel
                    assert seen == [f"when ({label})", f"when ({label})"]
                    assert node.trace() == f"when: resolved, but {label}({raw!r}) failed"

                    strict_node = Chain({"when": raw}, strict=True).when
                    with self.assertRaises(CoercionError) as caught:
                        strict_node.value(target)
                    assert str(caught.exception) == f"when: resolved, but {label}({raw!r}) failed"

    def test_non_strings_keep_verbatim_path(self):
        sentinel = object()
        non_strings = (
            1760529600,
            1760529600.0,
            {"year": 2026},
            [2026, 10, 15],
            True,
            b"2026-10-15",
            datetime(2026, 10, 15, 12, 0, tzinfo=timezone.utc),
            date(2026, 10, 15),
        )
        for raw in non_strings:
            for target, label in ((datetime, "datetime"), (date, "date")):
                with self.subTest(raw=raw, target=label):
                    if isinstance(raw, target):
                        assert Chain(raw, strict=True).value(target) is raw
                        continue
                    node = Chain({"when": raw}).when
                    seen = []
                    with on_missing(seen.append):
                        assert node.value(target, default=sentinel) is sentinel
                    assert seen == [f"when ({label})"]
                    assert node.trace() == f"when: resolved, but {label}({raw!r}) failed"

                    strict_node = Chain({"when": raw}, strict=True).when
                    with self.assertRaises(CoercionError):
                        strict_node.value(target)

    def test_missing_and_none_inputs_unchanged(self):
        fallback_dt = datetime(2000, 1, 1, tzinfo=timezone.utc)
        fallback_d = date(2000, 1, 1)
        assert Chain({"when": None}).when.value(datetime, default=fallback_dt) == fallback_dt
        assert Chain({}).when.value(datetime, default=fallback_dt) == fallback_dt
        assert Chain({"when": None}).when.value(date, default=fallback_d) == fallback_d
        assert Chain({}).when.value(date, default=fallback_d) == fallback_d

        with self.assertRaises(MissingPathError):
            Chain({}, strict=True).when.value(datetime)
        with self.assertRaises(MissingPathError):
            Chain({}, strict=True).when.value(date)

    def test_str_subclass_is_parsed(self):
        class IsoStr(str):
            pass

        assert Chain(IsoStr("2026-10-15T12:00:00Z")).value(datetime) == datetime(
            2026, 10, 15, 12, 0, tzinfo=timezone.utc
        )
        assert Chain(IsoStr("2026-10-15")).value(date) == date(2026, 10, 15)

    def test_custom_callables_and_subclasses_are_untouched(self):
        class SubDateTime(datetime):
            pass

        class SubDate(date):
            pass

        sentinel = object()
        # Identity check: subclasses keep verbatim call behavior (TypeError -> fallback).
        assert Chain("2026-10-15T12:00:00Z").value(SubDateTime, default=sentinel) is sentinel
        assert Chain("2026-10-15").value(SubDate, default=sentinel) is sentinel
        assert Chain("2026-10-15").value(lambda v: f"raw:{v}") == "raw:2026-10-15"


class TestValueDoesNotShadowDictAccess(unittest.TestCase):
    """The new `.value` method takes precedence over a dict's "value" key.

    Users with a literal "value" key must use bracket access — same convention
    that already applies to "keys", "items", and "values".
    """

    def test_value_method_wins_over_value_key(self):
        c = Chain({"value": "from key"})
        # `.value` resolves to the method, not the dict entry.
        assert callable(c.value)
        # Bracket access still reaches the underlying entry.
        assert c["value"] == "from key"
