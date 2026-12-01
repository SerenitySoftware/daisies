import json
import sys
import unittest
from contextlib import suppress
from datetime import date, datetime, time, timezone
from decimal import Decimal
from enum import Enum, IntEnum

import pytest

from daisies import Chain


class JsonColor(Enum):
    RED = "red"
    DATES = {date(2026, 9, 30)}


class JsonNumber(IntEnum):
    ONE = 1


@pytest.mark.parametrize(
    "value, expected",
    [
        (date(2026, 9, 30), "2026-09-30"),
        (datetime(2026, 9, 30, 12, 5), "2026-09-30T12:05:00"),
        (datetime(2026, 9, 30, 12, 5, 0, 123, timezone.utc), "2026-09-30T12:05:00.000123+00:00"),
        (time(12, 5), "12:05:00"),
        (time(12, 5, tzinfo=timezone.utc), "12:05:00+00:00"),
        ({"a"}, ["a"]),
        (frozenset({"a"}), ["a"]),
        (set(), []),
        (frozenset(), []),
        (JsonColor.RED, "red"),
        (JsonColor.DATES, ["2026-09-30"]),
        (JsonNumber.ONE, 1),
        (b"hi", "b'hi'"),
        (Decimal("1.50"), "1.50"),
    ],
)
def test_json_default_conversions(value, expected):
    assert json.loads(Chain(value).json()) == expected
    assert json.loads(Chain({"nested": [value]}).json()) == {"nested": [expected]}
    # Unsupported keys take the repair path without changing value handling.
    assert json.loads(Chain({date(2026, 9, 30): value}).json()) == {"2026-09-30": expected}


@pytest.mark.parametrize("value", [datetime(2026, 9, 30, 12, 5), time(12, 5), {"a"}, frozenset({"a"}), JsonColor.RED])
def test_json_caller_default_overrides_conversions(value):
    assert Chain(value).json(default=lambda obj: "custom") == '"custom"'
    assert Chain({date(2026, 9, 30): value}).json(default=lambda obj: "custom") == '{"2026-09-30": "custom"}'


def test_json_set_conversion_keeps_all_values_without_mutation():
    tags = {"a", "b", "c"}
    assert set(json.loads(Chain(tags).json())) == tags
    assert tags == {"a", "b", "c"}


class JsonPayloadEnum(Enum):
    DATE_KEYS = {date(2026, 9, 30): datetime(2026, 9, 30, 12, 5)}
    MIXED_KEYS = {"b": 1, 2: "a"}


class JsonOuterEnum(Enum):
    INNER = JsonPayloadEnum.DATE_KEYS


def test_json_enum_with_non_json_keys_repairs():
    expected = {"2026-09-30": "2026-09-30T12:05:00"}
    assert json.loads(Chain(JsonPayloadEnum.DATE_KEYS).json()) == expected
    assert json.loads(Chain({"nested": [JsonPayloadEnum.DATE_KEYS]}).json()) == {"nested": [expected]}
    assert json.loads(Chain(JsonOuterEnum.INNER).json()) == expected
    assert json.loads(Chain({JsonPayloadEnum.DATE_KEYS}).json()) == [expected]
    assert json.loads(Chain(frozenset({JsonPayloadEnum.DATE_KEYS})).json()) == [expected]


def test_json_enum_with_mixed_keys_sort_keys():
    assert Chain(JsonPayloadEnum.MIXED_KEYS).json(sort_keys=True) == '{"2": "a", "b": 1}'


def test_json_enum_with_circular_value():
    node: dict[str, object] = {"name": "root"}
    node["self"] = node

    class CyclicEnum(Enum):
        CYCLE = node

    result = json.loads(Chain(CyclicEnum.CYCLE).json())
    assert result["name"] == "root"
    assert result["self"].startswith("{'name': 'root'")


def test_json_caller_default_still_sees_enum_with_date_keys_on_repair_path():
    result = Chain({date(2026, 9, 30): JsonPayloadEnum.DATE_KEYS}).json(default=lambda obj: "custom")
    assert result == '{"2026-09-30": "custom"}'


class TestJson(unittest.TestCase):
    """`.json()` serializes the wrapped value to a JSON string."""

    def test_serializes_dict(self):
        assert Chain({"a": 1}).json() == '{"a": 1}'

    def test_serializes_list(self):
        assert Chain([1, 2, 3]).json() == "[1, 2, 3]"

    def test_serializes_scalars(self):
        assert Chain(42).json() == "42"
        assert Chain("hi").json() == '"hi"'
        assert Chain(True).json() == "true"

    def test_missing_serializes_to_null(self):
        # Null-tolerant: a missing key serializes to JSON null, not an error.
        assert Chain({"a": 1}).missing.json() == "null"
        assert Chain(None).json() == "null"

    def test_indent_forwarded(self):
        assert Chain({"a": 1}).json(indent=2) == '{\n  "a": 1\n}'

    def test_kwargs_forwarded_to_dumps(self):
        # `default=` lets users serialize otherwise-unserializable values.
        result = Chain({"nums": {3, 1, 2}}).json(default=sorted)
        assert json.loads(result) == {"nums": [1, 2, 3]}

    def test_sort_keys_kwarg(self):
        assert Chain({"b": 1, "a": 2}).json(sort_keys=True) == '{"a": 2, "b": 1}'

    def test_roundtrips_after_navigation(self):
        data = Chain({"user": {"name": "Alice", "tags": ["x", "y"]}})
        assert json.loads(data.user.json()) == {"name": "Alice", "tags": ["x", "y"]}

    def test_unserializable_value_stringifies(self):
        # Values without a specific conversion keep the string fallback.
        from datetime import date
        from decimal import Decimal

        assert Chain({"when": date(2026, 7, 9)}).json() == '{"when": "2026-07-09"}'
        assert Chain(Decimal("1.5")).json() == '"1.5"'
        # A bare object() still produces a string rather than blowing up.
        result = Chain({"obj": object()}).json()
        assert json.loads(result)["obj"].startswith("<object object")

    def test_default_override_still_wins(self):
        # The permissive default is only a fallback — an explicit default= wins.
        result = Chain({"nums": {3, 1, 2}}).json(default=sorted)
        assert json.loads(result) == {"nums": [1, 2, 3]}

    def test_unserializable_key_stringifies(self):
        # The same promise on the other side of the colon: json.dumps takes
        # only str/int/float/bool/None as keys and its default= hook is never
        # consulted for them, so a date key used to raise TypeError while the
        # identical date as a *value* degraded to "2026-07-09".
        from datetime import date
        from decimal import Decimal

        assert Chain({date(2026, 7, 9): "a"}).json() == '{"2026-07-09": "a"}'
        assert Chain({Decimal("1.5"): "a"}).json() == '{"1.5": "a"}'
        assert Chain({(1, 2): "a"}).json() == '{"(1, 2)": "a"}'

    def test_unserializable_key_stringifies_at_any_depth(self):
        # The bad key is usually buried, not at the root.
        from datetime import date

        data = Chain({"by_day": [{date(2026, 7, 9): 3}]})
        assert json.loads(data.json()) == {"by_day": [{"2026-07-09": 3}]}

    def test_ordinary_keys_are_untouched(self):
        # Rewriting keys must not disturb the ones dumps already accepts.
        serialized = Chain({"a": 1, 2: "b", True: "c", None: "d"}).json()
        assert serialized == '{"a": 1, "2": "b", "true": "c", "null": "d"}'

    def test_skipkeys_still_wins(self):
        # An explicit skipkeys=True asks for the key to be dropped; dumps
        # never raises then, so the repair path never runs and the caller's
        # choice stands.
        from datetime import date

        assert Chain({date(2026, 7, 9): "a", "ok": 1}).json(skipkeys=True) == '{"ok": 1}'

    def test_self_referential_data_stringifies(self):
        # Data that refers back to itself makes dumps raise ValueError, which
        # default= cannot intercept either. It degrades to its string form
        # rather than escaping to the caller.
        node = {"name": "root"}
        node["self"] = node

        assert json.loads(Chain(node).json())["self"].startswith("{'name': 'root'")

    def test_default_still_sees_unserializable_values_on_the_repair_path(self):
        # Repairing keys must not swallow the caller's default= for values.
        from datetime import date

        result = Chain({date(2026, 7, 9): {3, 1, 2}}).json(default=sorted)
        assert json.loads(result) == {"2026-07-09": [1, 2, 3]}

    def test_sort_keys_with_mixed_key_types(self):
        # json.dumps sorts keys before rendering them, which raises TypeError
        # when a dict mixes int and str keys. Repairing keys to their JSON
        # string form lets sort_keys=True succeed.
        assert Chain({1: "a", "b": 2}).json(sort_keys=True) == '{"1": "a", "b": 2}'

    def test_sort_keys_preserves_json_spelling_for_bool_none_and_float(self):
        # True/False/None must render and sort as "true"/"false"/"null", not
        # Python's "True"/"False"/"None", and floats use JSON's spelling too.
        data = Chain({True: 1, False: 2, None: 3, 1.5: 4, float("inf"): 5, "m": 6})
        assert data.json(sort_keys=True) == '{"1.5": 4, "Infinity": 5, "false": 2, "m": 6, "null": 3, "true": 1}'

    def test_sort_keys_with_mixed_and_unsupported_keys_nested(self):
        from datetime import date

        data = Chain({"nested": [{date(2026, 7, 9): {3, 1, 2}, 1: "x", "a": "y"}]})
        result = data.json(sort_keys=True, default=sorted)
        assert result == '{"nested": [{"1": "x", "2026-07-09": [1, 2, 3], "a": "y"}]}'

    def test_sort_keys_with_skipkeys_still_drops_unsupported_keys(self):
        from datetime import date

        data = Chain({date(2026, 7, 9): "drop", 1: "b", "a": 2})
        assert data.json(sort_keys=True, skipkeys=True) == '{"1": "b", "a": 2}'

    def test_sort_keys_with_allow_nan_false_still_rejects_nan_float_key(self):
        with pytest.raises(ValueError):
            Chain({float("inf"): 1, "a": 2}).json(sort_keys=True, allow_nan=False)

    def test_sort_keys_homogeneous_int_keys_keep_stdlib_order(self):
        # When dumps accepts the dict directly, the fast path runs untouched.
        assert Chain({10: "b", 2: "a"}).json(sort_keys=True) == '{"2": "a", "10": "b"}'


@pytest.mark.parametrize("container", [dict, list, tuple])
@pytest.mark.parametrize("indent", [None, 0])
def test_deep_json_repair_matches_stdlib(container, indent):
    # Find a depth the active stdlib encoder supports, without changing the
    # process recursion limit. The C and indented encoders differ by version.
    from datetime import date

    depth = sys.getrecursionlimit() + 100
    expected = None
    while expected is None:
        assert depth > 0
        nested = "leaf"
        for _ in range(depth):
            nested = {"child": nested} if container is dict else container([nested])
        with suppress(RecursionError):
            expected = json.dumps({"2026-07-09": "x", "deep": nested}, indent=indent)
        depth //= 2

    assert Chain({date(2026, 7, 9): "x", "deep": nested}).json(indent=indent) == expected


def test_json_repair_tracks_ancestors_without_treating_shared_values_as_cycles():
    from datetime import date

    mapping = {"name": "root"}
    sequence = []
    mapping["self"] = mapping
    sequence.append(sequence)
    shared = {"cycle": mapping, "list": sequence}
    data = {date(2026, 7, 9): [shared, shared]}
    expected = {"cycle": {"name": "root", "self": str(mapping)}, "list": [str(sequence)]}

    assert json.loads(Chain(data).json()) == {"2026-07-09": [expected, expected]}
    assert mapping["self"] is mapping
    assert sequence[0] is sequence
    assert data[date(2026, 7, 9)][0] is shared


class TestDict(unittest.TestCase):
    """`.dict()` returns the wrapped value as a plain dict, or `{}`."""

    def test_returns_wrapped_dict(self):
        assert Chain({"a": 1, "b": 2}).dict() == {"a": 1, "b": 2}

    def test_returns_plain_dict_type(self):
        assert type(Chain({"a": 1}).dict()) is dict

    def test_returns_dict_after_navigation(self):
        data = Chain({"user": {"name": "Alice"}})
        assert data.user.dict() == {"name": "Alice"}

    def test_missing_returns_empty_dict(self):
        assert Chain({"a": 1}).missing.dict() == {}

    def test_none_returns_empty_dict(self):
        assert Chain(None).dict() == {}

    def test_non_dict_returns_empty_dict(self):
        assert Chain([1, 2, 3]).dict() == {}
        assert Chain("hello").dict() == {}
        assert Chain(42).dict() == {}

    def test_returns_a_copy(self):
        raw = {"a": 1}
        result = Chain(raw).dict()
        result["b"] = 2
        assert raw == {"a": 1}


class TestList(unittest.TestCase):
    """`.list()` returns the wrapped value as a plain list, or `[]`."""

    def test_returns_wrapped_list(self):
        assert Chain([1, 2, 3]).list() == [1, 2, 3]

    def test_returns_plain_list_type(self):
        assert type(Chain([1, 2, 3]).list()) is list

    def test_coerces_tuple_and_set(self):
        assert Chain((1, 2, 3)).list() == [1, 2, 3]
        assert sorted(Chain({1, 2, 3}).list()) == [1, 2, 3]

    def test_coerces_generator(self):
        assert Chain(range(3)).list() == [0, 1, 2]

    def test_returns_list_after_navigation(self):
        data = Chain({"names": ["Alice", "Bob"]})
        assert data.names.list() == ["Alice", "Bob"]

    def test_missing_returns_empty_list(self):
        assert Chain({"a": 1}).missing.list() == []

    def test_none_returns_empty_list(self):
        assert Chain(None).list() == []

    def test_string_returns_empty_list(self):
        # Strings are iterable but not list-like — don't explode into chars.
        assert Chain("hello").list() == []

    def test_dict_returns_empty_list(self):
        assert Chain({"a": 1}).list() == []

    def test_scalar_returns_empty_list(self):
        assert Chain(42).list() == []

    def test_returns_a_copy(self):
        raw = [1, 2, 3]
        result = Chain(raw).list()
        result.append(4)
        assert raw == [1, 2, 3]


class TestSerializationDoesNotShadowKeys(unittest.TestCase):
    """The new methods take precedence over dict keys of the same name.

    Same convention as `.value`, `.keys`, `.items`, `.values`: users with a
    literal "json"/"dict"/"list" key must reach it via bracket access.
    """

    def test_methods_win_over_keys(self):
        c = Chain({"json": "x", "dict": "y", "list": "z"})
        assert callable(c.json)
        assert callable(c.dict)
        assert callable(c.list)
        # Bracket access still reaches the underlying entries.
        assert c["json"] == "x"
        assert c["dict"] == "y"
        assert c["list"] == "z"
