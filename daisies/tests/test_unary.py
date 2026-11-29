import operator
from contextlib import nullcontext
from decimal import Decimal
from fractions import Fraction

import pytest

from daisies import Chain, MissingPathError, strict

OPERATIONS = [operator.neg, operator.pos, abs, round, lambda value: round(value, 2)]


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("value", [-12, 0, 2.675, Decimal("-12.345"), Fraction(-7, 3)])
def test_numeric_operations_match_the_wrapped_value(operation, value):
    result = operation(Chain({"number": value}).number)
    assert isinstance(result, Chain)
    assert result.value() == operation(value)
    assert type(result.value()) is type(operation(value))
    assert (result + 1).value() == operation(value) + 1


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("node", [Chain(None), Chain({}).missing, Chain({}).keys])
def test_null_and_missing_values_use_zero(operation, node):
    result = operation(node)
    assert isinstance(result, Chain)
    assert result.value() == 0


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("ambient", [False, True])
def test_strict_mode_names_the_missing_hop(operation, ambient):
    node = Chain({}, strict=None if ambient else True).order.price
    with strict() if ambient else nullcontext():
        with pytest.raises(MissingPathError, match="order.price: missing at order"):
            operation(node)


@pytest.mark.parametrize("operation", OPERATIONS)
def test_explicit_none_is_allowed_in_strict_mode(operation):
    assert operation(Chain(None, strict=True)).value() == 0


@pytest.mark.parametrize("operation", OPERATIONS)
def test_pinned_tolerant_mode_allows_missing_values(operation):
    with strict():
        assert operation(Chain({}, strict=False).missing).value() == 0


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("value", ["12", {}, []])
def test_wrong_types_still_raise(operation, value):
    with pytest.raises(TypeError):
        operation(Chain(value))


@pytest.mark.parametrize("digits", [None, 0, 2, -2])
def test_round_delegates_precision(digits):
    assert round(Chain(125.625), digits).value() == round(125.625, digits)


def test_round_delegates_custom_protocol():
    calls = []

    class Number:
        def __round__(self, *args):
            calls.append(args)
            return 7

    node = Chain(Number())
    assert round(node).value() == 7
    assert round(node, None).value() == 7
    assert round(node, 2).value() == 7
    assert calls == [(), (), (2,)]


def test_round_rejects_invalid_precision():
    with pytest.raises(TypeError):
        round(Chain(1.5), "2")


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("mode", [False, True])
def test_results_keep_pinned_strict_mode(operation, mode):
    result = operation(Chain(2, strict=mode)).missing
    if mode:
        with pytest.raises(MissingPathError):
            result.value()
    else:
        with strict():
            assert result.value() is None
