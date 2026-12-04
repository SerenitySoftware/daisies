import keyword
import rlcompleter
from collections import UserDict
from types import SimpleNamespace

import pytest

import daisies
from daisies import Chain, MissingPathError


@pytest.mark.parametrize("name", keyword.kwlist)
@pytest.mark.parametrize("mapping", [dict, UserDict])
def test_hard_keyword_aliases_resolve_with_real_key_paths(name, mapping):
    seen = []
    with daisies.on_missing(seen.append):
        field = getattr(Chain({"row": mapping({name: {"id": 7}})}, strict=True).row, name + "_").id
        assert field.value() == 7
        assert field.trace() == f"row[{name!r}].id: resolved"
    assert seen == []


@pytest.mark.parametrize("value", [None, False, 0, "", {}, "literal"])
def test_literal_suffixed_key_wins_even_when_null(value):
    field = Chain({"from": "alias", "from_": value}, strict=True).from_
    assert field.exists()
    assert field.value() == value
    assert field.trace() == ("from_: resolved (None)" if value is None else "from_: resolved")


def test_missing_alias_reports_real_key_to_observer_and_strict_mode():
    seen = []
    with daisies.on_missing(seen.append):
        field = Chain({"row": {}}, strict=True).row.from_.id
        assert field.is_missing()
        assert field.trace() == "row['from'].id: missing at row['from']"
        assert field.value(default="guest") == "guest"
        with pytest.raises(MissingPathError, match=r"row\['from'\]"):
            field.value()
    assert seen == ["row['from']"]


def test_resolved_alias_keeps_null_and_later_missing_hops():
    data = Chain({"from": None, "with": {}})
    assert data.from_.exists()
    assert data.from_.trace() == "['from']: resolved (None)"
    assert data.with_.id.trace() == "['with'].id: missing"


@pytest.mark.parametrize("name", ["id", "type", "match", "case", "from_", ""])
def test_nonkeywords_do_not_gain_aliases(name):
    data = Chain({name: 7})
    assert data[name].value() == 7
    assert getattr(data, name + "_").is_missing()


def test_plain_objects_keep_exact_attribute_names():
    data = Chain(SimpleNamespace(**{"from": 7, "class_": 8}))
    assert data.from_.is_missing()
    assert data.class_.value() == 8
    assert data["from"].value() == 7
    assert data["from_"].is_missing()


@pytest.mark.parametrize("name", keyword.kwlist)
def test_dir_offers_aliases_without_navigating_and_repl_completes(name):
    data = Chain({name: 7})
    seen = []
    with daisies.on_missing(seen.append):
        names = dir(data)
        assert name not in names
        assert name + "_" in names
    assert seen == []
    # Older rlcompleter versions inspect callable fields via inspect.signature,
    # which can itself probe data attributes; dir() above must stay read-only.
    matches = rlcompleter.Completer({"data": data}).attr_matches("data." + name + "_")
    assert "data." + name + "_" in {match.rstrip("(") for match in matches}


def test_documented_keyword_example():
    data = Chain({"from": {"id": 7}, "if": True, "with": {"node-version": 20}})
    assert data.from_.id.value() == 7
    assert data.if_.value() is True
    assert data.with_["node-version"].value() == 20
    assert data.from_.id.trace() == "['from'].id: resolved"
    assert data["from_"].is_missing()


def test_soft_keywords_work_bare_without_aliases():
    data = Chain({"match": 7, "case": 8, "type": 9})
    assert data.match.value() == 7
    assert data.case.value() == 8
    assert data.type.value() == 9
    assert {"match", "case", "type"} <= set(dir(data))
