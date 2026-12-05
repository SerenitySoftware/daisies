import json
import math
import sys
import unittest
from contextlib import suppress
from datetime import date, datetime, time, timezone
from decimal import Decimal
from enum import Enum, IntEnum

import pytest

from daisies import Chain, MissingPathError


class Color(Enum):
    RED = "red"


class CustomEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat() + "Z"
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, Enum):
            return obj.value
        return super().default(obj)


class TestJsonEncoder:
    def test_custom_conversions_match_json_dumps(self):
        raw = {"when": datetime(2026, 9, 30, 12, 5), "amt": Decimal("1.50"), "c": Color.RED}
        assert Chain(raw).json(cls=CustomEncoder) == json.dumps(raw, cls=CustomEncoder)

    def test_refused_values_stringify_without_losing_custom_conversions(self):
        raw = {"amt": Decimal("1.50"), "unsupported": 2 + 3j}
        assert json.loads(Chain(raw).json(cls=CustomEncoder)) == {"amt": 1.5, "unsupported": "(2+3j)"}

    def test_explicit_default_takes_precedence(self):
        raw = {"amt": Decimal("1.50")}
        assert Chain(raw).json(cls=CustomEncoder, default=str) == json.dumps(raw, cls=CustomEncoder, default=str)

    def test_explicit_none_default_uses_encoder_method(self):
        raw = {"amt": Decimal("1.50")}
        assert Chain(raw).json(cls=CustomEncoder, default=None) == json.dumps(raw, cls=CustomEncoder, default=None)

    def test_explicit_default_errors_still_surface(self):
        with pytest.raises(TypeError):
            Chain(Decimal("1.50")).json(cls=CustomEncoder, default=sorted)

    def test_repair_keeps_encoder_and_string_fallback(self):
        from datetime import date

        raw = {date(2026, 7, 9): [Decimal("1.50"), 2 + 3j]}
        assert json.loads(Chain(raw).json(cls=CustomEncoder)) == {"2026-07-09": [1.5, "(2+3j)"]}

    def test_encoder_uses_requested_options(self):
        class OptionsEncoder(json.JSONEncoder):
            def default(self, obj):
                return {"indent": self.indent, "ensure_ascii": self.ensure_ascii}

        raw = [object()]
        options = {"indent": 2, "ensure_ascii": False, "sort_keys": True}
        assert Chain(raw).json(cls=OptionsEncoder, **options) == json.dumps(raw, cls=OptionsEncoder, **options)

    def test_none_cls_keeps_string_fallback(self):
        assert Chain(Decimal("1.50")).json(cls=None) == '"1.50"'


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


def test_json_encoder_fallback_repairs_enum_with_non_json_keys():
    expected = {"k": {"2026-09-30": "2026-09-30T12:05:00"}}
    result = Chain({"k": JsonPayloadEnum.DATE_KEYS}).json(cls=json.JSONEncoder)
    assert json.loads(result) == expected


def test_json_encoder_handles_enums_inside_fallback_containers():
    class Encoder(json.JSONEncoder):
        def default(self, obj):
            if obj is JsonColor.RED:
                return "custom red"
            return super().default(obj)

    assert json.loads(Chain({JsonColor.RED}).json(cls=Encoder)) == ["custom red"]
    assert json.loads(Chain(frozenset({JsonColor.RED})).json(cls=Encoder)) == ["custom red"]
    expected = {"2026-09-30": "2026-09-30T12:05:00"}
    assert json.loads(Chain({JsonOuterEnum.INNER}).json(cls=Encoder)) == [expected]


def test_json_encoder_handles_sets_inside_fallback_containers():
    class Encoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, (set, frozenset)) and obj == {"a"}:
                return "custom set"
            return super().default(obj)

    class Payload(Enum):
        SET = {"nested": {"a"}}
        FROZENSET = {"nested": frozenset({"a"})}
        REFUSED_SET = {"nested": {"b"}}
        REFUSED_FROZENSET = {"nested": frozenset({"b"})}

    for value in (Payload.SET, Payload.FROZENSET):
        assert json.loads(Chain(value).json(cls=Encoder)) == {"nested": "custom set"}
    assert json.loads(Chain({frozenset({"a"})}).json(cls=Encoder)) == ["custom set"]
    assert json.loads(Chain(frozenset({frozenset({"a"})})).json(cls=Encoder)) == ["custom set"]
    for value in (Payload.REFUSED_SET, Payload.REFUSED_FROZENSET):
        assert json.loads(Chain(value).json(cls=Encoder)) == {"nested": ["b"]}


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

    def test_sort_keys_with_allow_nan_false_stringifies_nonfinite_float_key(self):
        assert Chain({float("inf"): 1, "a": 2}).json(sort_keys=True, allow_nan=False) == '{"a": 2, "inf": 1}'

    def test_sort_keys_homogeneous_int_keys_keep_stdlib_order(self):
        # When dumps accepts the dict directly, the fast path runs untouched.
        assert Chain({10: "b", 2: "a"}).json(sort_keys=True) == '{"2": "a", "10": "b"}'


class TestJsonAllowNan:
    def test_default_allow_nan_preserves_stdlib_tokens(self):
        raw = {"temp": float("nan"), "hi": float("inf"), "lo": float("-inf")}
        assert Chain(raw).json() == '{"temp": NaN, "hi": Infinity, "lo": -Infinity}'
        assert Chain({float("nan"): 1}).json() == '{"NaN": 1}'

    def test_default_allow_nan_on_repair_path_keeps_nonfinite_floats(self):
        raw = {date(2026, 7, 9): float("nan"), float("inf"): 1}
        assert Chain(raw).json() == '{"2026-07-09": NaN, "Infinity": 1}'

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_allow_nan_false_degrades_root_nonfinite_float_to_null(self, bad):
        assert Chain(bad).json(allow_nan=False) == "null"

    def test_allow_nan_false_degrades_nested_nonfinite_float_values_to_null(self):
        raw = {
            "temp": float("nan"),
            "n": {"x": float("-inf"), "y": (1.5, float("inf"), 0.0)},
            "items": [float("nan"), 2, "ok", True, None],
        }
        rendered = Chain(raw).json(allow_nan=False)

        def reject_constant(token):
            raise AssertionError(f"unexpected non-JSON constant: {token}")

        assert json.loads(rendered, parse_constant=reject_constant) == {
            "temp": None,
            "n": {"x": None, "y": [1.5, None, 0.0]},
            "items": [None, 2, "ok", True, None],
        }

    def test_allow_nan_false_stringifies_nonfinite_float_keys(self):
        raw = {
            float("nan"): 1,
            float("inf"): 2,
            float("-inf"): 3,
            1.5: 4,
            2: "two",
            "nested": {float("inf"): float("nan")},
        }
        assert Chain(raw).json(allow_nan=False) == (
            '{"nan": 1, "inf": 2, "-inf": 3, "1.5": 4, "2": "two", "nested": {"inf": null}}'
        )

    def test_allow_nan_false_with_sort_keys_and_mixed_keys(self):
        raw = {float("nan"): float("inf"), float("-inf"): 1, 1.5: 2, "a": 3}
        assert Chain(raw).json(sort_keys=True, allow_nan=False) == '{"-inf": 1, "1.5": 2, "a": 3, "nan": null}'

    def test_allow_nan_false_with_skipkeys(self):
        raw = {date(2026, 7, 9): "drop", float("inf"): float("nan"), "ok": 1}
        assert Chain(raw).json(skipkeys=True, allow_nan=False) == '{"inf": null, "ok": 1}'

    def test_allow_nan_false_with_custom_encoder_and_default(self):
        raw = {"amt": Decimal("1.50"), "temp": float("nan"), "unsupported": 2 + 3j}
        assert json.loads(Chain(raw).json(cls=CustomEncoder, allow_nan=False)) == {
            "amt": 1.5,
            "temp": None,
            "unsupported": "(2+3j)",
        }
        assert json.loads(Chain({"nums": {3, 1, 2}, "x": float("inf")}).json(default=sorted, allow_nan=False)) == {
            "nums": [1, 2, 3],
            "x": None,
        }

    def test_allow_nan_false_with_cycle_and_nonfinite_float(self):
        node = {"temp": float("nan")}
        node["self"] = node
        parsed = json.loads(Chain(node).json(allow_nan=False))
        assert parsed["temp"] is None
        assert parsed["self"].startswith("{'temp': nan")

    def test_allow_nan_false_respects_strict_mode(self):
        with pytest.raises(MissingPathError):
            Chain({}, strict=True).missing.json(allow_nan=False)
        assert Chain({"x": float("nan")}, strict=True).json(allow_nan=False) == '{"x": null}'

    def test_allow_nan_false_does_not_mutate_input(self):
        raw = {"temp": float("nan"), "vals": [float("inf")]}
        assert Chain(raw).json(allow_nan=False) == '{"temp": null, "vals": [null]}'
        assert math.isnan(raw["temp"])
        assert math.isinf(raw["vals"][0])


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
