"""Tests for the response of adding a schedule."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.scheduler import const

SCHEDULE = {
    "name": "Morning",
    "repeat_type": "repeat",
    "timeslots": [
        {
            "start": "07:00",
            "actions": [{"service": "light.turn_on", "entity_id": "light.kitchen"}],
        }
    ],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load the scheduler from custom_components."""
    yield


@pytest.fixture
async def setup_scheduler(hass: HomeAssistant):
    """Set up the scheduler integration."""
    entry = MockConfigEntry(domain=const.DOMAIN, version=2, unique_id="abc")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_add_returns_ids(
    hass: HomeAssistant, setup_scheduler, entity_registry: er.EntityRegistry
):
    """scheduler.add returns the schedule ID and the final entity ID."""
    first = await hass.services.async_call(
        const.DOMAIN,
        const.SERVICE_ADD,
        dict(SCHEDULE),
        blocking=True,
        return_response=True,
    )
    second = await hass.services.async_call(
        const.DOMAIN,
        const.SERVICE_ADD,
        dict(SCHEDULE),
        blocking=True,
        return_response=True,
    )

    assert first["entity_id"] == "switch.schedule_morning"
    # a duplicate name gets a suffixed entity ID from Home Assistant
    assert second["entity_id"] == "switch.schedule_morning_2"
    assert first["schedule_id"] != second["schedule_id"]
    for response in (first, second):
        assert hass.states.get(response["entity_id"]) is not None
        assert (
            entity_registry.async_get_entity_id(
                "switch", const.DOMAIN, response["schedule_id"]
            )
            == response["entity_id"]
        )


async def test_add_without_response(hass: HomeAssistant, setup_scheduler):
    """Callers that don't ask for a response keep working."""
    result = await hass.services.async_call(
        const.DOMAIN, const.SERVICE_ADD, dict(SCHEDULE), blocking=True
    )
    await hass.async_block_till_done()

    assert result is None
    assert hass.states.get("switch.schedule_morning") is not None


async def test_rest_add_returns_schedule_id(
    hass: HomeAssistant, setup_scheduler, hass_client
):
    """POST /api/scheduler/add returns the new schedule ID."""
    client = await hass_client()
    resp = await client.post("/api/scheduler/add", json=SCHEDULE)
    assert resp.status == 200
    data = await resp.json()
    await hass.async_block_till_done()

    assert data["success"] is True
    assert data["schedule_id"] in hass.data[const.DOMAIN]["schedules"]
