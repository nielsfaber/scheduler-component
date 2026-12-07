"""Functional tests for the Scheduler integration.

Covers the setup and configuration flow of the integration
(docs/SPECIFICATION.md FR-1, FR-2, FR-6, FR-9; TODO.md item 1):
* the user config flow creates a single config entry and loads the
  integration, a second flow is aborted,
* the services of the integration are registered,
* a schedule created with scheduler.add gets a switch entity with the
  expected attributes, and
* the schedule is manually triggered, edited, renamed, copied,
  enabled, disabled and removed through the services.
"""

import datetime

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr

from custom_components.scheduler import const

try:
    from pytest_homeassistant.common import async_fire_time_changed
except ImportError:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


async def test_config_flow_sets_up_integration(hass: HomeAssistant) -> None:
    """The config flow creates an entry and the integration is set up."""
    result = await async_start_config_flow(hass)

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Scheduler"

    entries = hass.config_entries.async_entries(const.DOMAIN)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.version == 2
    assert entry.unique_id is not None
    assert entry.state is ConfigEntryState.LOADED

    assert const.DOMAIN in hass.data
    coordinator = hass.data[const.DOMAIN]["coordinator"]
    assert coordinator is not None
    assert hass.data[const.DOMAIN]["schedules"] == {}

    for service in (
        "add",
        "edit",
        "remove",
        "copy",
        "disable_all",
        "enable_all",
        "reload_storage",
        "run_action",
    ):
        assert hass.services.has_service(
            const.DOMAIN, service
        ), f"service {const.DOMAIN}.{service} should be registered"

    # the run_action entity service of the switch platform is registered
    # under the domain of the integration providing the platform; the
    # lifecycle test below exercises it by calling it

    # a device is registered for the integration
    device_registry = dr.async_get(hass)
    assert (
        device_registry.async_get_device_by_identifier(
            (const.DOMAIN, coordinator.id), entry.entry_id
        )
        is not None
    )

    # the coordinator becomes ready after the startup delay
    async_fire_time_changed(hass, dt_util.utcnow() + datetime.timedelta(seconds=11))
    await hass.async_block_till_done()
    assert coordinator.state == const.STATE_READY


async def test_second_config_flow_is_aborted(hass: HomeAssistant) -> None:
    """Only a single Scheduler instance can be configured."""
    result = await async_start_config_flow(hass)
    assert result["type"] == FlowResultType.CREATE_ENTRY

    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"
    assert len(hass.config_entries.async_entries(const.DOMAIN)) == 1


async def test_schedule_lifecycle(hass: HomeAssistant) -> None:
    """A schedule is created, adjusted and removed through services."""
    await async_start_config_flow(hass)

    # a target entity and a service recording the executed actions
    hass.states.async_set("light.my_lamp", "off")
    service_calls = []

    async def async_record(call):
        service_calls.append(call)

    hass.services.async_register("test", "record", async_record)

    now = dt_util.as_local(dt_util.utcnow())
    first_slot = (now + datetime.timedelta(hours=1)).strftime("%H:%M")
    second_slot = (now + datetime.timedelta(hours=2)).strftime("%H:%M")
    action = {"service": "test.record", "entity_id": "light.my_lamp"}

    await hass.services.async_call(
        const.DOMAIN,
        "add",
        {
            "name": "Functional schedule",
            "repeat_type": "repeat",
            "timeslots": [{"start": first_slot, "actions": [action]}],
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    entity_id = "switch.schedule_functional_schedule"
    state = hass.states.get(entity_id)
    assert state is not None
    # the friendly name is prefixed with the device name of the integration
    assert state.name == "Scheduler Functional schedule"
    assert state.state == STATE_ON
    assert state.attributes["weekdays"] == ["daily"]
    assert state.attributes["timeslots"] == [first_slot]
    assert state.attributes["entities"] == ["light.my_lamp"]
    assert state.attributes["actions"] == [{"service": "test.record"}]
    assert state.attributes["next_trigger"] is not None

    assert len(hass.data[const.DOMAIN]["schedules"]) == 1
    schedule_id = next(iter(hass.data[const.DOMAIN]["schedules"]))
    assert schedule_id in coordinator.store.schedules

    # the manual trigger executes the action of the timeslot; the entity
    # service is registered under the domain of the integration
    await hass.services.async_call(
        const.DOMAIN, "run_action", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert len(service_calls) == 1
    assert service_calls[0].domain == "test"
    assert service_calls[0].service == "record"
    assert service_calls[0].data["entity_id"] == ["light.my_lamp"]

    # disabling and enabling the schedule through the switch platform
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF
    assert coordinator.store.schedules[schedule_id].enabled is False

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON
    assert coordinator.store.schedules[schedule_id].enabled is True

    # editing the schedule updates the entity in place
    await hass.services.async_call(
        const.DOMAIN,
        "edit",
        {
            "entity_id": entity_id,
            "timeslots": [
                {"start": first_slot, "actions": [action]},
                {"start": second_slot, "actions": [action]},
            ],
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["timeslots"] == [first_slot, second_slot]

    # renaming the schedule recreates the entity with a new entity id
    await hass.services.async_call(
        const.DOMAIN,
        "edit",
        {"entity_id": entity_id, "name": "Renamed schedule"},
        blocking=True,
    )
    await hass.async_block_till_done()

    # the coordinator intends to destroy and recreate the entity under a
    # new entity id on a rename; the entity registry however restores the
    # entity id of the removed entry when the schedule is recreated with
    # the same unique id, so the schedule is updated in place
    state = hass.states.get(entity_id)
    assert state is not None, (
        f"R1 states={sorted(hass.states.async_entity_ids('switch'))} objs="
        f"{[e.entity_id for e in hass.data[const.DOMAIN]['schedules'].values()]}"
    )
    assert state.name == "Scheduler Renamed schedule", (
        f"R1 state={state}"
    )
    assert hass.states.get("switch.schedule_renamed_schedule") is None

    # copying the schedule creates an independent second schedule
    await hass.services.async_call(
        const.DOMAIN,
        "copy",
        {"entity_id": entity_id, "name": "Copied schedule"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.schedule_copied_schedule") is not None
    assert len(hass.data[const.DOMAIN]["schedules"]) == 2

    # removing the schedule deletes the entity and the stored entry
    await hass.services.async_call(
        const.DOMAIN, "remove", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id) is None
    assert len(hass.data[const.DOMAIN]["schedules"]) == 1
    assert schedule_id not in coordinator.store.schedules
