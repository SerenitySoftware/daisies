import copy
import operator
import pickle
from collections import UserDict
from types import MappingProxyType

import pytest

from daisies import Chain, CoercionError, MissingPathError, on_missing, strict
from daisies.tests.test_mapping_protocol import Duck

NAMES = ["keys", "values", "items"]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("strict_mode", [False, True, None])
@pytest.mark.parametrize("has_default", [False, True])
def test_missing_view_conversion_reports_missing_once(name, strict_mode, has_default):
    seen = []
    with strict(), on_missing(seen.append):
        node = getattr(Chain({"user": {"id": 1}}, strict=strict_mode).user, name)
        assert seen == []
        for _ in range(2):
            if has_default:
                assert node.value(int, default=7) == 7
            elif strict_mode is False:
                assert node.value(int) is None
            else:
                with pytest.raises(MissingPathError) as caught:
                    node.value(int)
                assert not isinstance(caught.value, CoercionError)
                assert str(caught.value) == f"user.{name}: missing"
            assert node.trace() == f"user.{name}: missing"
            assert seen == [f"user.{name}"]


@pytest.mark.parametrize("factory", [dict, UserDict, MappingProxyType, Duck])
@pytest.mark.parametrize("name, expected", [("keys", ["id"]), ("values", [1]), ("items", [("id", 1)])])
@pytest.mark.parametrize("strict_mode", [False, True, None])
def test_view_calls_stay_silent_and_keep_working_after_data_use(factory, name, expected, strict_mode):
    seen = []
    with strict(), on_missing(seen.append):
        node = getattr(Chain(factory({"id": 1}), strict=strict_mode), name)
        assert node() == expected
        assert node.trace() == f"{name}: missing"
        assert repr(node) == str(node) == "None"
        assert "value" in dir(node)
        assert seen == []
        with pytest.raises(TypeError):
            node("unexpected")
        with pytest.raises(TypeError):
            node(unexpected=True)
        assert seen == []
        assert not node.exists()
        assert node.is_missing()
        assert node() == expected
        assert node.value(default=[]) == []
        assert seen == [name]


DATA_USES = [
    lambda n: n.value(),
    lambda n: n.value(default=[]),
    lambda n: n.json(),
    lambda n: n.dict(),
    lambda n: n.list(),
    lambda n: n.fallback([]),
    lambda n: n.pluck("id"),
    lambda n: n.exists(),
    lambda n: n.is_missing(),
    lambda n: n.child,
    lambda n: n[0],
    iter,
    len,
    bool,
    hash,
    lambda n: 1 in n,
    lambda n: n == None,
    lambda n: n != None,
    lambda n: Chain(None) == n,
    lambda n: Chain(None) != n,
    lambda n: n + 1,
    lambda n: n > 1,
    int,
    float,
    operator.index,
    format,
    lambda n: n.tree(),
]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("use", DATA_USES)
def test_first_data_use_reports_once_per_node(name, use):
    seen = []
    with on_missing(seen.append):
        node = getattr(Chain({"user": {"id": 1}}).user, name)
        assert seen == []
        use(node)
        node.value()
        node.child.more.value()
        assert seen == [f"user.{name}"]


@pytest.mark.parametrize("name", NAMES)
def test_missing_data_has_normal_defaults_and_strict_errors(name):
    node = getattr(Chain({"id": 1}), name)
    assert not node.exists()
    assert not node
    assert node == None
    assert node.value() is None
    assert node.json() == "null"
    assert node.fallback([1]).value() == [1]
    assert list(node) == []
    assert node[0].sku.trace() == f"{name}[0].sku: missing at {name}"
    for use in [lambda n: n.value(), lambda n: n.json(), iter, len, int, format, lambda n: n + 1]:
        seen = []
        with on_missing(seen.append):
            with pytest.raises(MissingPathError, match=f"{name}: missing"):
                use(getattr(Chain({"id": 1}, strict=True), name))
        assert seen == [name]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("raw", [None, 42, [], "hello"])
def test_non_dict_and_missing_parent_calls_keep_strict_behavior(name, raw):
    seen = []
    with on_missing(seen.append):
        assert getattr(Chain(raw, strict=True), name)() == []
        assert seen == []
        assert getattr(Chain({}, strict=True).absent, name)() == []
        assert seen == ["absent"]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("value", [None, False, [], {"sku": "A1"}])
def test_real_keys_and_attributes_win(name, value):
    class Record:
        pass

    record = Record()
    setattr(record, name, value)
    seen = []
    with on_missing(seen.append):
        for raw in [{name: value}, record]:
            node = getattr(Chain(raw, strict=True), name)
            assert node.exists()
            assert node.value() == value
            assert node() == value
    assert seen == []


@pytest.mark.parametrize("clone", [copy.copy, copy.deepcopy, lambda n: pickle.loads(pickle.dumps(n))])
def test_copy_and_pickle_preserve_pending_view_and_missing_path(clone):
    seen = []
    with on_missing(seen.append):
        node = clone(Chain({"user": {"id": 1}}, strict=True).user.items)
        assert node() == [("id", 1)]
        assert node.trace() == "user.items: missing"
        assert seen == []
        with pytest.raises(MissingPathError, match="user.items: missing"):
            node.value()
        assert seen == ["user.items"]


def test_observer_reentry_cannot_report_the_same_pending_node_twice():
    node = Chain({}).items
    seen = []

    def observe(path):
        seen.append(path)
        assert node.value() is None

    with on_missing(observe):
        assert node.value() is None
    assert seen == ["items"]
