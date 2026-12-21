"""Tests for sun-relative conditions (issue #578).

The offset is a user-configurable parameter of each condition: the tests
below use several different offsets (0, 5, 16 and 45 minutes) to show the
amount is not fixed in code.
"""

import datetime
from zoneinfo import ZoneInfo

import pytest
import voluptuous as vol

from custom_components.scheduler import actions, const
from custom_components.scheduler.actions import validate_condition

TZ = ZoneInfo("Europe/Rome")
SUNRISE = datetime.datetime(2026, 12, 19, 6, 16, tzinfo=TZ)
SUNSET = datetime.datetime(2026, 12, 19, 16, 45, tzinfo=TZ)


@pytest.fixture(autouse=True)
def sun_entity(hass, monkeypatch):
    """Provide sun.sun and deterministic sunrise/sunset times."""
    hass.states.async_set(const.SUN_ENTITY, "below_horizon")

    def fake_event(_hass, event, _date):
        return SUNRISE if event == "sunrise" else SUNSET

    monkeypatch.setattr(actions, "get_astral_event_date", fake_event)


def sun_condition(match_type, value):
    return {
        "entity_id": const.SUN_ENTITY,
        "value": value,
        "match_type": match_type,
    }


def at(hour, minute, second=0):
    return datetime.datetime(2026, 12, 19, hour, minute, second, tzinfo=TZ)


@pytest.mark.parametrize("offset", [0, 5, 16, 45, "00:16", "00:45"])
def test_before_sunrise_exactly_at_offset_passes(hass, offset):
    minutes = 16 if offset == "00:16" else 45 if offset == "00:45" else offset
    now = SUNRISE - datetime.timedelta(minutes=minutes)
    condition = sun_condition(const.MATCH_TYPE_BEFORE_SUNRISE, offset)
    assert validate_condition(hass, condition, now=now) is True


@pytest.mark.parametrize("offset", [5, 16, 45])
def test_before_sunrise_inside_offset_fails(hass, offset):
    now = SUNRISE - datetime.timedelta(minutes=offset - 1)
    condition = sun_condition(const.MATCH_TYPE_BEFORE_SUNRISE, offset)
    assert validate_condition(hass, condition, now=now) is False


def test_before_sunrise_use_case_0600(hass):
    """06:00 garden lights: only if at least 16 minutes before sunrise."""
    condition = sun_condition(const.MATCH_TYPE_BEFORE_SUNRISE, "00:16")
    # winter: sunrise 06:16 -> exactly 16 minutes, passes
    assert validate_condition(hass, condition, now=at(6, 0)) is True
    # one minute later it no longer passes
    assert validate_condition(hass, condition, now=at(6, 1)) is False
    # sunrise already passed (summer morning): does not pass, and does not
    # roll over to tomorrow's sunrise in the evening either
    assert validate_condition(hass, condition, now=at(7, 0)) is False
    assert validate_condition(hass, condition, now=at(22, 0)) is False


@pytest.mark.parametrize("offset", [0, 5, 16, 45])
def test_after_sunrise(hass, offset):
    condition = sun_condition(const.MATCH_TYPE_AFTER_SUNRISE, offset)
    exactly = SUNRISE + datetime.timedelta(minutes=offset)
    assert validate_condition(hass, condition, now=exactly) is True
    if offset:
        before = SUNRISE + datetime.timedelta(minutes=offset - 1)
        assert validate_condition(hass, condition, now=before) is False
    # before sunrise it never passes
    assert validate_condition(hass, condition, now=at(5, 0)) is False


@pytest.mark.parametrize("offset", [0, 5, 16, 45])
def test_before_sunset(hass, offset):
    condition = sun_condition(const.MATCH_TYPE_BEFORE_SUNSET, offset)
    exactly = SUNSET - datetime.timedelta(minutes=offset)
    assert validate_condition(hass, condition, now=exactly) is True
    if offset:
        inside = SUNSET - datetime.timedelta(minutes=offset - 1)
        assert validate_condition(hass, condition, now=inside) is False
    # after sunset it does not pass
    assert validate_condition(hass, condition, now=at(20, 0)) is False


@pytest.mark.parametrize("offset", [0, 5, 16, 45])
def test_after_sunset(hass, offset):
    condition = sun_condition(const.MATCH_TYPE_AFTER_SUNSET, offset)
    exactly = SUNSET + datetime.timedelta(minutes=offset)
    assert validate_condition(hass, condition, now=exactly) is True
    if offset:
        before = SUNSET + datetime.timedelta(minutes=offset - 1)
        assert validate_condition(hass, condition, now=before) is False
    # during the day it does not pass
    assert validate_condition(hass, condition, now=at(12, 0)) is False


def test_sun_condition_unavailable_sun_fails(hass):
    hass.states.async_set(const.SUN_ENTITY, "unavailable")
    condition = sun_condition(const.MATCH_TYPE_BEFORE_SUNRISE, 16)
    assert validate_condition(hass, condition, now=at(6, 0)) is False


def test_parse_sun_offset():
    assert const.parse_sun_offset(0) == datetime.timedelta(0)
    assert const.parse_sun_offset(16) == datetime.timedelta(minutes=16)
    assert const.parse_sun_offset(45) == datetime.timedelta(minutes=45)
    assert const.parse_sun_offset("00:16") == datetime.timedelta(minutes=16)
    assert const.parse_sun_offset("01:30:00") == datetime.timedelta(minutes=90)
    assert const.parse_sun_offset(-5) is None
    assert const.parse_sun_offset("16") is None
    assert const.parse_sun_offset("banana") is None
    assert const.parse_sun_offset(True) is None


def test_condition_schema_accepts_sun_condition():
    for value in [0, 5, 16, 45, "00:16"]:
        condition = const.CONDITION_SCHEMA(
            sun_condition(const.MATCH_TYPE_BEFORE_SUNRISE, value)
        )
        assert condition["value"] == value


def test_condition_schema_rejects_sun_condition_on_other_entity():
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(
            {
                "entity_id": "light.garden",
                "value": 16,
                "match_type": const.MATCH_TYPE_BEFORE_SUNRISE,
            }
        )


@pytest.mark.parametrize("value", [-1, "16", "banana"])
def test_condition_schema_rejects_invalid_sun_offset(value):
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(sun_condition(const.MATCH_TYPE_AFTER_SUNSET, value))


def test_condition_schema_still_accepts_entity_condition():
    condition = const.CONDITION_SCHEMA(
        {"entity_id": "binary_sensor.window", "value": "off", "match_type": "is"}
    )
    assert condition["match_type"] == "is"
