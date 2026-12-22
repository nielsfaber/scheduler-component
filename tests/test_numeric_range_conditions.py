"""Tests for numeric-range conditions (between / not_between).

The configured bounds are user-chosen per condition, never fixed: the
tests below use several different ranges. The value is a "min..max"
string (like the "MM-DD..MM-DD" date-range value), reusing the
existing value schema/storage. Both bounds are inclusive for
"between"; "not_between" is its complement. An inverted range
(min > max) is rejected by the schema instead of being swapped, and
anything unreadable (non-numeric/unavailable/missing entity or
attribute, invalid stored value) fails closed for both match types.

The condition "attribute" field was previously stored but ignored by
validate_condition (the card writes attribute "state"); it is now
honoured: absent/None/"state" reads the entity state, any other name
reads that attribute, for between/not_between and for the existing
is/not/below/above match types alike.
"""

import math

import pytest
import voluptuous as vol

from custom_components.scheduler import const
from custom_components.scheduler.actions import (
    ActionHandler,
    condition_actual_value,
    validate_condition,
)

ENTITY = "sensor.temperature"


def range_condition(value="18..22", match_type=const.MATCH_TYPE_BETWEEN, **extra):
    return {"entity_id": ENTITY, "value": value, "match_type": match_type, **extra}


def set_state(hass, state, attributes=None, entity_id=ENTITY):
    hass.states.async_set(entity_id, state, attributes or {})


def passes(hass, state, value="18..22", match_type=const.MATCH_TYPE_BETWEEN, **extra):
    set_state(hass, state)
    return validate_condition(hass, range_condition(value, match_type, **extra))


def test_between_bounds_are_inclusive(hass):
    assert passes(hass, "17.999") is False
    assert passes(hass, "18") is True  # min, inclusive
    assert passes(hass, "20") is True
    assert passes(hass, "22") is True  # max, inclusive
    assert passes(hass, "22.001") is False


def test_not_between_is_the_complement(hass):
    not_between = const.MATCH_TYPE_NOT_BETWEEN
    assert passes(hass, "17.999", match_type=not_between) is True
    assert passes(hass, "18", match_type=not_between) is False  # min included
    assert passes(hass, "20", match_type=not_between) is False
    assert passes(hass, "22", match_type=not_between) is False  # max included
    assert passes(hass, "22.001", match_type=not_between) is True
    # exactly one of the two passes for any readable value
    for state in ["-10", "18", "20.5", "22", "100"]:
        assert passes(hass, state) is not passes(hass, state, match_type=not_between)


def test_equal_bounds_match_exactly_that_value(hass):
    assert passes(hass, "20", value="20..20") is True
    assert passes(hass, "20.0", value="20..20") is True
    assert passes(hass, "19.999", value="20..20") is False
    assert passes(hass, "20.001", value="20..20") is False
    assert (
        passes(hass, "20", value="20..20", match_type=const.MATCH_TYPE_NOT_BETWEEN)
        is False
    )


def test_negative_and_decimal_bounds(hass):
    value = "-5.5..2.5"
    assert passes(hass, "-5.6", value=value) is False
    assert passes(hass, "-5.5", value=value) is True
    assert passes(hass, "-1.25", value=value) is True
    assert passes(hass, "0", value=value) is True
    assert passes(hass, "2.5", value=value) is True
    assert passes(hass, "2.6", value=value) is False
    # fully negative range
    assert passes(hass, "-10", value="-20..-5") is True
    assert passes(hass, "-4", value="-20..-5") is False
    assert passes(hass, "-21", value="-20..-5") is False


def test_bounds_are_configurable_not_fixed(hass):
    # same actual value, different user-chosen ranges, different result
    assert passes(hass, "50", value="0..100") is True
    assert passes(hass, "50", value="60..90") is False
    assert passes(hass, "50", value="50..50") is True
    assert passes(hass, "0.5", value=".25..0.75") is True
    assert passes(hass, "1500", value="1e3..2e3") is True


@pytest.mark.parametrize(
    "state", ["unavailable", "unknown", "on", "banana", "", "nan", "inf", "-inf"]
)
def test_unreadable_state_fails_closed_for_both(hass, state):
    assert passes(hass, state) is False
    assert passes(hass, state, match_type=const.MATCH_TYPE_NOT_BETWEEN) is False


def test_missing_entity_fails_closed(hass):
    condition = range_condition(entity_id="sensor.does_not_exist")
    assert validate_condition(hass, condition) is False
    condition["match_type"] = const.MATCH_TYPE_NOT_BETWEEN
    assert validate_condition(hass, condition) is False
    # a stored condition without entity_id must not crash either
    assert validate_condition(hass, {"value": "18..22", "match_type": "between"}) is False


@pytest.mark.parametrize(
    "value",
    ["banana", "18", "18..", "..22", "22..18", "18...22", "18..22..30", 1822, 18.5, ""],
)
def test_invalid_stored_value_fails_closed(hass, value):
    # stored values bypass the schema (hand-edited storage), so
    # evaluation itself must fail closed, inverted range included
    assert passes(hass, "20", value=value) is False
    assert passes(hass, "20", value=value, match_type=const.MATCH_TYPE_NOT_BETWEEN) is False


def test_parse_numeric_range_value():
    assert const.parse_numeric_range_value("18..22") == (18.0, 22.0)
    assert const.parse_numeric_range_value("-5.5..2.5") == (-5.5, 2.5)
    assert const.parse_numeric_range_value("20..20") == (20.0, 20.0)
    assert const.parse_numeric_range_value(" 18 .. 22 ") == (18.0, 22.0)
    assert const.parse_numeric_range_value("+18..+22") == (18.0, 22.0)
    assert const.parse_numeric_range_value(".5..1") == (0.5, 1.0)
    assert const.parse_numeric_range_value("1e3..2E3") == (1000.0, 2000.0)
    assert const.parse_numeric_range_value("-0..0") == (0.0, 0.0)
    # inverted: invalid, never swapped
    assert const.parse_numeric_range_value("22..18") is None
    assert const.parse_numeric_range_value("0..-1") is None
    # malformed / non-finite / wrong type
    for value in [
        "18",
        "18..",
        "..22",
        "18...22",
        "18..22..30",
        "18,5..22",
        "nan..22",
        "18..inf",
        "1e999..2e999",
        "",
        1822,
        18.5,
        None,
        True,
    ]:
        assert const.parse_numeric_range_value(value) is None, value


def test_format_numeric_range_value_normalizes():
    fmt = lambda v: const.format_numeric_range_value(const.parse_numeric_range_value(v))
    assert fmt("18..22") == "18..22"
    assert fmt("18.0..22.50") == "18..22.5"
    assert fmt(" 18 .. 22 ") == "18..22"
    assert fmt("+18..+22") == "18..22"
    assert fmt("-0..0") == "0..0"
    assert fmt("-5.50..2.500") == "-5.5..2.5"
    assert fmt(".5..1.0") == "0.5..1"
    # normalized values always parse back to the same bounds
    for value in ["0.00001..0.00002", "1e20..2e20", "-1e-5..1e-5"]:
        assert const.parse_numeric_range_value(fmt(value)) == (
            const.parse_numeric_range_value(value)
        )


def test_condition_schema_accepts_and_normalizes_range():
    condition = const.CONDITION_SCHEMA(range_condition("18.0 .. 22.50"))
    assert condition == {
        "entity_id": ENTITY,
        "value": "18..22.5",
        "match_type": const.MATCH_TYPE_BETWEEN,
    }
    condition = const.CONDITION_SCHEMA(
        range_condition("-5.5..2.5", const.MATCH_TYPE_NOT_BETWEEN)
    )
    assert condition["value"] == "-5.5..2.5"


def test_condition_schema_rejects_inverted_range():
    with pytest.raises(vol.Invalid, match="min not greater than max"):
        const.CONDITION_SCHEMA(range_condition("22..18"))


@pytest.mark.parametrize("value", ["banana", "18", "18...", 1822, ""])
def test_condition_schema_rejects_invalid_range(value):
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(range_condition(value))


def test_condition_schema_requires_entity_for_range():
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA({"value": "18..22", "match_type": "between"})


def test_condition_schema_keeps_attribute_and_strips_none():
    condition = const.CONDITION_SCHEMA(
        range_condition(attribute="current_temperature")
    )
    assert condition["attribute"] == "current_temperature"
    # stored conditions come back from the card with attribute "state"
    # or None; both keep meaning "the entity state"
    condition = const.CONDITION_SCHEMA(range_condition(attribute="state"))
    assert condition["attribute"] == "state"
    condition = const.CONDITION_SCHEMA(range_condition(attribute=None))
    assert "attribute" not in condition


# --- attribute handling -------------------------------------------------


def test_between_reads_attribute_when_configured(hass):
    # state is outside the range, the attribute is inside: the
    # attribute decides (it used to be silently ignored)
    set_state(
        hass, "heat", {"current_temperature": 20.5}, entity_id="climate.living_room"
    )
    condition = {
        "entity_id": "climate.living_room",
        "attribute": "current_temperature",
        "value": "18..22",
        "match_type": const.MATCH_TYPE_BETWEEN,
    }
    assert validate_condition(hass, condition) is True
    set_state(
        hass, "heat", {"current_temperature": 25}, entity_id="climate.living_room"
    )
    assert validate_condition(hass, condition) is False
    condition["match_type"] = const.MATCH_TYPE_NOT_BETWEEN
    assert validate_condition(hass, condition) is True


def test_attribute_absent_state_and_none_read_the_state(hass):
    set_state(hass, "20", {"current_temperature": 99})
    for extra in [{}, {"attribute": None}, {"attribute": "state"}]:
        assert validate_condition(hass, range_condition(**extra)) is True, extra


def test_missing_or_non_numeric_attribute_fails_closed(hass):
    for attributes in [{}, {"current_temperature": None}, {"current_temperature": "warm"},
                       {"current_temperature": True}, {"current_temperature": [20]},
                       {"current_temperature": math.nan}]:
        set_state(hass, "20", attributes)
        condition = range_condition(attribute="current_temperature")
        assert validate_condition(hass, condition) is False, attributes
        condition["match_type"] = const.MATCH_TYPE_NOT_BETWEEN
        assert validate_condition(hass, condition) is False, attributes


def test_attribute_string_number_is_accepted(hass):
    set_state(hass, "heat", {"current_temperature": "20.5"})
    assert validate_condition(hass, range_condition(attribute="current_temperature"))


def test_existing_match_types_honour_attribute(hass):
    # is/not/below/above with an attribute: previously the attribute
    # was ignored and the (non-numeric) state was compared instead
    set_state(hass, "heat", {"current_temperature": 20.5, "preset_mode": "eco"},
              entity_id="climate.living_room")
    base = {"entity_id": "climate.living_room", "attribute": "current_temperature"}
    # float values: an int value keeps the existing int truncation of
    # the actual value for below/above (20.5 counts as 20)
    assert validate_condition(hass, {**base, "value": 21.0, "match_type": "below"})
    assert validate_condition(hass, {**base, "value": 20.0, "match_type": "above"})
    assert not validate_condition(hass, {**base, "value": 20.0, "match_type": "below"})
    base = {"entity_id": "climate.living_room", "attribute": "preset_mode"}
    assert validate_condition(hass, {**base, "value": "eco", "match_type": "is"})
    assert validate_condition(hass, {**base, "value": "boost", "match_type": "not"})


def test_existing_match_types_without_attribute_unchanged(hass):
    set_state(hass, "20")
    assert validate_condition(
        hass, {"entity_id": ENTITY, "value": 21, "match_type": "below"}
    )
    assert validate_condition(
        hass, {"entity_id": ENTITY, "value": "20", "match_type": "is",
               "attribute": "state"}
    )
    # below/above with a non-numeric stored value fail closed
    # instead of raising
    assert not validate_condition(
        hass, {"entity_id": ENTITY, "value": "banana", "match_type": "below"}
    )
    # missing attribute with "is" must not compare against "none"
    assert not validate_condition(
        hass, {"entity_id": ENTITY, "value": "none", "match_type": "is",
               "attribute": "does_not_exist"}
    )


def test_condition_actual_value(hass):
    set_state(hass, "20", {"current_temperature": 21})
    state = hass.states.get(ENTITY)
    assert condition_actual_value(state, {}) == "20"
    assert condition_actual_value(state, {"attribute": "state"}) == "20"
    assert condition_actual_value(state, {"attribute": None}) == "20"
    assert condition_actual_value(state, {"attribute": "current_temperature"}) == 21
    assert condition_actual_value(state, {"attribute": "missing"}) is None
    assert condition_actual_value(None, {"attribute": "current_temperature"}) is None


async def test_track_conditions_attribute_only_change_re_evaluates(hass):
    """With track_conditions, an attribute change alone (state
    unchanged) must re-evaluate a postponed schedule."""
    set_state(hass, "heat", {"current_temperature": 25},
              entity_id="climate.living_room")
    calls = []

    async def record_service(call):
        calls.append(call)

    hass.services.async_register("test", "turn_on", record_service)
    hass.states.async_set("light.test_light", "off")

    handler = ActionHandler(hass, "schedule-id")
    timeslot = {
        const.ATTR_START: "21:00",
        "conditions": [{
            "entity_id": "climate.living_room",
            "attribute": "current_temperature",
            "value": "18..22",
            "match_type": const.MATCH_TYPE_BETWEEN,
        }],
        const.ATTR_CONDITION_TYPE: const.CONDITION_TYPE_AND,
        const.ATTR_TRACK_CONDITIONS: True,
        const.ATTR_ACTIONS: [{
            "action": "test.turn_on",
            "entity_id": "light.test_light",
            "service_data": {},
        }],
    }
    await handler.async_queue_actions(
        timeslot, "Schedule", "switch.schedule_test"
    )
    await hass.async_block_till_done()
    assert calls == []  # 25 is outside 18..22, action postponed

    # attribute-only change into the range, state stays "heat"
    set_state(hass, "heat", {"current_temperature": 21},
              entity_id="climate.living_room")
    await hass.async_block_till_done()
    assert len(calls) == 1
    await handler.async_empty_queue()
