import copy
import pickle

import pytest

from daisies import Chain, MissingPathError, on_missing, strict


@pytest.mark.parametrize(
    "navigate, failed, parent",
    [
        (lambda: Chain({"user": None}).user.address, "user.address", "user"),
        (lambda: Chain({"user": None})["user"]["address"], "['user']['address']", "['user']"),
        (lambda: Chain({"users": [None]}).users[0].name, "users[0].name", "users[0]"),
        (lambda: next(iter(Chain({"users": [None]}).users)).name, "users[0].name", "users[0]"),
        (lambda: Chain(None).name, "name", "<root>"),
        (lambda: Chain(None)[0], "[0]", "<root>"),
    ],
)
def test_null_parent_explains_first_failure_and_keeps_observer_contract(navigate, failed, parent):
    seen = []
    with on_missing(seen.append):
        node = navigate()
        child = node.city.country
        assert node.trace() == f"{failed}: missing ({parent} is None)"
        assert child.trace() == f"{failed}.city.country: missing at {failed} ({parent} is None)"
        assert node.value() is None
        assert not node.exists()
        assert node.is_missing()
        assert node.value(default="unknown") == "unknown"
        assert node.fallback("unknown").value() == "unknown"
        with strict(), pytest.raises(MissingPathError) as caught:
            child.value()
        assert str(caught.value) == child.trace()
    assert seen == [failed]


@pytest.mark.parametrize("restore", [copy.copy, copy.deepcopy, lambda node: pickle.loads(pickle.dumps(node))])
def test_null_parent_survives_copy_and_pickle(restore):
    node = restore(Chain({"user": None}, strict=True).user.address.city)
    assert node.trace() == "user.address.city: missing at user.address (user is None)"
    with pytest.raises(MissingPathError) as caught:
        node.value()
    assert str(caught.value) == node.trace()


def test_arithmetic_preserves_null_parent():
    seen = []
    with on_missing(seen.append):
        node = Chain({"user": None}).user.age + 1
        assert node.trace() == "user.age.__add__(): missing at user.age (user is None)"
        with strict(), pytest.raises(MissingPathError) as caught:
            node.value()
        assert str(caught.value) == node.trace()
    assert seen == ["user.age"]


def test_resolved_null_and_absent_parent_remain_distinct():
    seen = []
    with on_missing(seen.append):
        user = Chain({"user": None}, strict=True).user
        assert user.trace() == "user: resolved (None)"
        assert user.exists()
        assert not user.is_missing()
        assert user.value() is None
        assert user.fallback("unknown") is user
        assert user.value(default="unknown") == "unknown"
        assert seen == []
        assert Chain({}).user.address.city.trace() == "user.address.city: missing at user"
    assert seen == ["user"]
