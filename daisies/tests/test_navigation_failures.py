import pytest

from daisies import Chain, MissingPathError, on_missing

SHAPE_ERRORS = [
    TypeError,
    ValueError,
    ArithmeticError,
    LookupError,
    AttributeError,
    KeyError,
    IndexError,
    ZeroDivisionError,
]


class Model:
    def __init__(self, error):
        self.error = error

    @property
    def city(self):
        raise self.error

    keys = values = items = city


class MappingWithFailedLookup(dict):
    def __init__(self, error):
        self.error = error

    def __getitem__(self, key):
        raise self.error


def failed_node(error, access, strict):
    if access == "attribute":
        return Chain({"user": Model(error)}, strict=strict).user.city
    return Chain({"user": MappingWithFailedLookup(error)}, strict=strict).user["city"]


@pytest.mark.parametrize("error_type", SHAPE_ERRORS)
@pytest.mark.parametrize("access,path", [("attribute", "user.city"), ("bracket", "user['city']")])
@pytest.mark.parametrize("strict", [False, True])
def test_shape_errors_become_missing_paths(error_type, access, path, strict):
    seen = []
    with on_missing(seen.append):
        node = failed_node(error_type("bad data"), access, strict)
        assert node.is_missing()
        assert not node.exists()
        assert node.trace() == f"{path}: missing"
        assert node.country.trace() == f"{path}.country: missing at {path}"
        assert node.value(default="unknown") == "unknown"
        assert node.fallback("unknown").value() == "unknown"
        if strict:
            with pytest.raises(MissingPathError, match="missing"):
                node.value()
        else:
            assert node.value() is None
            assert node.country() is None
    assert seen == [path]


@pytest.mark.parametrize("name", ["keys", "values", "items"])
def test_failed_view_name_property_is_missing_data(name):
    seen = []
    with on_missing(seen.append):
        node = getattr(Chain(Model(KeyError("bad data"))), name)
        assert node.is_missing()
        assert node() is None
        assert node.trace() == f"{name}: missing"
    assert seen == [name]


@pytest.mark.parametrize("error_type", [RuntimeError, NameError, RecursionError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("access", ["attribute", "bracket"])
def test_other_errors_still_raise(error_type, access):
    error = error_type("code failed")
    seen = []
    with on_missing(seen.append), pytest.raises(error_type) as raised:
        failed_node(error, access, False)
    assert raised.value is error
    assert seen == []


def test_calling_a_resolved_method_still_raises():
    class Service:
        def lookup(self):
            raise KeyError("method failed")

    with pytest.raises(KeyError, match="method failed"):
        Chain(Service()).lookup()
