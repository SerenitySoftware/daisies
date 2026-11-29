from unittest.mock import patch

import pytest

from daisies import Chain, MissingPathError, on_missing, strict
from daisies.chain import _MISSING


@pytest.mark.parametrize("brackets", [False, True])
@pytest.mark.parametrize("ambient", [False, True])
def test_typo_hint_preserves_trace_and_first_failed_hop(brackets, ambient):
    parent = {"email": "test@example.com", 7: "ignored"}
    seen = []
    with on_missing(seen.append):
        user = Chain({"user": parent}, strict=None if ambient else True).user
        missing = user["emial"] if brackets else user.emial
        node = missing.domain
    path = "user['emial']" if brackets else "user.emial"
    assert node._missed_parent is parent
    assert node.trace() == f"{path}.domain: missing at {path}"
    assert seen == [path]
    with strict(), pytest.raises(MissingPathError) as caught:
        node.value()
    assert str(caught.value) == f"{node.trace()} (did you mean 'email'?)"
    print(f"trace: {node.trace()}\nMissingPathError: {caught.value}")


@pytest.mark.parametrize(
    "value, suffix",
    [([], "a list"), (None, "a NoneType"), (3, "an int"), ("text", "a str")],
)
def test_wrong_shape_names_original_parent(value, suffix):
    node = Chain({"users": value}, strict=True).users.name.child
    with pytest.raises(MissingPathError) as caught:
        node.value()
    assert str(caught.value) == f"users.name.child: missing at users.name (users is {suffix})"
    print(f"trace: {node.trace()}\nMissingPathError: {caught.value}")


def test_root_shape_and_out_of_range_index():
    for node, message in [
        (Chain(3, strict=True).name, "name: missing (<root> is an int)"),
        (Chain({"tags": ["red"]}, strict=True).tags[7], "tags[7]: missing (tags is a list)"),
    ]:
        with pytest.raises(MissingPathError) as caught:
            node.value()
        assert str(caught.value) == message


@pytest.mark.parametrize("key", ["unrelated", 7, (1, 2), slice(1), [1]])
def test_no_match_and_non_string_brackets_keep_bare_trace(key):
    node = Chain({"email": "test@example.com"}, strict=True)[key]
    with pytest.raises(MissingPathError) as caught:
        node.value()
    assert str(caught.value) == node.trace()


def test_key_inspection_waits_for_strict_unwrap_and_can_fail():
    class Mapping(dict):
        def keys(self):
            raise RuntimeError("cannot inspect keys")

    with patch("daisies.chain.get_close_matches", side_effect=AssertionError("not lazy")):
        node = Chain({"email": 1}).emial
        assert node.value() is None
        assert node.trace() == "emial: missing"
        assert node.value(default="fallback") == "fallback"
        with strict():
            assert node.value(default="fallback") == "fallback"
    node = Chain(Mapping(email=1), strict=True).emial
    with pytest.raises(MissingPathError) as caught:
        node.value()
    assert str(caught.value) == node.trace()


def test_internal_missing_root_has_no_parent_hint():
    node = Chain(_MISSING, strict=True)
    with pytest.raises(MissingPathError) as caught:
        node.value()
    assert str(caught.value) == node.trace()
