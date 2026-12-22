"""Tests for timeslots relative to sunrise or sunset around a DST change."""

import datetime

from custom_components.scheduler import const
from custom_components.scheduler.timer import TimerHandler
import pytest

from homeassistant.const import SUN_EVENT_SUNSET
from homeassistant.helpers.sun import get_astral_event_date, get_astral_event_next
import homeassistant.util.dt as dt_util

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]


@pytest.mark.parametrize(
    ("now", "weekdays", "expected_date", "expected_hour"),
    [
        pytest.param(
            "2027-03-27 19:34:30",
            ["daily"],
            datetime.date(2027, 3, 28),
            20,
            id="after-sunset-on-the-eve-of-spring-dst",
        ),
        pytest.param(
            "2027-03-26 21:00:00",
            WEEKDAYS,
            datetime.date(2027, 3, 29),
            20,
            id="weekdays-across-spring-dst",
        ),
        pytest.param(
            "2027-10-29 21:00:00",
            WEEKDAYS,
            datetime.date(2027, 11, 1),
            18,
            id="weekdays-across-autumn-dst",
        ),
    ],
)
async def test_sunset_is_computed_for_the_planned_date(
    hass, freezer, now, weekdays, expected_date, expected_hour
):
    """Use the sunset of the planned date, not the clock time of the next one."""
    await hass.config.async_update(
        time_zone="Europe/Madrid", latitude=40.4168, longitude=-3.7038
    )
    freezer.move_to(
        dt_util.parse_datetime(now).replace(tzinfo=dt_util.get_default_time_zone())
    )
    next_setting = get_astral_event_next(hass, SUN_EVENT_SUNSET)
    hass.states.async_set(
        const.SUN_ENTITY, "below_horizon", {"next_setting": next_setting.isoformat()}
    )

    ts = _timer(hass, weekdays).calculate_timestamp("sunset+00:00:00")

    sunset = dt_util.as_local(
        get_astral_event_date(hass, SUN_EVENT_SUNSET, expected_date)
    )
    assert ts == sunset.replace(second=0, microsecond=0)
    assert (ts.date(), ts.hour) == (expected_date, expected_hour)


async def test_sunrise_on_the_first_day_after_polar_night(hass, freezer):
    """A day without sunrise moves the timeslot to the next day that has one."""
    await hass.config.async_update(
        time_zone="Europe/Oslo", latitude=69.6496, longitude=18.9560, elevation=0
    )
    freezer.move_to(
        datetime.datetime(2027, 1, 20, 12, tzinfo=dt_util.get_default_time_zone())
    )
    hass.states.async_set(const.SUN_ENTITY, "below_horizon")

    ts = _timer(hass, ["daily"]).calculate_timestamp("sunrise+00:00:00")

    assert (ts.date(), ts.hour) == (datetime.date(2027, 1, 21), 10)


def _timer(hass, weekdays):
    timer = object.__new__(TimerHandler)
    timer.hass = hass
    timer.id = "schedule_test"
    timer._weekdays = weekdays
    timer._start_date = None
    timer._end_date = None
    return timer
