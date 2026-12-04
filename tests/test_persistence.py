"""Functional tests for persistence of the Scheduler integration.

Covers the storage of schedules (docs/SPECIFICATION.md FR-10, NFR-6;
TODO.md item 8): schedules are restored from the storage on startup, a
timeslot which was missed while Home Assistant was down is executed on
startup unless it already ran before the shutdown, schedules are
written to the storage, and the reload_storage service replaces the
schedules with the contents of the storage.
"""

import datetime

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant

from custom_components.scheduler import const
from custom_components.scheduler.store import STORAGE_KEY, STORAGE_VERSION

try:
    from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
except ImportError:
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")

ACTION = {"service": "test.record", "entity_id": "light.my_lamp"}


def async_register_recorder(hass: HomeAssistant) -> list:
    """Register a service recording the executed actions."""
    hass.states.async_set("light.my_lamp", "off")
    calls = []

    async def async_record(call):
        calls.append(call)

    hass.services.async_register("test", "record", async_record)
    return calls


def make_stored_schedule(name: str, start: str, stop=None, **extra) -> dict:
    """Create a schedule entry in the storage format."""
    timeslot = {
        "start": start,
        "stop": stop,
        "conditions": [],
        "condition_type": None,
        "track_conditions": False,
        "actions": [
            {
                "service": "test.record",
                "entity_id": "light.my_lamp",
                "service_data": {},
            }
        ],
    }
    schedule = {
        "schedule_id": extra.pop("schedule_id", "record01"),
        "weekdays": ["daily"],
        "start_date": None,
        "end_date": None,
        "timeslots": [timeslot],
        "repeat_type": "repeat",
        "name": name,
        "enabled": True,
    }
    schedule.update(extra)
    return schedule


def seed_storage(hass_storage, schedules, time_shutdown=None) -> None:
    """Seed the storage of the Scheduler integration."""
    data = {"schedules": schedules, "tags": []}
    if time_shutdown is not None:
        data["time_shutdown"] = time_shutdown
    hass_storage[STORAGE_KEY] = {"version": STORAGE_VERSION, "data": data}


async def async_setup_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and set up a config entry of the integration."""
    entry = MockConfigEntry(domain=const.DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def test_schedules_are_restored_from_storage(
    hass: HomeAssistant, hass_storage
) -> None:
    """Schedules in the storage are restored as entities on startup."""
    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    seed_storage(hass_storage, [make_stored_schedule("Stored schedule", slot)])
    calls = async_register_recorder(hass)

    await async_setup_entry(hass)

    entity_id = "switch.schedule_stored_schedule"
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["weekdays"] == ["daily"]
    assert state.attributes["timeslots"] == [slot]
    assert state.attributes["entities"] == ["light.my_lamp"]
    assert state.attributes["actions"] == [{"service": "test.record"}]

    trigger = dt_util.parse_datetime(state.attributes["next_trigger"])
    assert trigger is not None
    assert trigger.strftime("%H:%M") == slot

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    assert "record01" in coordinator.store.schedules
    assert len(calls) == 0


async def test_missed_timeslot_is_executed_on_startup(
    hass: HomeAssistant, hass_storage
) -> None:
    """A timeslot which started before the shutdown is executed on startup."""
    now = dt_util.as_local(dt_util.utcnow())
    start = (now - datetime.timedelta(minutes=10)).strftime("%H:%M")
    stop = (now + datetime.timedelta(minutes=10)).strftime("%H:%M")
    # Home Assistant was shut down after the timeslot started
    shutdown = (dt_util.utcnow() - datetime.timedelta(minutes=30)).isoformat()
    seed_storage(
        hass_storage,
        [make_stored_schedule("Missed schedule", start, stop)],
        time_shutdown=shutdown,
    )
    calls = async_register_recorder(hass)

    await async_setup_entry(hass)

    # the missed actions of the current timeslot are executed
    assert len(calls) == 1
    entity_id = "switch.schedule_missed_schedule"
    state = hass.states.get(entity_id)
    assert state is not None
    # the schedule is active in the timeslot, but not in a triggered state
    assert state.state == STATE_ON
    assert state.attributes["current_slot"] == 0


async def test_executed_timeslot_is_skipped_on_startup(
    hass: HomeAssistant, hass_storage
) -> None:
    """A timeslot which already ran before the shutdown is not repeated."""
    now = dt_util.as_local(dt_util.utcnow())
    start = (now - datetime.timedelta(minutes=10)).strftime("%H:%M")
    stop = (now + datetime.timedelta(minutes=10)).strftime("%H:%M")
    # Home Assistant was shut down after the timeslot already started
    shutdown = (dt_util.utcnow() - datetime.timedelta(minutes=5)).isoformat()
    seed_storage(
        hass_storage,
        [make_stored_schedule("Skipped schedule", start, stop)],
        time_shutdown=shutdown,
    )
    calls = async_register_recorder(hass)

    await async_setup_entry(hass)

    # the timeslot has been executed since the shutdown, no actions run
    assert len(calls) == 0
    entity_id = "switch.schedule_skipped_schedule"
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON


async def test_schedules_are_written_to_storage(
    hass: HomeAssistant, hass_storage, freezer
) -> None:
    """A schedule added through the service is written to the storage."""
    seed_storage(hass_storage, [])
    async_register_recorder(hass)
    await async_setup_entry(hass)

    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(hours=1)).strftime("%H:%M")
    await hass.services.async_call(
        const.DOMAIN,
        "add",
        {
            "name": "Saved schedule",
            "repeat_type": "repeat",
            "timeslots": [{"start": slot, "actions": [ACTION]}],
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # the storage is written after the save delay; the freezer advances
    # the mocked clock so the delayed write becomes due
    freezer.tick(11)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    stored = hass_storage[STORAGE_KEY]
    assert stored["version"] == STORAGE_VERSION
    schedules = stored["data"]["schedules"]
    assert len(schedules) == 1
    entry = schedules[0]
    assert entry["name"] == "Saved schedule"
    assert entry["weekdays"] == ["daily"]
    assert entry["start_date"] is None
    assert entry["end_date"] is None
    assert entry["repeat_type"] == "repeat"
    assert entry["enabled"] is True
    assert len(entry["timeslots"]) == 1
    timeslot = entry["timeslots"][0]
    assert timeslot["start"] == slot
    assert timeslot["conditions"] == []
    assert timeslot["track_conditions"] is False
    assert timeslot["actions"] == [
        {
            "service": "test.record",
            "entity_id": "light.my_lamp",
            "service_data": {},
        }
    ]
    # the shutdown time is cleared after it has been read on startup
    assert "time_shutdown" not in stored["data"]


async def test_reload_storage_replaces_schedules(
    hass: HomeAssistant, hass_storage, freezer
) -> None:
    """The reload_storage service replaces the schedules from the storage."""
    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    seed_storage(hass_storage, [make_stored_schedule("Kept schedule", slot)])
    async_register_recorder(hass)
    await async_setup_entry(hass)

    assert hass.states.get("switch.schedule_kept_schedule") is not None

    # a second schedule is added and written to the storage
    await hass.services.async_call(
        const.DOMAIN,
        "add",
        {
            "name": "Unsaved schedule",
            "repeat_type": "repeat",
            "timeslots": [
                {"start": slot, "actions": [ACTION]},
            ],
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.schedule_unsaved_schedule") is not None

    # the delayed save is flushed to the storage
    freezer.tick(11)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert len(hass_storage[STORAGE_KEY]["data"]["schedules"]) == 2

    # the storage is changed externally (for example restored from a
    # backup) and no longer contains the second schedule; the write
    # queue is empty, so the reload reads the changed storage
    hass_storage[STORAGE_KEY]["data"]["schedules"] = [
        make_stored_schedule("Kept schedule", slot)
    ]

    # reloading the storage replaces the schedules with the stored
    # content, the schedule which is no longer stored is removed
    await hass.services.async_call(
        const.DOMAIN, "reload_storage", {}, blocking=True
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert hass.states.get("switch.schedule_kept_schedule") is not None
    assert hass.states.get("switch.schedule_unsaved_schedule") is None
    assert len(hass.data[const.DOMAIN]["schedules"]) == 1
