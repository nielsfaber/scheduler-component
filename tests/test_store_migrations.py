"""Functional tests for storage migrations of the Scheduler integration.

Covers the migration of old storage data and config entries
(docs/SPECIFICATION.md FR-11; TODO.md item 9): storage written by
version 1 of the integration is migrated by adding the start and end
date, storage written by version 2 is migrated by equalizing the
conditions of the timeslots, and a config entry of version 1 is
migrated to version 2 on setup.
"""

import datetime

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.scheduler import const
from custom_components.scheduler.store import STORAGE_KEY

try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")


def stored_slot(start: str) -> dict:
    """Create a timeslot in the storage format."""
    return {
        "start": start,
        "stop": None,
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


def stored_condition(entity_id: str) -> dict:
    """Create a condition in the storage format."""
    return {
        "entity_id": entity_id,
        "attribute": None,
        "value": "on",
        "match_type": "is",
    }


def make_stored_schedule(name: str, timeslots: list, schedule_id: str = "record01") -> dict:
    """Create a schedule entry in the storage format."""
    return {
        "schedule_id": schedule_id,
        "weekdays": ["daily"],
        "timeslots": timeslots,
        "repeat_type": "repeat",
        "name": name,
        "enabled": True,
    }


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


async def test_storage_version_1_is_migrated(hass: HomeAssistant, hass_storage) -> None:
    """Storage of version 1 is migrated by adding the date restrictions."""
    now = dt_util.as_local(dt_util.utcnow())
    slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    # entries of version 1 have no start_date and end_date keys
    schedule = make_stored_schedule("Migrated schedule", [stored_slot(slot)])
    hass_storage[STORAGE_KEY] = {"version": 1, "data": {"schedules": [schedule]}}

    await async_setup_entry(hass)

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    entry = coordinator.store.schedules["record01"]
    assert entry.start_date is None
    assert entry.end_date is None

    # the schedule is restored as an entity
    state = hass.states.get("switch.schedule_migrated_schedule")
    assert state is not None
    assert state.attributes["timeslots"] == [slot]


async def test_storage_version_2_equalizes_conditions(
    hass: HomeAssistant, hass_storage
) -> None:
    """Storage of version 2 is migrated by sharing the conditions."""
    now = dt_util.as_local(dt_util.utcnow())
    first_slot = (now + datetime.timedelta(minutes=2)).strftime("%H:%M")
    second_slot = (now + datetime.timedelta(hours=1)).strftime("%H:%M")

    condition = stored_condition("binary_sensor.condition_sensor")
    schedule = make_stored_schedule(
        "Equalized schedule",
        [
            {**stored_slot(first_slot), "conditions": [condition]},
            {**stored_slot(second_slot), "conditions": []},
        ],
    )
    schedule["start_date"] = None
    schedule["end_date"] = None
    hass_storage[STORAGE_KEY] = {"version": 2, "data": {"schedules": [schedule]}}

    await async_setup_entry(hass)

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    entry = coordinator.store.schedules["record01"]
    assert len(entry.timeslots) == 2
    # the conditions of the first timeslot are copied to the other timeslots
    assert entry.timeslots[0].conditions[0].entity_id == "binary_sensor.condition_sensor"
    assert entry.timeslots[1].conditions[0].entity_id == "binary_sensor.condition_sensor"


async def test_config_entry_version_1_is_migrated(hass: HomeAssistant) -> None:
    """A config entry of version 1 is migrated to version 2."""
    entry = MockConfigEntry(domain=const.DOMAIN, version=1)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert entry.version == 2
    assert entry.state is ConfigEntryState.LOADED
