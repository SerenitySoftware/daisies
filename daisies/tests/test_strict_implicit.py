import operator
from contextlib import nullcontext

import pytest

from daisies import Chain, MissingPathError, strict

ARITHMETIC = [operator.add, operator.sub, operator.mul, operator.truediv, operator.floordiv, operator.mod, operator.pow]
ORDERING = [operator.lt, operator.le, operator.gt, operator.ge]
CONVERSIONS = [int, float, operator.index, lambda node: f"Order {node}", lambda node: format(node, ">10")]


@pytest.mark.parametrize("unwrap", CONVERSIONS)
@pytest.mark.parametrize("ambient", [False, True])
def test_implicit_unwrap_names_the_missing_hop(unwrap, ambient):
    node = Chain({"user": {}}, strict=None if ambient else True).user.address.city
    with strict() if ambient else nullcontext():
        with pytest.raises(MissingPathError) as caught:
            unwrap(node)
    assert str(caught.value) == "user.address.city: missing at user.address"


@pytest.mark.parametrize("operation", ARITHMETIC + ORDERING)
@pytest.mark.parametrize("other", [0, 2, None, Chain(0), Chain(2), Chain(None)])
@pytest.mark.parametrize("missing_on_right", [False, True])
@pytest.mark.parametrize("ambient", [False, True])
def test_operators_check_both_operands_before_short_circuiting(operation, other, missing_on_right, ambient):
    node = Chain({}, strict=None if ambient else True).missing
    left, right = (other, node) if missing_on_right else (node, other)
    with strict() if ambient else nullcontext():
        with pytest.raises(MissingPathError) as caught:
            operation(left, right)
    assert str(caught.value) == "missing: missing"


@pytest.mark.parametrize("operation", ARITHMETIC + ORDERING)
def test_a_tolerant_missing_receiver_cannot_hide_a_strict_missing_operand(operation):
    left = Chain({}, strict=False).left
    right = Chain({}, strict=True).right
    with pytest.raises(MissingPathError, match="right: missing"):
        operation(left, right)


@pytest.mark.parametrize("mode", [None, False, True])
def test_inspection_stays_silent(mode):
    node = Chain({}, strict=mode).missing
    with strict():
        assert repr(node) == str(node) == "None"
        assert f"{node!s}" == f"{node!r}" == "None"
        assert not node
        assert node == None
        assert None == node
        assert node != 1
        assert not node.exists()
        assert node.is_missing()
        assert node.trace() == "missing: missing"


@pytest.mark.parametrize("mode", [None, False])
def test_tolerant_defaults_are_unchanged(mode):
    node = Chain({}, strict=mode).missing
    assert f"Order {node}" == "Order None"
    assert int(node) == operator.index(node) == 0
    assert float(node) == 0.0
    assert node + 5 == 5
    assert 5 + node == 5
    assert not (node > 18)


def test_pinned_tolerant_chains_opt_out_of_implicit_checks():
    node = Chain({}, strict=False).missing
    with strict():
        assert f"{node}" == "None"
        assert int(node) == operator.index(node) == 0
        assert float(node) == 0.0
        assert node + 5 == 5
        assert 5 * node == 0
        assert node < 18


@pytest.mark.parametrize("mode", [None, False, True])
def test_resolved_and_explicitly_handled_values_keep_their_behavior(mode):
    data = Chain({"n": 6, "null": None}, strict=mode)
    with strict():
        assert f"{data.n}" == "6"
        assert int(data.n) == operator.index(data.n) == 6
        assert float(data.n) == 6.0
        assert data.n + Chain(2) == 8
        assert data.n > Chain(2)
        assert data.n - Chain(None) == 6
        assert f"{data.null}" == "None"
        assert int(data.null) == operator.index(data.null) == 0
        assert float(data.null) == 0.0
        assert data.null + 5 == 5
        assert data.null < 18
        assert data.missing.value(int, default=0) + 5 == 5
        assert int(data.missing.fallback(2)) == 2
        # Nonempty format specs retain object.__format__'s existing limit.
        with pytest.raises(TypeError):
            format(data.n, "04d")
