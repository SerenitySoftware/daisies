# Changelog

## 0.5.1 — 2026-12-09

- `.value(time)` now parses ISO 8601 time strings, including fractional seconds,
  UTC offsets and trailing `Z`/`z`, so time values can round-trip through `.json()`.
  Invalid strings keep the usual default and strict-mode behavior; non-string
  inputs keep Python's `time()` behavior and existing time objects pass through.

- `.json()` now converts `date`, `datetime`, and `time` values to ISO 8601 strings,
  `set` and `frozenset` values to JSON arrays, and `Enum` members to their values,
  including nested values under fallback serialization and custom `cls=` encoders.

- Added documentation, changelog, and issue tracker links to PyPI package metadata.

- Tested and declared Python 3.14 support.

## 0.5.0 — 2026-12-04

- String bracket keys now read attributes on plain objects, so variable keys
  work on dataclasses and SDK responses. Containers and scalars keep their
  existing bracket behavior.

- Failed navigation past an explicit `None` now names the null parent in
  `.trace()` and strict errors, such as `user.address: missing (user is None)`.
  `on_missing` still reports the failed child hop once.

- `.require()` raises `MissingPathError` with the path's trace when a field is
  absent and returns the same chain when present, including explicit `None`.
  The error carries the same nearby-key and parent-type hints as strict mode,
  such as `user.emial: missing (did you mean 'email'?)`.
  Later navigation and optional fields keep their existing strictness.

- `.fallback(other, on_none=True)` now skips explicit `None` values as well as
  missing paths, keeping the result wrapped for further navigation. The default
  still keeps explicit nulls; other resolved values always win.

- Behavior change: `.value(datetime)` and `.value(date)` on a `str` now parse
  ISO 8601 strings via `datetime.fromisoformat()` (normalizing a trailing
  `Z`/`z` to `+00:00`, then `.date()` for `date`) instead of always falling
  back on `TypeError`. Unparseable strings and non-string inputs (such as
  epoch numbers) stay coercion failures.

- Behavior change: `.value(Decimal)` on a `float` now converts via
  `Decimal(str(value))` so JSON numbers such as `19.99` become
  `Decimal('19.99')` instead of their binary floating-point expansion.
  `int`, `str`, and `Decimal` inputs keep `Decimal()` verbatim.

- `.json(allow_nan=False)` now honors the never-raise promise: non-finite floats
  (`NaN`, `Infinity`, `-Infinity`) degrade to JSON `null` as values and to their
  string form (`"nan"`, `"inf"`, `"-inf"`) as dict keys instead of raising
  `ValueError`. Default `.json()` (`allow_nan=True`) output is unchanged.

- Absent IPython display probes (`_ipython_*`, `_repr_*`) and Django callable
  flags (`do_not_call_in_templates`, `alters_data`) now raise `AttributeError`
  without adding missing paths or notifying `on_missing`. Real keys and object
  attributes still win; bracket reads and other private names keep safe navigation.

- Behavior change: `.pluck()` now reports each requested key that is absent to
  `on_missing`, using its source bracket path such as `user['email']`. The
  projection is unchanged: the key is still left out, `.trace()` still says
  `resolved`, `.exists()` stays `True`, and strict mode does not raise.

- Document that wrapped-value method calls return raw results and end safe
  navigation, with examples for rewrapping and explicit defaults.

- Behavior change: `.value(bool)` on a string now parses `"true"`, `"1"`,
  `"yes"`, and `"on"` as `True` and `"false"`, `"0"`, `"no"`, `"off"`, and
  `""` as `False` (case-insensitively, ignoring surrounding whitespace),
  treating any other text as a coercion failure instead of returning `True`.
  Non-strings keep Python's `bool()` behavior.

- Behavior change: `.value(str)`, `.value(list)`/`.value(tuple)`/`.value(set)`/`.value(frozenset)`,
  and `.value(dict)` now treat mismatched container kinds as coercion failures instead
  of returning a Python repr, string characters, or mapping keys. They fall back to
  `default` (or raise `CoercionError` in strict mode without a default) and report
  to `on_missing` and `.trace()`.

- Behavior change: a wrapped string now iterates as empty instead of yielding
  its characters, matching `.list()`; use `.value()` to iterate the characters.

- Behavior change: `.values()` and `.items()` now return Chain-wrapped values
  with key paths (keys stay raw); use `.value()` for raw data. Iterating a dict
  directly now reports key paths such as `users['u1']`.

- Behavior change: a dotted builtin-method name no longer resolves as a field
  unless called. For example, a string's `.title` now reports missing, uses
  defaults and raises on strict unwrap, while `.title()` still calls the method.
  Real keys, stored attributes and custom Python methods keep their behavior.

- Bare `on_missing(callback)` registrations now apply across threads, including
  existing thread pools. The `with` form stays scoped to the current thread or
  async context; `with on_missing(None)` temporarily mutes that context.

- Arithmetic results retain pinned strict mode and extend the source trace
  with the operator method. Missing operands stay missing in the result,
  with their original failed path, while tolerant numeric defaults stay the same.

- F-strings and `format()` now apply format specs to the wrapped value,
  including numbers, strings and dates. Missing paths produce empty text in
  tolerant mode and still raise in strict mode; explicit `None` keeps Python's
  formatting behavior.

- An uncalled `.keys`, `.values`, or `.items` on a dict without that key now
  reads as missing data. Strict data reads raise, defaults work, and `on_missing`
  reports the first data use once per node. Calling the dict view keeps its
  prior behavior, including in strict mode; real keys and attributes still win.
