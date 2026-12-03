import copy
import pickle
import unittest

import daisies
from daisies import Chain, MissingPathError


class TestMissingPredicates(unittest.TestCase):
    def test_resolved_values_exist_even_when_falsy_or_none(self):
        data = Chain(
            {
                "none": None,
                "zero": 0,
                "false": False,
                "empty_string": "",
                "empty_list": [],
                "empty_dict": {},
            }
        )

        for node in (
            data.none,
            data.zero,
            data.false,
            data.empty_string,
            data.empty_list,
            data.empty_dict,
        ):
            assert node.exists()
            assert not node.is_missing()

        assert Chain(None).exists()
        assert not Chain(None).is_missing()

    def test_failed_navigation_is_missing_and_stays_missing(self):
        data = Chain({"items": [None]})

        for node in (
            data.absent,
            data.absent.deeply.nested,
            data.items[1],
            data.items[0].nested,
            Chain("value").absent,
        ):
            assert not node.exists()
            assert node.is_missing()

    def test_missing_keeps_its_existing_public_none_behavior(self):
        missing = Chain({}).absent

        assert missing() is None
        assert missing.value() is None
        assert missing.value(default="fallback") == "fallback"
        assert missing == None
        assert not missing
        assert repr(missing) == "None"
        assert missing.json() == "null"

    def test_present_none_and_missing_are_distinct_through_item_access(self):
        data = Chain({"present": None})

        assert data["present"].exists()
        assert data["absent"].is_missing()

    def test_missing_state_survives_copy_and_pickle(self):
        missing = Chain({}).absent

        for restored in (
            copy.copy(missing),
            copy.deepcopy(missing),
            pickle.loads(pickle.dumps(missing)),
        ):
            assert restored.is_missing()
            assert restored() is None


class TestFallback(unittest.TestCase):
    def test_resolved_value_wins_and_preserves_the_chain(self):
        data = Chain({"value": "primary", "none": None, "zero": 0})

        for node in (data["value"], data.none, data.zero):
            assert node.fallback("backup") is node

        assert data["value"].fallback("backup") == "primary"
        assert data.none.fallback("backup").value() is None
        assert data.zero.fallback(99) == 0

    def test_missing_node_uses_plain_fallback_and_stays_wrapped(self):
        result = Chain({}).missing.fallback({"profile": {"name": "Ada"}})

        assert isinstance(result, Chain)
        assert result.profile.name == "Ada"

    def test_missing_node_uses_an_existing_fallback_chain(self):
        data = Chain({"contact": {"email": "ada@example.com"}})
        backup = data.contact.email

        assert data.user.email.fallback(backup) is backup
        assert data.user.email.fallback(backup) == "ada@example.com"

    def test_missing_fallback_can_continue_to_another_fallback(self):
        data = Chain({})

        result = data.primary.fallback(data.secondary).fallback("default")

        assert result == "default"
        assert result.exists()

    def test_explicit_none_fallback_becomes_a_resolved_value(self):
        result = Chain({}).missing.fallback(None)

        assert result.exists()
        assert result.value() is None


class TestFallbackOnNone(unittest.TestCase):
    def test_null_subobject_uses_existing_chain(self):
        order = Chain({"shipping": None, "billing": {"address": {"city": "Austin"}}})
        billing = order.billing
        assert order.shipping.fallback(billing, on_none=True) is billing
        assert order.shipping.fallback(billing, on_none=True).address.city.value() == "Austin"
        assert billing.fallback("unused", on_none=True) is billing

    def test_null_and_missing_sources_can_continue_to_literal_default(self):
        for raw in ({}, {"user": {"email": None}}, {"user": {"email": None}, "contact": {"email": None}}):
            data = Chain(raw)
            result = data.user.email.fallback(data.contact.email, on_none=True).fallback("noreply", on_none=True)
            assert result.value() == "noreply"
        assert Chain(None).fallback(None, on_none=True).exists()

    def test_other_falsy_values_keep_their_identity(self):
        for value in (0, False, "", [], {}):
            node = Chain(value)
            assert node.fallback("backup", on_none=True) is node

    def test_default_and_explicit_false_keep_null(self):
        node = Chain(None)
        assert node.fallback("backup") is node
        assert node.fallback("backup", on_none=False) is node
        with self.assertRaises(TypeError):
            node.fallback("backup", True)

    def test_literal_replacement_keeps_pinned_and_ambient_strict_mode(self):
        for mode in (None, True, False):
            result = Chain(None, strict=mode).fallback({"name": "Unassigned"}, on_none=True)
            assert result.name.value() == "Unassigned"
            assert result.trace() == "<root>: resolved"
            with daisies.strict():
                if mode is False:
                    assert result.missing.value() is None
                else:
                    with self.assertRaises(MissingPathError):
                        result.missing.value()

    def test_chain_replacement_keeps_its_own_mode_and_missing_state(self):
        backup = Chain({}, strict=True).missing
        result = Chain(None, strict=False).fallback(backup, on_none=True)
        assert result is backup
        with self.assertRaises(MissingPathError):
            result.value()
        assert result.fallback("handled", on_none=True).value() == "handled"

    def test_null_handling_does_not_change_presence_trace_or_observer(self):
        seen = []
        with daisies.on_missing(seen.append):
            node = Chain({"shipping": None}, strict=True).shipping
            before = node.trace()
            assert node.fallback({"city": "Austin"}, on_none=True).city.value() == "Austin"
            assert node.exists()
            assert not node.is_missing()
            assert node.trace() == before == "shipping: resolved (None)"
        assert seen == []
