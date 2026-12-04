from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace

import pytest

from daisies import Chain, MissingPathError, on_missing


@dataclass
class User:
    name: str = "Ada"
    address: object = None


class SDKUser:
    __slots__ = ("name", "address")

    def __init__(self):
        self.name = "Ada"
        self.address = SimpleNamespace(city="Austin")


@pytest.mark.parametrize(
    "user", [User(address=SimpleNamespace(city="Austin")), SimpleNamespace(name="Ada", address=User()), SDKUser()]
)
def test_variable_keys_resolve_object_attributes(user):
    seen = []
    with on_missing(seen.append):
        data = Chain({"user": user}, strict=True).user
        key = "name"
        assert data[key].value() == data.name.value() == "Ada"
        assert data[key].exists()
        assert data[key].trace() == "user['name']: resolved"
        assert data["address"]["name" if isinstance(user.address, User) else "city"].value()
    assert seen == []


def test_null_and_missing_attributes_keep_diagnostics():
    seen = []
    with on_missing(seen.append):
        data = Chain({"user": User()}, strict=True).user
        assert data["address"].exists()
        assert data["address"].value() is None
        assert data["address"].trace() == "user['address']: resolved (None)"
        node = data["absent"]["city"]
        assert node.is_missing()
        assert node.trace() == "user['absent']['city']: missing at user['absent']"
        assert node.value(default="unknown") == "unknown"
        with pytest.raises(MissingPathError, match="missing at user"):
            node.value()
    assert seen == ["user['absent']"]


@pytest.mark.parametrize("key", [0, None, [], slice(None)])
def test_nonstring_keys_do_not_read_attributes(key):
    assert Chain(User())[key].is_missing()


@pytest.mark.parametrize(
    "value,key",
    [
        ({}, "items"),
        ([], "append"),
        ((), "count"),
        (set(), "add"),
        ("hi", "upper"),
        (b"hi", "decode"),
        (bytearray(b"hi"), "decode"),
        (1, "real"),
        (1.5, "real"),
        (1j, "imag"),
        (Decimal("1"), "real"),
        (Fraction(1, 2), "numerator"),
        (True, "real"),
        (None, "real"),
    ],
)
def test_containers_and_scalars_do_not_fall_back_to_attributes(value, key):
    assert Chain(value)[key].is_missing()


@pytest.mark.parametrize("error_type", [TypeError, ValueError, ArithmeticError, LookupError, AttributeError])
def test_property_shape_errors_are_missing(error_type):
    class Model:
        @property
        def name(self):
            raise error_type("bad data")

    seen = []
    with on_missing(seen.append):
        assert Chain(Model())["name"].is_missing()
    assert seen == ["['name']"]


def test_property_code_errors_surface():
    class Model:
        @property
        def name(self):
            raise RuntimeError("code failed")

    with pytest.raises(RuntimeError, match="code failed"):
        Chain(Model())["name"]
