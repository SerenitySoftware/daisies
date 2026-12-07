import json
from datetime import date, datetime, time, timedelta, timezone

import pytest

from daisies import Chain, CoercionError, MissingPathError, on_missing, strict


@pytest.mark.parametrize("strict_mode", [False, True])
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("00:00:00", time()),
        ("23:59:59.999999", time(23, 59, 59, 999999)),
        ("12", time(12)),
        ("12:05", time(12, 5)),
        ("12:05:00", time(12, 5)),
        ("12:05:30.123", time(12, 5, 30, 123000)),
        ("12:05:30.123456", time(12, 5, 30, 123456)),
        ("12:05:30+00:00", time(12, 5, 30, tzinfo=timezone.utc)),
        ("12:05:30+05:30", time(12, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))),
        ("12:05:30-04:00", time(12, 5, 30, tzinfo=timezone(timedelta(hours=-4)))),
        (
            "12:05:30+05:30:15.123456",
            time(12, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30, seconds=15, microseconds=123456))),
        ),
        ("12:05:00Z", time(12, 5, tzinfo=timezone.utc)),
        ("12:05:00z", time(12, 5, tzinfo=timezone.utc)),
        ("12:05:30.123456Z", time(12, 5, 30, 123456, tzinfo=timezone.utc)),
        ("12:05:30.123456z", time(12, 5, 30, 123456, tzinfo=timezone.utc)),
    ],
)
def test_value_time_parses_iso_strings(raw, expected, strict_mode):
    node = Chain({"opens": raw}, strict=strict_mode).opens
    seen = []
    with on_missing(seen.append):
        result = node.value(time)
    assert type(result) is time
    assert result == expected
    assert result.isoformat() == expected.isoformat()
    assert node.trace() == "opens: resolved"
    assert seen == []


@pytest.mark.parametrize("strict_mode", [False, True])
@pytest.mark.parametrize(
    "original",
    [
        time(),
        time(12, 5),
        time(23, 59, 59, 999999),
        time(12, 5, tzinfo=timezone.utc),
        time(12, 5, 30, 123456, tzinfo=timezone(timedelta(hours=5, minutes=30))),
        time(12, 5, tzinfo=timezone(timedelta(hours=-4))),
    ],
)
def test_value_time_round_trips_chain_json(original, strict_mode):
    scalar = json.loads(Chain(original).json())
    nested = json.loads(Chain({"schedule": {"opens": original}}).json())
    assert scalar == original.isoformat()
    assert Chain(scalar, strict=strict_mode).value(time).isoformat() == original.isoformat()
    assert Chain(nested, strict=strict_mode).schedule.opens.value(time).isoformat() == original.isoformat()


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not-a-time",
        "25:00:00",
        "12:60:00",
        "12:05:60",
        "-01:00:00",
        "2026-12-07",
        "2026-12-07T12:05:00",
        "12/05/00",
        " 12:05:00",
        "12:05:00 ",
        "Z",
        "z",
        "12:05:00ZZ",
        "12:05:00zz",
        "12:05:00+00:00Z",
        "12:05:00+00:00z",
        "12:05:00+24:00",
    ],
)
def test_value_time_invalid_strings_follow_coercion_rules(raw):
    fallback = object()
    for strict_mode in (False, True):
        node = Chain({"opens": raw}, strict=strict_mode).opens
        seen = []
        with on_missing(seen.append):
            if strict_mode:
                with pytest.raises(CoercionError) as caught:
                    node.value(time)
                assert str(caught.value) == f"opens: resolved, but time({raw!r}) failed"
            else:
                assert node.value(time) is None
            assert node.value(time, default=fallback) is fallback
            assert node.value(time, default=None) is None
        assert seen == ["opens (time)"] * 3
        assert node.trace() == f"opens: resolved, but time({raw!r}) failed"
        assert node.value() == raw


def test_value_time_ambient_strictness_and_override():
    with strict():
        assert Chain("12:05:00Z").value(time) == time(12, 5, tzinfo=timezone.utc)
        with pytest.raises(CoercionError):
            Chain("bad").value(time)
        assert Chain("bad").value(time, default="fallback") == "fallback"
        assert Chain("bad", strict=False).value(time) is None


@pytest.mark.parametrize("raw", ["12:05:30.1", "120530", "T12:05:30", "12:05:30,123456", "24:00:00"])
def test_value_time_follows_runtime_fromisoformat_formats(raw):
    # Accepted ISO formats vary by Python version, as they do for date/datetime.
    try:
        expected = time.fromisoformat(raw)
    except ValueError:
        assert Chain(raw).value(time) is None
        with pytest.raises(CoercionError):
            Chain(raw, strict=True).value(time)
    else:
        assert Chain(raw, strict=True).value(time) == expected


@pytest.mark.parametrize("raw", [1.5, {}, [], b"12:05:00", date(2026, 12, 7), datetime(2026, 12, 7), 24, -1])
def test_value_time_invalid_non_strings_keep_coercion_rules(raw):
    fallback = object()
    assert Chain(raw).value(time) is None
    assert Chain(raw, strict=True).value(time, default=fallback) is fallback
    with pytest.raises(CoercionError):
        Chain(raw, strict=True).value(time)


@pytest.mark.parametrize("raw", [0, 12, 23, True, False])
def test_value_time_valid_non_strings_keep_constructor_behavior(raw):
    assert Chain(raw, strict=True).value(time) == time(raw)


def test_value_time_missing_and_none_keep_default_rules():
    fallback = time(9)
    for strict_mode in (False, True):
        assert Chain(None, strict=strict_mode).value(time) is None
        assert Chain(None, strict=strict_mode).value(time, default=fallback) is fallback
        assert Chain({}, strict=strict_mode).opens.value(time, default=fallback) is fallback
    assert Chain({}).opens.value(time) is None
    with pytest.raises(MissingPathError):
        Chain({}, strict=True).opens.value(time)


def test_value_time_existing_instances_and_custom_callables():
    class SubTime(time):
        pass

    class IsoStr(str):
        pass

    seen = []
    with on_missing(seen.append):
        for raw in (time(12, 5), time(12, 5, tzinfo=timezone.utc), SubTime(12, 5)):
            assert Chain(raw, strict=True).value(time) is raw
        assert Chain(IsoStr("12:05:00z")).value(time) == time(12, 5, tzinfo=timezone.utc)
    assert seen == []
    fallback = object()
    assert Chain("12:05:00").value(SubTime, default=fallback) is fallback
    assert Chain("12:05:00").value(lambda raw: f"raw:{raw}") == "raw:12:05:00"
