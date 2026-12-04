import pytest

from daisies import Chain, MissingPathError, on_missing, strict


@pytest.mark.parametrize("mode", [None, False, True])
@pytest.mark.parametrize("ambient", [False, True])
def test_missing_nodes_raise_the_trace_in_every_mode(mode, ambient):
    data = Chain({"user": {}, "rows": []}, strict=mode)
    nodes = [data.user.email, data.user.address.city, data.rows[2].id, data["absent"]]
    for node in nodes:
        if ambient:
            with strict(), pytest.raises(MissingPathError) as caught:
                node.require()
        else:
            with pytest.raises(MissingPathError) as caught:
                node.require()
        msg = str(caught.value)
        trace = node.trace()
        assert msg == trace or msg.startswith(trace + " ")


@pytest.mark.parametrize("raw", [None, False, 0, "", [], {}, "checkout.session.completed"])
@pytest.mark.parametrize("mode", [None, False, True])
def test_resolved_nodes_return_the_same_chain_including_null_and_falsy_values(raw, mode):
    root = Chain(raw, strict=mode)
    field = Chain({"field": raw}, strict=mode).field
    with strict():
        assert root.require() is root
        assert field.require() is field
    assert field.exists()
    assert field.value() == raw


def test_required_subobjects_compose_with_navigation_projection_and_json():
    event = Chain({"data": {"object": {"id": "cs_test", "amount_total": 2000}}})
    session = event.data.object
    assert session.require().id.value() == "cs_test"
    assert session.require().pluck("id", "amount_total").json() == '{"id": "cs_test", "amount_total": 2000}'
    assert session.require().optional.value() is None
    assert event.optional.value(default="expected") == "expected"


def test_require_preserves_pinned_and_ambient_strictness():
    for mode in (None, False, True):
        node = Chain({"user": {}}, strict=mode).user.require().missing
        with strict():
            if mode is False:
                assert node.value() is None
            else:
                with pytest.raises(MissingPathError):
                    node.value()
        if mode is True:
            with pytest.raises(MissingPathError):
                node.value()
        else:
            assert node.value() is None


def test_require_does_not_repeat_missing_notifications_or_change_trace():
    seen = []
    with on_missing(seen.append):
        node = Chain({"user": {}}).user.address.city
        before = node.trace()
        for _ in range(2):
            with pytest.raises(MissingPathError):
                node.require()
        assert node.trace() == before
        assert Chain(None).require().value(default="null") == "null"
    assert seen == ["user.address"]


@pytest.mark.parametrize("name", ["items", "title"])
def test_require_treats_deferred_methods_as_data_once(name):
    seen = []
    with on_missing(seen.append):
        source = Chain({"id": 1} if name == "items" else "ada")
        node = getattr(source, name)
        assert seen == []
        for _ in range(2):
            with pytest.raises(MissingPathError) as caught:
                node.require()
            msg = str(caught.value)
            trace = node.trace()
            assert msg == trace or msg.startswith(trace + " ")
        if name == "items":
            assert node()[0][0] == "id"
            assert node()[0][1].value() == 1
        else:
            assert node() == "Ada"
    assert seen == [name]


def test_payload_key_named_require_stays_accessible_with_brackets():
    data = Chain({"require": {"id": 7}})
    assert data["require"].require().id.value() == 7


def test_require_checks_presence_even_after_a_failed_conversion():
    age = Chain({"age": "old"}).age
    assert age.value(int) is None
    assert age.require() is age
    assert age.value() == "old"


def test_require_includes_typo_hint():
    data = Chain({"user": {"email": "a@b.c"}})
    with pytest.raises(MissingPathError) as caught:
        data.user.emial.require()
    msg = str(caught.value)
    assert "user.emial" in msg
    assert "did you mean" in msg
    assert "'email'" in msg


def test_require_includes_parent_type_hint():
    data = Chain({"rows": []})
    with pytest.raises(MissingPathError) as caught:
        data.rows[2].id.require()
    msg = str(caught.value)
    assert "rows[2]" in msg
    assert "a list" in msg

