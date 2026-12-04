from types import SimpleNamespace

import pytest

import daisies
from daisies import Chain, MissingPathError

PROBES = (
    "_ipython_canary_method_should_not_exist_",
    "_ipython_display_",
    "_repr_html_",
    "_repr_png_",
    "_repr_mimebundle_",
    "do_not_call_in_templates",
    "alters_data",
)


@pytest.mark.parametrize("name", PROBES)
@pytest.mark.parametrize("wrapped", [{}, SimpleNamespace(), None, 1])
@pytest.mark.parametrize("strict", [False, True])
def test_absent_probes_raise_without_missing_events(name, wrapped, strict):
    data = Chain({"user": wrapped}, strict=strict).user
    seen = []
    with daisies.on_missing(seen.append):
        assert getattr(data, name, "absent") == "absent"
        assert not hasattr(data, name)
        with pytest.raises(AttributeError, match=name):
            getattr(data, name)
    assert seen == []
    assert data.trace() == ("user: resolved (None)" if wrapped is None else "user: resolved")


@pytest.mark.parametrize("name", PROBES)
@pytest.mark.parametrize("value", [None, False, "present"])
@pytest.mark.parametrize("object_fields", [False, True])
def test_real_probe_named_fields_win(name, value, object_fields):
    raw = SimpleNamespace(**{name: value}) if object_fields else {name: value}
    seen = []
    with daisies.on_missing(seen.append):
        field = getattr(Chain(raw, strict=True), name)
        assert field.exists()
        assert field.value() == value
        assert field.trace().startswith(f"{name}: resolved")
    assert seen == []


@pytest.mark.parametrize("name", PROBES)
def test_probe_on_pending_method_does_not_count_as_data_use(name):
    seen = []
    with daisies.on_missing(seen.append):
        pending = Chain({}, strict=True).items
        assert getattr(pending, name, None) is None
        assert pending() == []
        assert seen == []
        with pytest.raises(MissingPathError):
            pending.value()
    assert seen == ["items"]


def test_missing_nodes_and_normal_private_names_keep_their_behavior():
    seen = []
    with daisies.on_missing(seen.append):
        missing = Chain({}, strict=True).user
        for name in PROBES:
            assert not hasattr(missing, name)
        assert missing.trace() == "user: missing"
        with pytest.raises(MissingPathError):
            missing.value()
        assert Chain({"_id": 7})._id.value() == 7
        assert Chain({})._private.value() is None
        assert Chain({}).ordinary.value() is None
    assert seen == ["user", "_private", "ordinary"]


@pytest.mark.parametrize("name", PROBES)
def test_brackets_still_record_explicit_missing_probe_keys(name):
    seen = []
    with daisies.on_missing(seen.append):
        field = Chain({}, strict=True)[name]
        assert field.is_missing()
        assert field.value(default="fallback") == "fallback"
        with pytest.raises(MissingPathError):
            field.value()
    assert seen == [f"[{name!r}]"]


def test_django_style_callable_checks_unwrap_without_probe_events():
    data = Chain({"user": {"name": "Ada"}}, strict=True).user
    seen = []
    with daisies.on_missing(seen.append):
        if callable(data):
            if not getattr(data, "do_not_call_in_templates", False):
                if not getattr(data, "alters_data", False):
                    data = data()
    assert data == {"name": "Ada"}
    assert seen == []


def test_probe_prefixes_do_not_require_a_trailing_underscore():
    seen = []
    with daisies.on_missing(seen.append):
        for name in ("_ipython_future_probe", "_repr_future_probe"):
            assert not hasattr(Chain({}), name)
        for name in ("_ipython", "_repr", "alters_database", "_other"):
            assert getattr(Chain({}), name).is_missing()
    assert seen == ["_ipython", "_repr", "alters_database", "_other"]


def test_probing_a_pending_builtin_method_does_not_report_a_missing_field():
    seen = []
    with daisies.on_missing(seen.append):
        method = Chain("ada", strict=True).title
        for name in PROBES:
            assert not hasattr(method, name)
        assert method() == "Ada"
    assert seen == []


def test_real_probe_properties_are_read_once_and_methods_stay_callable():
    reads = []

    class Display:
        @property
        def alters_data(self):
            reads.append("alters_data")
            return False

        def _repr_html_(self):
            return "<b>Ada</b>"

    seen = []
    with daisies.on_missing(seen.append):
        data = Chain(Display(), strict=True)
        assert data.alters_data.value() is False
        assert data._repr_html_() == "<b>Ada</b>"
    assert reads == ["alters_data"]
    assert seen == []
