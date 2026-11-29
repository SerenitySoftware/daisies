from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from daisies import Chain


@dataclass
class Address:
    city: str = "Austin"


@dataclass
class User:
    name: str
    address: Address
    tags: list


def test_object_fields_match_navigation_and_keep_nested_values():
    user = User("Ada", Address(), ["admin"])
    data = Chain({"user": user}, strict=True).user
    assert data.address.city.value() == "Austin"
    assert data.dict() == {"name": "Ada", "address": user.address, "tags": user.tags}
    assert data.dict()["address"] is user.address
    assert data.pluck("name", "absent").dict() == {"name": "Ada"}
    assert data.keys() == ["name", "address", "tags"]
    assert data.values() == ["Ada", user.address, user.tags]
    assert data.items() == list(data.dict().items())
    assert data.tree() == (
        "User\n├─ name: str = 'Ada'\n├─ address: Address\n"
        "│  └─ city: str = 'Austin'\n└─ tags: list[1] of str (e.g. 'admin')"
    )
    assert Chain([user]).tree().startswith("list[1]\n└─ [0]: User\n")
    assert data.tree(max_depth=0) == "User {…} (3 fields)"
    assert data.tree(max_items=1) == "User\n├─ name: str = 'Ada'\n└─ … (+2 more)"
    assert data.json().startswith('"User(')


def test_slots_include_inherited_fields_and_skip_private_and_unset():
    class Base:
        __slots__ = "name"

    class Slotted(Base):
        __slots__ = ("city", "unset", "_secret", "__dict__")

    obj = Slotted()
    obj.name = "Ada"
    obj.city = "Austin"
    obj._secret = "hidden"
    obj.extra = None
    assert Chain(obj).dict() == {"extra": None, "city": "Austin", "name": "Ada"}


def test_plain_fields_are_shallow_copies_without_properties_or_methods():
    class Plain:
        @property
        def dangerous(self):
            raise AssertionError("must not evaluate arbitrary properties")

    obj = Plain()
    obj.name = "Ada"
    obj._secret = "hidden"
    obj.callback = lambda: None
    result = Chain(obj).dict()
    assert result == {"name": "Ada"}
    result["name"] = "Bob"
    assert obj.name == "Ada"
    assert Chain(SimpleNamespace(name="Ada")).keys() == ["name"]
    with pytest.raises(AssertionError, match="arbitrary properties"):
        obj.dangerous


def test_iterable_model_fields_take_priority_over_tuple_iteration():
    class Model:
        model_fields = {"name": None, "address": None}

        def __init__(self):
            self.name = "Ada"
            self.address = Address()
            self._private = "hidden"

        def __iter__(self):
            return iter(self.__dict__.items())

        def model_dump(self):
            raise AssertionError("keep the same values navigation reads")

    model = Model()
    assert Chain(model).dict() == {"name": "Ada", "address": model.address}
    assert Chain(model).tree().startswith("Model\n├─ name: str = 'Ada'\n")
    assert Chain([model]).tree().startswith("list[1]\n└─ [0]: Model\n")
    assert Chain(model).list() == list(model.__dict__.items())
    with pytest.raises(AssertionError, match="same values"):
        model.model_dump()


@pytest.mark.parametrize("error", [AttributeError, RuntimeError])
def test_unreadable_fields_do_not_break_inspection(error):
    class Broken:
        __slots__ = ("name", "bad")

        def __getattribute__(self, name):
            if name == "bad":
                raise error("unavailable")
            return object.__getattribute__(self, name)

    obj = Broken()
    obj.name = "Ada"
    assert Chain(obj).dict() == {"name": "Ada"}


def test_cycles_obey_tree_depth_limit():
    obj = SimpleNamespace()
    obj.child = obj
    assert Chain(obj).tree(max_depth=1) == "SimpleNamespace\n└─ child: SimpleNamespace {…} (1 fields)"


def test_class_objects_are_leaves_and_broken_metadata_keeps_stored_data():
    assert Chain(User).dict() == {}

    class Meta(type):
        @property
        def model_fields(cls):
            raise RuntimeError("unavailable")

    class Object(metaclass=Meta):
        pass

    obj = Object()
    obj.name = "Ada"
    assert Chain(obj).dict() == {"name": "Ada"}


def test_slots_dataclass_and_field_views_match_navigation():
    @dataclass(slots=True)
    class Record:
        name: str = "Ada"
        nickname: str | None = None

    data = Chain(Record())
    assert data.dict() == {"name": "Ada", "nickname": None}
    assert data.nickname.exists()
    assert data.keys() == ["name", "nickname"]
    assert data.values() == ["Ada", None]
