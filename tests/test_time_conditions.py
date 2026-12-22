"""Tests for time-of-day conditions (before_time / after_time).

The configured time is a user-chosen local time per condition, never a
fixed amount: the tests below use several different times. Semantics are
complementary: "after_time" passes at and after the configured time,
"before_time" passes strictly before it, so exactly at the configured
time after_time passes and before_time does not. There is no wrap-around
across midnight.
"""

import datetime
from zoneinfo import ZoneInfo

import pytest
import voluptuous as vol

import homeassistant.util.dt as dt_util

from custom_components.scheduler import const
from custom_components.scheduler.actions import validate_condition

TZ = ZoneInfo("Europe/Rome")


@pytest.fixture(autouse=True)
def local_timezone(hass):
    """Configured times are local (Home Assistant) times."""
    previous = dt_util.DEFAULT_TIME_ZONE
    hass.config.time_zone = "Europe/Rome"
    dt_util.set_default_time_zone(TZ)
    yield
    dt_util.set_default_time_zone(previous)


def time_condition(match_type, value):
    # no entity_id: time conditions do not point at a (fake) entity
    return {"value": value, "match_type": match_type}


def at(hour, minute, second=0, microsecond=0):
    return datetime.datetime(2026, 12, 19, hour, minute, second, microsecond, tzinfo=TZ)


@pytest.mark.parametrize("value", ["00:00", "06:00", "07:30", "22:15", "23:59"])
def test_exactly_at_configured_time(hass, value):
    hour, minute = (int(part) for part in value.split(":"))
    now = at(hour, minute)
    after = time_condition(const.MATCH_TYPE_AFTER_TIME, value)
    before = time_condition(const.MATCH_TYPE_BEFORE_TIME, value)
    assert validate_condition(hass, after, now=now) is True
    assert validate_condition(hass, before, now=now) is False


def test_before_and_after_time(hass):
    before = time_condition(const.MATCH_TYPE_BEFORE_TIME, "07:30")
    after = time_condition(const.MATCH_TYPE_AFTER_TIME, "07:30")
    assert validate_condition(hass, before, now=at(7, 29, 59)) is True
    assert validate_condition(hass, after, now=at(7, 29, 59)) is False
    assert validate_condition(hass, before, now=at(7, 30, 1)) is False
    assert validate_condition(hass, after, now=at(7, 30, 1)) is True
    # far away from the configured time
    assert validate_condition(hass, before, now=at(0, 0)) is True
    assert validate_condition(hass, after, now=at(23, 59)) is True


def test_time_with_seconds(hass):
    after = time_condition(const.MATCH_TYPE_AFTER_TIME, "07:30:15")
    before = time_condition(const.MATCH_TYPE_BEFORE_TIME, "07:30:15")
    assert validate_condition(hass, after, now=at(7, 30, 14)) is False
    assert validate_condition(hass, after, now=at(7, 30, 15)) is True
    assert validate_condition(hass, before, now=at(7, 30, 15)) is False
    # microseconds past the configured second already count as after
    assert validate_condition(hass, before, now=at(7, 30, 15, 1)) is False
    assert validate_condition(hass, after, now=at(7, 30, 15, 1)) is True


def test_midnight_edges(hass):
    # before 00:00 never passes, after 00:00 always passes (no wrap-around)
    before_midnight = time_condition(const.MATCH_TYPE_BEFORE_TIME, "00:00")
    after_midnight = time_condition(const.MATCH_TYPE_AFTER_TIME, "00:00")
    for now in [at(0, 0), at(0, 0, 1), at(12, 0), at(23, 59, 59)]:
        assert validate_condition(hass, before_midnight, now=now) is False
        assert validate_condition(hass, after_midnight, now=now) is True
    # last minute of the day
    before_last = time_condition(const.MATCH_TYPE_BEFORE_TIME, "23:59")
    after_last = time_condition(const.MATCH_TYPE_AFTER_TIME, "23:59")
    assert validate_condition(hass, before_last, now=at(23, 58, 59)) is True
    assert validate_condition(hass, before_last, now=at(23, 59)) is False
    assert validate_condition(hass, after_last, now=at(23, 59)) is True
    assert validate_condition(hass, after_last, now=at(0, 0)) is False


def test_configured_time_is_local_time(hass):
    """07:30 Europe/Rome is 06:30 UTC in December."""
    after = time_condition(const.MATCH_TYPE_AFTER_TIME, "07:30")
    now_utc = datetime.datetime(2026, 12, 19, 6, 30, tzinfo=datetime.timezone.utc)
    assert validate_condition(hass, after, now=now_utc) is True
    before_utc = datetime.datetime(2026, 12, 19, 6, 29, tzinfo=datetime.timezone.utc)
    assert validate_condition(hass, after, now=before_utc) is False


def test_invalid_stored_value_fails_closed(hass):
    condition = time_condition(const.MATCH_TYPE_AFTER_TIME, "banana")
    assert validate_condition(hass, condition, now=at(12, 0)) is False


def test_parse_time_value():
    assert const.parse_time_value("00:00") == datetime.time(0, 0)
    assert const.parse_time_value("07:30") == datetime.time(7, 30)
    assert const.parse_time_value("7:30") == datetime.time(7, 30)
    assert const.parse_time_value("07:30:15") == datetime.time(7, 30, 15)
    assert const.parse_time_value("23:59:59") == datetime.time(23, 59, 59)
    assert const.parse_time_value("24:00") is None
    assert const.parse_time_value("07:60") is None
    assert const.parse_time_value("07:30:60") is None
    assert const.parse_time_value("7:5") is None
    assert const.parse_time_value("07:30:00.5") is None
    assert const.parse_time_value("") is None
    assert const.parse_time_value(730) is None
    assert const.parse_time_value(None) is None


def test_condition_schema_accepts_time_condition_without_entity():
    for match_type in const.TIME_MATCH_TYPES:
        condition = const.CONDITION_SCHEMA(time_condition(match_type, "07:30"))
        assert condition == {"value": "07:30", "match_type": match_type}


def test_condition_schema_normalizes_time_value():
    condition = const.CONDITION_SCHEMA(
        time_condition(const.MATCH_TYPE_AFTER_TIME, "7:05:00")
    )
    assert condition["value"] == "07:05"
    condition = const.CONDITION_SCHEMA(
        time_condition(const.MATCH_TYPE_AFTER_TIME, "07:05:30")
    )
    assert condition["value"] == "07:05:30"


def test_condition_schema_accepts_stored_none_placeholders():
    """Stored conditions come back from the card with None entity/attribute."""
    condition = const.CONDITION_SCHEMA(
        {
            "entity_id": None,
            "attribute": None,
            "value": "22:15",
            "match_type": const.MATCH_TYPE_BEFORE_TIME,
        }
    )
    assert condition == {"value": "22:15", "match_type": const.MATCH_TYPE_BEFORE_TIME}


def test_condition_schema_rejects_time_condition_with_entity():
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(
            {
                "entity_id": "sun.sun",
                "value": "07:30",
                "match_type": const.MATCH_TYPE_AFTER_TIME,
            }
        )


@pytest.mark.parametrize("value", ["24:00", "7:5", "banana", 730, ""])
def test_condition_schema_rejects_invalid_time(value):
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(time_condition(const.MATCH_TYPE_BEFORE_TIME, value))


def test_condition_schema_still_requires_entity_for_other_conditions():
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA({"value": "off", "match_type": "is"})
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(
            {"value": 16, "match_type": const.MATCH_TYPE_BEFORE_SUNRISE}
        )
    condition = const.CONDITION_SCHEMA(
        {"entity_id": "binary_sensor.window", "value": "off", "match_type": "is"}
    )
    assert condition["entity_id"] == "binary_sensor.window"
