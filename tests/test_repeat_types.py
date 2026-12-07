"""Functional tests for the repeat types of the Scheduler integration.

Covers the repeat types of a schedule (docs/SPECIFICATION.md FR-8,
FR-2; TODO.md item 7): a schedule with repeat type single is removed
once its last timeslot has ended, and a schedule with repeat type
pause is turned off when its last timeslot has ended and can be
turned back on to resume the schedule on the next day.
"""

import datetime

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import STATE_OFF, STATE_ON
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


async def async_fire(hass: HomeAssistant, freezer, when: datetime.datetime) -> None:
    """Advance the mocked clock to the given moment and run due timers.

    The freezer controls the wall clock that the integration reads
    through ``homeassistant.util.dt``, while ``async_fire_time_changed``
    runs the point in time timers that are due at the given moment.
    """
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt_util.UTC)
    freezer.move_to(when.astimezone(dt_util.UTC))
    async_fire_time_changed(hass)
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


async def test_single_schedule_is_removed_after_slot(hass: HomeAssistant, freezer) -> None:
    """A single schedule is deleted once its timeslot has ended."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Single schedule", [{"start": slot, "actions": [ACTION]}],
        repeat_type="single",
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger.strftime("%H:%M") == slot

    # the timeslot starts and the actions are executed
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"

    # after the triggered minute the schedule is removed entirely
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=70))

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    assert hass.states.get(entity_id) is None
    assert hass.data[const.DOMAIN]["schedules"] == {}
    assert coordinator.store.schedules == {}


async def test_pause_schedule_stops_after_slot(hass: HomeAssistant, freezer) -> None:
    """A paused schedule completes and is resumed by turning it on."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Pause schedule", [{"start": slot, "actions": [ACTION]}],
        repeat_type="pause",
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger.strftime("%H:%M") == slot

    # the timeslot starts and the actions are executed
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"

    # after the triggered minute the schedule is disabled
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=70))

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    schedule_id = next(iter(hass.data[const.DOMAIN]["schedules"]))
    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF
    assert coordinator.store.schedules[schedule_id].enabled is False

    # turning the schedule back on resumes it for the next day
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert coordinator.store.schedules[schedule_id].enabled is True
    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger is not None
    assert new_trigger.strftime("%H:%M") == slot
    assert new_trigger.date() == trigger.date() + datetime.timedelta(days=1)


async def test_repeat_schedule_stays_enabled_after_slot(hass: HomeAssistant, freezer) -> None:
    """A repeating schedule stays enabled and re-arms for the next day."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Repeat schedule", [{"start": slot, "actions": [ACTION]}],
        repeat_type="repeat",
    )

    trigger = next_trigger(hass, entity_id)

    # the timeslot starts, and after the triggered minute the schedule
    # re-arms for the next day while staying enabled
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=70))

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    schedule_id = next(iter(hass.data[const.DOMAIN]["schedules"]))
    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert coordinator.store.schedules[schedule_id].enabled is True
    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger.strftime("%H:%M") == slot
    assert new_trigger.date() == trigger.date() + datetime.timedelta(days=1)
