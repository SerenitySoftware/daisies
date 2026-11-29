import copy
import operator
import pickle

import pytest

from daisies import Chain, MissingPathError, on_missing, strict

BINARY = [
    ("add", operator.add),
    ("sub", operator.sub),
    ("mul", operator.mul),
    ("truediv", operator.truediv),
    ("floordiv", operator.floordiv),
    ("mod", operator.mod),
    ("pow", operator.pow),
]
UNARY = [("neg", operator.neg), ("pos", operator.pos), ("abs", abs), ("round", round)]


@pytest.mark.parametrize("name,operation", BINARY)
@pytest.mark.parametrize("reflected", [False, True])
@pytest.mark.parametrize("value", [None, 0, 6])
@pytest.mark.parametrize("mode", [None, False, True])
def test_binary_results_keep_the_receiver_path_and_mode(name, operation, reflected, value, mode):
    node = Chain({"order": {"total": value}}, strict=mode).order.total
    result = operation(2, node) if reflected else operation(node, 2)
    method = f"__{'r' if reflected else ''}{name}__"
    path = f"order.total.{method}()"
    assert result.trace() == f"{path}: resolved"
    assert result.exists()
    assert node.trace() == f"order.total: resolved{' (None)' if value is None else ''}"
    assert node.value() is value
    with strict():
        if mode is False:
            assert result.typo.value() is None
        else:
            with pytest.raises(MissingPathError, match=path.replace("(", r"\(").replace(")", r"\)")):
                result.typo.value()
    if mode is True:
        with pytest.raises(MissingPathError):
            result.typo.value()
    else:
        assert result.typo.value() is None


@pytest.mark.parametrize("name,operation", BINARY)
@pytest.mark.parametrize("reflected", [False, True])
def test_missing_receiver_keeps_the_original_miss_and_computed_default(name, operation, reflected):
    node = Chain({"order": {}}, strict=False).order.total
    result = operation(2, node) if reflected else operation(node, 2)
    method = f"__{'r' if reflected else ''}{name}__"
    assert result.trace() == f"order.total.{method}(): missing at order.total"
    assert result.is_missing()
    assert not result.exists()
    expected = {"add": 2, "sub": 2 if reflected else -2}.get(name, 0)
    assert result.value() == expected
    assert node.trace() == "order.total: missing"
    assert result.fallback(99).value() == 99


@pytest.mark.parametrize("name,operation", BINARY)
def test_missing_right_operand_keeps_its_origin(name, operation):
    data = Chain({"order": {"total": 6}})
    result = operation(data.order.total, data.order.discount)
    assert result.trace() == f"order.total.__{name}__(): missing at order.discount"
    assert result.is_missing()
    assert result.value() == (6 if name in ("add", "sub") else 0)


@pytest.mark.parametrize("name,operation", UNARY)
def test_unary_results_keep_path_and_missing_origin(name, operation):
    data = Chain({"order": {"total": -6}})
    assert operation(data.order.total).trace() == f"order.total.__{name}__(): resolved"
    result = operation(data.order.missing)
    assert result.trace() == f"order.missing.__{name}__(): missing at order.missing"
    assert result.is_missing()
    assert result.value() == 0


def test_precision_and_repeated_arithmetic_extend_the_path():
    node = Chain({"price": 1.234}).price
    result = round(node, 2) * 2 + 1
    assert result.value() == 3.46
    assert result.trace() == "price.__round__().__mul__().__add__(): resolved"


def test_observers_see_the_derived_path_without_duplicate_misses():
    seen = []
    with on_missing(seen.append):
        data = Chain({"order": {"total": 6}})
        result = data.order.missing + 5
        assert result.value() == 5
        assert seen == ["order.missing"]
        assert result.anything.value() is None
        assert seen == ["order.missing"]
        assert (data.order.total * 2).anything.value() is None
    assert seen == ["order.missing", "order.total.__mul__().anything"]


def test_none_shortcut_returns_a_new_result_without_changing_other_operand():
    source = Chain({"total": None}, strict=True).total
    other = Chain({"discount": 3}, strict=False).discount
    result = source + other
    assert result is not other
    assert result.trace() == "total.__add__(): resolved"
    assert other.trace() == "discount: resolved"
    with pytest.raises(MissingPathError):
        result.typo.value()


def test_first_missing_operand_wins_and_survives_more_arithmetic_and_copy():
    data = Chain({"order": {}})
    result = (data.order.first + data.order.second) * 2
    for restored in (result, copy.copy(result), copy.deepcopy(result), pickle.loads(pickle.dumps(result))):
        assert restored.trace() == "order.first.__add__().__mul__(): missing at order.first"
        assert restored.is_missing()
        assert restored.value() == 0


def test_missing_right_operand_keeps_error_hints_when_context_turns_strict():
    data = Chain({"order": {"total": 6, "discount": 2}})
    result = data.order.total + data.order.discont
    with strict():
        with pytest.raises(MissingPathError, match=r"missing at order.discont \(did you mean 'discount'\?\)"):
            result.value()
