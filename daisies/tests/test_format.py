from datetime import date

import pytest

from daisies import Chain, on_missing


@pytest.mark.parametrize("mode", [None, False, True])
@pytest.mark.parametrize(
    "raw, spec",
    [(12.345, ".2f"), ("Ada", ">10"), (date(2026, 9, 21), "%Y-%m-%d"), (12345, ","), (0, "04d"), (None, "")],
)
def test_present_values_use_native_formatting(raw, spec, mode):
    # Use bracket navigation for a key that shadows a Chain method.
    node = Chain({"value": raw}, strict=mode)["value"]
    assert format(node, spec) == format(raw, spec)
    assert f"{node:{spec}}" == format(raw, spec)


def test_custom_formatter_receives_the_spec_even_when_empty():
    class Custom:
        def __format__(self, spec):
            return f"custom({spec})"

    assert format(Chain(Custom()), "special") == "custom(special)"
    assert f"{Chain(Custom())}" == "custom()"


@pytest.mark.parametrize("raw, spec, error", [(None, ">10", TypeError), (12, "invalid", ValueError)])
def test_invalid_specs_keep_native_errors(raw, spec, error):
    with pytest.raises(error):
        format(Chain(raw), spec)


@pytest.mark.parametrize("spec", ["", ".2f", ">10", "%Y-%m-%d", ","])
def test_missing_values_format_as_empty_text(spec):
    node = Chain({}).order.total
    assert format(node, spec) == ""
    assert f"Total: ${node:{spec}}" == "Total: $"
    assert str(node) == "None"


def test_formatting_a_missing_dict_view_reports_it_once():
    seen = []
    with on_missing(seen.append):
        node = Chain({"user": {}}).user.items
        assert seen == []
        assert format(node, ".2f") == format(node) == ""
        assert seen == ["user.items"]
        assert node() == []
