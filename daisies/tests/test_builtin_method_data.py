import copy
import pickle

import pytest

from daisies import Chain, MissingPathError, on_missing


@pytest.mark.parametrize(
    "raw,name,args,result",
    [
        ({"a": 1}, "items", (), [("a", 1)]),
        ({"a": 1}, "keys", (), ["a"]),
        ([1, 2, 1], "count", (1,), 2),
        ("widget", "title", (), "Widget"),
        ("widget", "maketrans", ("a", "b"), {97: 98}),
        (b"widget", "upper", (), b"WIDGET"),
    ],
)
@pytest.mark.parametrize("strict", [False, True])
def test_builtin_method_is_missing_data_but_still_callable(raw, name, args, result, strict):
    data = Chain({"payload": raw}, strict=strict).payload
    seen = []
    with on_missing(seen.append):
        method = getattr(data, name)
        assert seen == []
        assert method(*args) == result
        assert seen == []
        assert not method.exists()
        assert method.is_missing()
        assert method.trace() == f"payload.{name}: missing"
        assert method.value(default="absent") == "absent"
        assert method.fallback("absent").value() == "absent"
        assert seen == [f"payload.{name}"]
        bracket = data[name]
        assert bracket.exists() == method.exists()
        assert bracket.value(default="absent") == method.value(default="absent")
        assert bracket.trace() == f"payload['{name}']: missing"
        if strict:
            with pytest.raises(MissingPathError):
                method.value()
            with pytest.raises(MissingPathError):
                bracket.value()
        else:
            assert method.value() is None
            assert bracket.value() is None


def test_method_data_reads_keep_missing_path_and_numeric_defaults():
    node = Chain({"stats": [1, 2]}).stats.count
    assert node + 1 == 1
    assert int(node) == 0
    assert node.child.trace() == "stats.count.child: missing at stats.count"
    assert f"{node}" == ""
    assert node.json() == "null"


def test_real_keys_attributes_and_custom_methods_still_win():
    assert Chain({"title": "real"}).title.value() == "real"

    class Text(str):
        def title(self):
            return "custom"

    text = Text("widget")
    assert Chain(text).title.exists()
    assert Chain(text).title() == "custom"
    text.title = "stored"
    assert Chain(text).title.value() == "stored"
    text.title = "x".upper
    assert Chain(text).title.value() == text.title
    assert Chain(Text("widget")).upper.is_missing()


def test_builtin_method_call_errors_still_raise():
    with pytest.raises(TypeError):
        Chain([1]).count()


@pytest.mark.parametrize("clone", [copy.copy, copy.deepcopy, lambda node: pickle.loads(pickle.dumps(node))])
def test_copy_keeps_callable_method_and_missing_data(clone):
    node = clone(Chain({"name": "widget"}, strict=True).name.title)
    assert node() == "Widget"
    assert node.is_missing()
    assert node.trace() == "name.title: missing"
    with pytest.raises(MissingPathError):
        node.value()
