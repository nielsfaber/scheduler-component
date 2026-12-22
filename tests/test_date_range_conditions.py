"""Tests for date-range conditions (in_date_range).

The configured range is a user-chosen annually recurring
"MM-DD..MM-DD" range per condition, never a fixed period. Both bounds
are inclusive; a start after the end wraps across the new year. This
is a yearly recurrence, unlike the schedule start_date/end_date which
are absolute dates. Feb 29 is compared as a (month, day) tuple: in
non-leap years a range starting "02-29" effectively starts Mar 1, a
range ending "02-29" effectively ends Feb 28, and "02-29..02-29"
only passes in leap years.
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
    """Configured ranges are local (Home Assistant) dates."""
    previous = dt_util.DEFAULT_TIME_ZONE
    hass.config.time_zone = "Europe/Rome"
    dt_util.set_default_time_zone(TZ)
    yield
    dt_util.set_default_time_zone(previous)


def date_condition(value):
    # no entity_id: date-range conditions do not point at a (fake) entity
    return {"value": value, "match_type": const.MATCH_TYPE_IN_DATE_RANGE}


def on(year, month, day, hour=12):
    return datetime.datetime(year, month, day, hour, tzinfo=TZ)


def passes(hass, value, now):
    return validate_condition(hass, date_condition(value), now=now)


def test_same_year_range_bounds_inclusive(hass):
    value = "06-01..08-31"
    assert passes(hass, value, on(2026, 5, 31)) is False
    assert passes(hass, value, on(2026, 6, 1)) is True  # start, inclusive
    assert passes(hass, value, on(2026, 7, 15)) is True
    assert passes(hass, value, on(2026, 8, 31)) is True  # end, inclusive
    assert passes(hass, value, on(2026, 9, 1)) is False
    # recurs every year, it is not an absolute period
    assert passes(hass, value, on(2027, 7, 15)) is True
    assert passes(hass, value, on(2030, 1, 15)) is False


def test_range_wrapping_across_new_year(hass):
    value = "12-01..01-06"
    assert passes(hass, value, on(2026, 11, 30)) is False
    assert passes(hass, value, on(2026, 12, 1)) is True  # start, inclusive
    assert passes(hass, value, on(2026, 12, 31)) is True
    assert passes(hass, value, on(2027, 1, 1)) is True
    assert passes(hass, value, on(2027, 1, 6)) is True  # end, inclusive
    assert passes(hass, value, on(2027, 1, 7)) is False
    assert passes(hass, value, on(2027, 6, 15)) is False


def test_single_day_and_full_year_ranges(hass):
    assert passes(hass, "12-25..12-25", on(2026, 12, 24)) is False
    assert passes(hass, "12-25..12-25", on(2026, 12, 25)) is True
    assert passes(hass, "12-25..12-25", on(2026, 12, 26)) is False
    for month, day in [(1, 1), (2, 28), (6, 15), (12, 31)]:
        assert passes(hass, "01-01..12-31", on(2026, month, day)) is True
    # wrapping by one day covers the whole year
    for month, day in [(1, 1), (6, 1), (6, 2), (12, 31)]:
        assert passes(hass, "06-02..06-01", on(2026, month, day)) is True


def test_feb_29_in_leap_and_non_leap_years(hass):
    # 2028 is a leap year, 2026/2027 are not
    # single leap day: only passes when Feb 29 exists
    assert passes(hass, "02-29..02-29", on(2028, 2, 28)) is False
    assert passes(hass, "02-29..02-29", on(2028, 2, 29)) is True
    assert passes(hass, "02-29..02-29", on(2028, 3, 1)) is False
    assert passes(hass, "02-29..02-29", on(2027, 2, 28)) is False
    assert passes(hass, "02-29..02-29", on(2027, 3, 1)) is False
    # range starting Feb 29: in non-leap years it effectively starts Mar 1
    assert passes(hass, "02-29..03-15", on(2028, 2, 29)) is True
    assert passes(hass, "02-29..03-15", on(2027, 2, 28)) is False
    assert passes(hass, "02-29..03-15", on(2027, 3, 1)) is True
    # range ending Feb 29: in non-leap years it effectively ends Feb 28
    assert passes(hass, "02-01..02-29", on(2028, 2, 29)) is True
    assert passes(hass, "02-01..02-29", on(2028, 3, 1)) is False
    assert passes(hass, "02-01..02-29", on(2027, 2, 28)) is True
    assert passes(hass, "02-01..02-29", on(2027, 3, 1)) is False
    # Feb 29 inside a range needs no special case
    assert passes(hass, "02-01..03-01", on(2028, 2, 29)) is True
    assert passes(hass, "02-01..03-01", on(2027, 2, 28)) is True
    # wrapping range ending Feb 29
    assert passes(hass, "12-01..02-29", on(2028, 2, 29)) is True
    assert passes(hass, "12-01..02-29", on(2027, 2, 28)) is True
    assert passes(hass, "12-01..02-29", on(2027, 3, 1)) is False


def test_configured_range_is_local_date(hass):
    """2026-12-01 00:30 Europe/Rome is still 2026-11-30 in UTC."""
    value = "12-01..01-06"
    now_utc = datetime.datetime(2026, 11, 30, 23, 30, tzinfo=datetime.timezone.utc)
    assert passes(hass, value, now_utc) is True
    before_utc = datetime.datetime(2026, 11, 30, 22, 30, tzinfo=datetime.timezone.utc)
    assert passes(hass, value, before_utc) is False


@pytest.mark.parametrize(
    "value",
    ["banana", "12-01", "12-01..", "..01-06", "2026-12-01..2027-01-06", 1201, ""],
)
def test_invalid_stored_value_fails_closed(hass, value):
    assert passes(hass, value, on(2026, 12, 15)) is False


def test_parse_date_range_value():
    assert const.parse_date_range_value("06-01..08-31") == ((6, 1), (8, 31))
    assert const.parse_date_range_value("12-01..01-06") == ((12, 1), (1, 6))
    assert const.parse_date_range_value("6-1..8-31") == ((6, 1), (8, 31))
    assert const.parse_date_range_value("02-29..02-29") == ((2, 29), (2, 29))
    assert const.parse_date_range_value(" 12-01..01-06 ") == ((12, 1), (1, 6))
    # month-days that do not exist
    assert const.parse_date_range_value("02-30..03-01") is None
    assert const.parse_date_range_value("04-31..05-01") is None
    assert const.parse_date_range_value("13-01..12-31") is None
    assert const.parse_date_range_value("00-10..12-31") is None
    assert const.parse_date_range_value("12-00..01-06") is None
    assert const.parse_date_range_value("12-32..01-06") is None
    # malformed
    assert const.parse_date_range_value("12/01..01/06") is None
    assert const.parse_date_range_value("12-01...01-06") is None
    assert const.parse_date_range_value("12-01-01-06") is None
    assert const.parse_date_range_value("") is None
    assert const.parse_date_range_value(1201) is None
    assert const.parse_date_range_value(None) is None


def test_condition_schema_accepts_date_range_without_entity():
    condition = const.CONDITION_SCHEMA(date_condition("12-01..01-06"))
    assert condition == {
        "value": "12-01..01-06",
        "match_type": const.MATCH_TYPE_IN_DATE_RANGE,
    }


def test_condition_schema_normalizes_date_range_value():
    condition = const.CONDITION_SCHEMA(date_condition("6-1..8-31"))
    assert condition["value"] == "06-01..08-31"


def test_condition_schema_accepts_stored_none_placeholders():
    """Stored conditions come back from the card with None entity/attribute."""
    condition = const.CONDITION_SCHEMA(
        {
            "entity_id": None,
            "attribute": None,
            "value": "12-01..01-06",
            "match_type": const.MATCH_TYPE_IN_DATE_RANGE,
        }
    )
    assert condition == {
        "value": "12-01..01-06",
        "match_type": const.MATCH_TYPE_IN_DATE_RANGE,
    }


def test_condition_schema_rejects_date_range_with_entity():
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(
            {
                "entity_id": "sun.sun",
                "value": "12-01..01-06",
                "match_type": const.MATCH_TYPE_IN_DATE_RANGE,
            }
        )


@pytest.mark.parametrize(
    "value",
    [
        "02-30..03-01",
        "04-31..05-01",
        "13-01..12-31",
        "12-01",
        "2026-12-01..2027-01-06",
        "banana",
        1201,
        "",
    ],
)
def test_condition_schema_rejects_invalid_date_range(value):
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(date_condition(value))


def test_condition_schema_still_requires_entity_for_other_conditions():
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA({"value": "off", "match_type": "is"})
    with pytest.raises(vol.Invalid):
        const.CONDITION_SCHEMA(
            {"value": 16, "match_type": const.MATCH_TYPE_BEFORE_SUNRISE}
        )
    # time conditions keep working without an entity
    condition = const.CONDITION_SCHEMA(
        {"value": "07:30", "match_type": const.MATCH_TYPE_AFTER_TIME}
    )
    assert condition == {"value": "07:30", "match_type": const.MATCH_TYPE_AFTER_TIME}
