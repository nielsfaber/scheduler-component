"""Functional tests for workday based schedules of the Scheduler integration.

Covers schedules restricted to workdays or weekend days
(docs/SPECIFICATION.md FR-4, FR-5; TODO.md item 5): the state of the
workday sensor decides whether a timeslot on the current day is armed,
a change of the sensor re-arms the timer, and a sensor which marks no
day as a workday leaves the schedule unavailable until a valid day
appears again.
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
WORKDAYS = ["mon", "tue", "wed", "thu", "fri"]


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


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


def async_set_workday_sensor(hass: HomeAssistant, state: str, workdays=None) -> None:
    """Set the state of the workday sensor."""
    attributes = {}
    if workdays is not None:
        attributes["workdays"] = workdays
    hass.states.async_set(const.WORKDAY_ENTITY, state, attributes)


async def test_workday_schedule_triggers_on_workday(hass: HomeAssistant) -> None:
    """A workday schedule is armed for today when the sensor is on."""
    await async_start_config_flow(hass)
    async_set_workday_sensor(hass, "on", WORKDAYS)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Workday schedule", [{"start": slot, "actions": [ACTION]}],
        weekdays=["workday"],
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    # the sensor state marks today as a workday, so the slot is armed for today
    assert trigger.date() == now.date()
    assert trigger.strftime("%H:%M") == slot
    assert hass.states.get(entity_id).state == STATE_ON


async def test_weekend_schedule_triggers_on_weekend(hass: HomeAssistant) -> None:
    """A weekend schedule is armed for today when the sensor is off."""
    await async_start_config_flow(hass)
    async_set_workday_sensor(hass, "off", WORKDAYS)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Weekend schedule", [{"start": slot, "actions": [ACTION]}],
        weekdays=["weekend"],
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    # the sensor state marks today as a weekend day
    assert trigger.date() == now.date()
    assert trigger.strftime("%H:%M") == slot
    assert hass.states.get(entity_id).state == STATE_ON


async def test_workday_sensor_change_rearms_timer(hass: HomeAssistant) -> None:
    """A workday schedule re-arms when the workday sensor changes."""
    await async_start_config_flow(hass)
    async_set_workday_sensor(hass, "off", WORKDAYS)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Sensor schedule", [{"start": slot, "actions": [ACTION]}],
        weekdays=["workday"],
    )

    # the sensor is off, so today is not a workday and the slot is
    # armed for a next workday instead
    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    assert trigger.date() != now.date()
    assert trigger.strftime("%H:%M") == slot

    # the sensor turns on, so today becomes a workday
    async_set_workday_sensor(hass, "on", WORKDAYS)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger.date() == now.date()
    assert new_trigger.strftime("%H:%M") == slot


async def test_workday_sensor_without_valid_days(hass: HomeAssistant) -> None:
    """A schedule is unavailable while the sensor marks no valid day."""
    await async_start_config_flow(hass)
    async_set_workday_sensor(hass, "on", WORKDAYS)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Empty workdays schedule", [{"start": slot, "actions": [ACTION]}],
        weekdays=["workday"],
    )
    assert hass.states.get(entity_id).state == STATE_ON

    # no day is marked as a workday anymore and the sensor state marks
    # today as a weekend day, so no timeslot can be computed
    async_set_workday_sensor(hass, "off", [])
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == "unavailable"
    assert state.attributes["next_trigger"] is None

    # the sensor marks today as a workday again
    async_set_workday_sensor(hass, "on", [])
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    assert trigger.date() == now.date()
    assert len(calls) == 0
