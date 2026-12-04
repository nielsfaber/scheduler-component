"""Functional tests for sun based times of the Scheduler integration.

Covers sun-relative timeslots (docs/SPECIFICATION.md FR-3, NFR-4;
TODO.md item 4): a timeslot relative to sunrise or sunset is armed at
the announced sun time plus the offset and triggers then, a schedule
with a sun time stays unavailable until the sun entity appears and
recovers without further changes, and a change of the announced sun
time re-arms the timer only when the shift is significant.
"""

import datetime

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from custom_components.scheduler import const

try:
    from pytest_homeassistant.common import async_fire_time_changed
except ImportError:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")

ACTION = {"service": "test.record", "entity_id": "light.my_lamp"}


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


async def async_fire(hass: HomeAssistant, when: datetime.datetime) -> None:
    """Advance the time of the test instance to the given moment."""
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()
    await hass.async_block_till_done()


async def async_create_test_schedule(
    hass: HomeAssistant, name: str, timeslots: list, **extra
):
    """Add a schedule and return its entity id and the recorded calls."""
    hass.states.async_set("light.my_lamp", "off")
    calls = []

    async def async_record(call):
        calls.append(call)

    hass.services.async_register("test", "record", async_record)

    data = {
        "name": name,
        "repeat_type": "repeat",
        "timeslots": timeslots,
    }
    data.update(extra)
    await hass.services.async_call(const.DOMAIN, "add", data, blocking=True)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    return "switch.schedule_{}".format(slugify(name)), calls


def next_trigger(hass: HomeAssistant, entity_id: str):
    """Return the moment for which the schedule timer is armed."""
    return dt_util.parse_datetime(
        hass.states.get(entity_id).attributes["next_trigger"]
    )


def async_set_sun(hass: HomeAssistant, next_rising, next_setting) -> None:
    """Announce sun times on the sun entity."""
    hass.states.async_set(
        const.SUN_ENTITY,
        "above_horizon",
        {
            "next_rising": next_rising.isoformat(),
            "next_setting": next_setting.isoformat(),
        },
    )


def sun_time(value: datetime.datetime, offset_minutes: int) -> datetime.datetime:
    """Compute the expected trigger for a sun time with an offset.

    Mirrors the calculation of the integration: the announced sun time
    is truncated to the minute, the offset is applied afterwards and an
    offset which would cross the start of the day is capped.
    """
    ts = dt_util.as_local(value).replace(second=0, microsecond=0)
    time_of_day = datetime.timedelta(hours=ts.hour, minutes=ts.minute)
    offset = datetime.timedelta(minutes=offset_minutes)
    if offset_minutes < 0 and (time_of_day + offset).total_seconds() < 0:
        # the offset would shift the time past the start of the day
        return ts.replace(hour=0, minute=0)
    return ts + offset


async def test_sunrise_slot_triggers_at_sun_time(hass: HomeAssistant) -> None:
    """A timeslot at sunrise plus offset triggers at the computed moment."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    async_set_sun(
        hass,
        now + datetime.timedelta(hours=2),
        now + datetime.timedelta(hours=10),
    )

    entity_id, calls = await async_create_test_schedule(
        hass, "Sunrise schedule", [{"start": "sunrise+00:30:00", "actions": [ACTION]}]
    )

    expected = sun_time(now + datetime.timedelta(hours=2), 30)
    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    assert trigger == expected

    # fire at the start of the timeslot
    await async_fire(hass, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    state = hass.states.get(entity_id)
    assert state.state == "triggered"
    assert state.attributes["current_slot"] == 0


async def test_sunset_slot_with_negative_offset(hass: HomeAssistant) -> None:
    """A timeslot before sunset is armed at the sunset time minus offset."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    setting = now + datetime.timedelta(hours=3)
    async_set_sun(
        hass,
        now + datetime.timedelta(hours=1),
        setting,
    )

    entity_id, calls = await async_create_test_schedule(
        hass, "Sunset schedule", [{"start": "sunset-00:15:00", "actions": [ACTION]}]
    )

    expected = sun_time(setting, -15)
    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    assert trigger == expected
    assert len(calls) == 0


async def test_missing_sun_entity_recovers_when_sun_appears(
    hass: HomeAssistant,
) -> None:
    """A sun based schedule becomes available once the sun entity appears."""
    await async_start_config_flow(hass)

    # the sun entity is not present yet
    entity_id, calls = await async_create_test_schedule(
        hass, "Late sun schedule", [{"start": "sunrise+00:00:00", "actions": [ACTION]}]
    )

    state = hass.states.get(entity_id)
    assert state.state == "unavailable"
    assert state.attributes["next_trigger"] is None

    # the sun entity appears with the next sunrise announcement
    now = dt_util.as_local(dt_util.utcnow())
    rising = now + datetime.timedelta(hours=2)
    async_set_sun(
        hass,
        rising,
        now + datetime.timedelta(hours=10),
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    trigger = next_trigger(hass, entity_id)
    assert trigger == sun_time(rising, 0)

    # the schedule triggers at the announced sunrise
    await async_fire(hass, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"


async def test_sun_time_change_rearms_within_window(hass: HomeAssistant) -> None:
    """A significant shift of the sun time re-arms the timer, a small one not."""
    await async_start_config_flow(hass)

    # the seconds are dropped so that the small shift below does not
    # cross a minute boundary: the timer re-arms at minute granularity
    now = dt_util.as_local(dt_util.utcnow()).replace(second=0, microsecond=0)
    rising = now + datetime.timedelta(hours=2)
    setting = now + datetime.timedelta(hours=10)
    async_set_sun(hass, rising, setting)

    entity_id, calls = await async_create_test_schedule(
        hass, "Sun update schedule", [{"start": "sunrise+00:10:00", "actions": [ACTION]}]
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger == sun_time(rising, 10)

    # a shift of several minutes re-arms the timer
    rising = rising + datetime.timedelta(minutes=5)
    async_set_sun(hass, rising, setting)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger == sun_time(rising, 10)
    assert (new_trigger - trigger).total_seconds() == 5 * 60

    # a shift of a few seconds does not re-arm the timer
    rising = rising + datetime.timedelta(seconds=10)
    async_set_sun(hass, rising, setting)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert next_trigger(hass, entity_id) == new_trigger
    assert len(calls) == 0
