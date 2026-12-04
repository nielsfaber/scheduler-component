"""Functional tests for entity id changes of the Scheduler integration.

Covers the handling of renamed entities (docs/SPECIFICATION.md FR-11;
TODO.md item 11): when an entity which is the target of an action or a
condition of a schedule is renamed in the entity registry, the
schedule is updated to target the new entity id.
"""

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.scheduler import const

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    from homeassistant.config_entries import SOURCE_USER

    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


async def async_create_test_schedule(hass: HomeAssistant, name: str, timeslots: list):
    """Add a schedule and return its schedule id."""
    data = {
        "name": name,
        "repeat_type": "repeat",
        "timeslots": timeslots,
    }
    await hass.services.async_call(const.DOMAIN, "add", data, blocking=True)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    coordinator = hass.data[const.DOMAIN]["coordinator"]
    return next(iter(coordinator.store.schedules))


async def test_renamed_action_entity_is_updated(hass: HomeAssistant) -> None:
    """Renaming an action target updates the schedule."""
    await async_start_config_flow(hass)

    # the registry entry must be created while no state machine entry
    # uses the same entity id, otherwise the suggested object id is
    # not applied
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "light", "test", "lamp-1", suggested_object_id="my_lamp"
    )
    assert entry.entity_id == "light.my_lamp"
    hass.states.async_set("light.my_lamp", "off")

    schedule_id = await async_create_test_schedule(
        hass,
        "Action schedule",
        [
            {
                "start": "12:00",
                "actions": [{"service": "test.record", "entity_id": "light.my_lamp"}],
            }
        ],
    )

    # renaming the entity in the registry fires an event which the
    # coordinator handles
    registry.async_update_entity(entry.entity_id, new_entity_id="light.renamed_lamp")
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    # the schedule targets the new entity id
    coordinator = hass.data[const.DOMAIN]["coordinator"]
    stored = coordinator.store.schedules[schedule_id]
    assert stored.timeslots[0].actions[0].entity_id == "light.renamed_lamp"

    state = hass.states.get("switch.schedule_action_schedule")
    assert state is not None
    assert state.attributes["entities"] == ["light.renamed_lamp"]


async def test_renamed_condition_entity_is_updated(hass: HomeAssistant) -> None:
    """Renaming a condition target updates the schedule."""
    await async_start_config_flow(hass)

    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "binary_sensor",
        "test",
        "condition-1",
        suggested_object_id="condition_sensor",
    )
    assert entry.entity_id == "binary_sensor.condition_sensor"
    hass.states.async_set("binary_sensor.condition_sensor", "on")
    hass.states.async_set("light.my_lamp", "off")

    schedule_id = await async_create_test_schedule(
        hass,
        "Condition schedule",
        [
            {
                "start": "12:00",
                "conditions": [
                    {
                        "entity_id": "binary_sensor.condition_sensor",
                        "value": "on",
                        "match_type": "is",
                    }
                ],
                "actions": [{"service": "test.record", "entity_id": "light.my_lamp"}],
            }
        ],
    )

    registry.async_update_entity(
        entry.entity_id, new_entity_id="binary_sensor.renamed_condition"
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    stored = coordinator.store.schedules[schedule_id]
    assert (
        stored.timeslots[0].conditions[0].entity_id
        == "binary_sensor.renamed_condition"
    )
    # the action is untouched
    assert stored.timeslots[0].actions[0].entity_id == "light.my_lamp"
