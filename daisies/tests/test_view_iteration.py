import copy
import pickle
from collections import UserDict
from types import MappingProxyType, SimpleNamespace

import pytest

from daisies import Chain, MissingPathError, on_missing, strict
from daisies.tests.test_mapping_protocol import Duck


@pytest.mark.parametrize("factory", [dict, UserDict, MappingProxyType, Duck])
@pytest.mark.parametrize("view", ["values", "items"])
def test_mapping_views_keep_navigation_and_key_paths(factory, view):
    raw = {"u1": {"address": {"city": "Austin"}}, 7: {}, ("u", 3): None}
    users = Chain({"users": factory(raw)}).users
    seen = []
    with on_missing(seen.append):
        entries = getattr(users, view)()
        assert type(entries) is list
        if view == "items":
            assert [key for key, _ in entries] == list(raw)
            assert all(not isinstance(key, Chain) for key, _ in entries)
            entries = [value for _, value in entries]
        assert all(isinstance(user, Chain) for user in entries)
        assert [user.value() for user in entries] == list(raw.values())
        assert [user.trace() for user in entries] == [
            "users['u1']: resolved",
            "users[7]: resolved",
            "users[('u', 3)]: resolved (None)",
        ]
        assert seen == []
        assert [user.address.city.value() for user in entries] == ["Austin", None, None]
    assert seen == ["users[7].address", "users[('u', 3)].address"]


@pytest.mark.parametrize("view", ["values", "items"])
@pytest.mark.parametrize("mode", [True, False, None])
def test_view_values_keep_pinned_and_ambient_strict_mode(view, mode):
    node = getattr(Chain({"users": {"u1": {}}}, strict=mode).users, view)()[0]
    user = node[1] if view == "items" else node
    with strict():
        if mode is False:
            assert user.address.city.value() is None
        else:
            with pytest.raises(MissingPathError, match=r"users\['u1'\].address.city: missing at users\['u1'\].address"):
                user.address.city.value()


@pytest.mark.parametrize("factory", [dict, UserDict, MappingProxyType, Duck])
def test_direct_mapping_iteration_labels_keys(factory):
    raw = {"u1": {}, 7: {}, ("u", 3): {}}
    users = Chain({"users": factory(raw)}).users
    keys = list(users)
    assert [key.value() for key in keys] == list(raw)
    assert [key.trace() for key in keys] == ["users['u1']: resolved", "users[7]: resolved", "users[('u', 3)]: resolved"]


@pytest.mark.parametrize("clone", [copy.copy, copy.deepcopy, lambda n: pickle.loads(pickle.dumps(n))])
def test_copied_view_keeps_parent_metadata(clone):
    node = clone(Chain({"users": {"u1": {}}}, strict=True).users.items)
    key, user = node()[0]
    assert key == "u1"
    assert user.trace() == "users['u1']: resolved"
    with pytest.raises(MissingPathError):
        user.absent.value()


@pytest.mark.parametrize("view", ["values", "items"])
def test_object_view_values_use_field_paths(view):
    record = Chain({"record": SimpleNamespace(user={"name": "Ada"})}, strict=True).record
    node = getattr(record, view)()[0]
    user = node[1] if view == "items" else node
    assert isinstance(user, Chain)
    assert user.name.value() == "Ada"
    assert user.trace() == "record.user: resolved"
    with pytest.raises(MissingPathError):
        user.absent.value()
