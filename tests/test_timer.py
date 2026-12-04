"""Functional tests for the timers of the Scheduler integration.

Covers the timer behaviour of schedules
(docs/SPECIFICATION.md FR-3, FR-4, NFR-3; TODO.md item 3): a
schedule triggers the actions of its timeslot when the slot starts and
re-arms for the next timeslot and for the next day, a slot with a stop
time crossing midnight stays active across midnight, schedules with a
future start date or a past end date do not trigger before the start
date or after the end date, and slot times are interpreted in the
configured local time zone.
"""

import datetime
import zoneinfo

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


async def test_schedule_triggers_at_slot_start_and_rearms(hass, freezer) -> None:
    """The actions run when the timeslot starts, then the timer re-arms."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Timer schedule", [{"start": slot, "actions": [ACTION]}]
    )

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    trigger = next_trigger(hass, entity_id)
    assert trigger is not None
    assert trigger.strftime("%H:%M") == slot

    # fire at the start of the timeslot
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    state = hass.states.get(entity_id)
    assert state.state == "triggered"
    assert state.attributes["current_slot"] == 0

    # after the triggered minute the timer re-arms for the next day
    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=70))
    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert len(calls) == 1
    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger.strftime("%H:%M") == slot
    assert new_trigger.date() == trigger.date() + datetime.timedelta(days=1)


async def test_multi_slot_schedule_triggers_each_slot(hass, freezer) -> None:
    """A schedule with several timeslots triggers each slot in order."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    first_slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    second_slot = (now + datetime.timedelta(minutes=4)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass,
        "Multi slot schedule",
        [
            {"start": first_slot, "actions": [ACTION]},
            {"start": second_slot, "actions": [ACTION]},
        ],
    )

    first_trigger = next_trigger(hass, entity_id)
    assert first_trigger.strftime("%H:%M") == first_slot

    # first timeslot
    await async_fire(hass, freezer, first_trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"

    # the timer re-arms for the second timeslot
    await async_fire(hass, freezer, first_trigger + datetime.timedelta(seconds=70))
    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert state.attributes["next_slot"] == 1
    second_trigger = next_trigger(hass, entity_id)
    assert second_trigger.strftime("%H:%M") == second_slot

    # second timeslot
    await async_fire(hass, freezer, second_trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 2
    assert hass.states.get(entity_id).state == "triggered"

    # the timer re-arms for the first timeslot of the next day
    await async_fire(hass, freezer, second_trigger + datetime.timedelta(seconds=70))
    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert state.attributes["next_slot"] == 0
    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger.strftime("%H:%M") == first_slot
    assert new_trigger.date() == first_trigger.date() + datetime.timedelta(days=1)


async def test_slot_crossing_midnight_stays_active(hass, freezer) -> None:
    """A timeslot ending at midnight stays active across midnight."""
    await async_start_config_flow(hass)

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Midnight schedule",
        [{"start": "23:58", "stop": "00:00", "actions": [ACTION]}],
    )

    start = next_trigger(hass, entity_id)
    assert start.strftime("%H:%M") == "23:58"

    # the slot starts
    await async_fire(hass, freezer, start + datetime.timedelta(seconds=30))
    assert len(calls) == 1
    state = hass.states.get(entity_id)
    assert state.state == "triggered"
    assert state.attributes["current_slot"] == 0

    # the timer re-arms within the slot; the slot is still active until
    # midnight; the timer is armed for the end of the slot, while the
    # next_trigger attribute holds the start of the next timeslot
    await async_fire(hass, freezer, start + datetime.timedelta(seconds=95))
    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert state.attributes["current_slot"] == 0
    assert next_trigger(hass, entity_id).strftime("%H:%M") == "23:58"

    # the slot ends at midnight and the timer re-arms for the next
    # evening
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0)
    midnight += datetime.timedelta(days=1)
    await async_fire(hass, freezer, midnight + datetime.timedelta(seconds=70))
    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert state.attributes["current_slot"] is None
    assert len(calls) == 1
    new_trigger = next_trigger(hass, entity_id)
    assert new_trigger.strftime("%H:%M") == "23:58"
    assert new_trigger.date() == midnight.date()


async def test_future_start_date_postpones_trigger(hass, freezer) -> None:
    """A schedule with a future start date triggers from that date on."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    start_date = (now + datetime.timedelta(days=7)).date().isoformat()
    entity_id, calls = await async_create_test_schedule(
        hass,
        "Postponed schedule",
        [{"start": slot, "actions": [ACTION]}],
        start_date=start_date,
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger.date().isoformat() == start_date
    assert trigger.strftime("%H:%M") == slot

    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"


async def test_past_end_date_completes_schedule(hass, freezer) -> None:
    """A schedule with a past end date is completed and does not trigger."""
    await async_start_config_flow(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    end_date = (now - datetime.timedelta(days=1)).date().isoformat()
    entity_id, calls = await async_create_test_schedule(
        hass,
        "Expired schedule",
        [{"start": slot, "actions": [ACTION]}],
        end_date=end_date,
    )

    state = hass.states.get(entity_id)
    assert state.state == "completed"
    # the slot computation still returns the (past) timestamp of the
    # timeslot, but no timer is armed for a moment in the past
    trigger = next_trigger(hass, entity_id)
    assert trigger is not None

    # no timer is armed, so passing the timeslot does not trigger actions
    fire_at = dt_util.as_local(dt_util.utcnow()) + datetime.timedelta(
        minutes=2, seconds=5
    )
    await async_fire(hass, freezer, fire_at)
    assert len(calls) == 0
    assert hass.states.get(entity_id).state == "completed"


async def test_slot_times_use_local_time_zone(hass, freezer) -> None:
    """Slot times are interpreted in the configured local time zone."""
    await async_start_config_flow(hass)

    hass.config.time_zone = "Europe/Paris"
    dt_util.set_default_time_zone(zoneinfo.ZoneInfo("Europe/Paris"))

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    entity_id, calls = await async_create_test_schedule(
        hass, "Timezone schedule", [{"start": slot, "actions": [ACTION]}]
    )

    trigger = next_trigger(hass, entity_id)
    assert trigger.strftime("%H:%M") == slot
    assert trigger.tzinfo is not None

    await async_fire(hass, freezer, trigger + datetime.timedelta(seconds=5))
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"
