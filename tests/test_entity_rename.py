"""Regression tests for re-adding a schedule entity after an entity_id rename.

Home Assistant renames an entity_id by removing the entity and adding the very
same instance again, so ``__init__`` is not called a second time. The
dispatcher listeners must therefore be (re)connected when the entity is added
to hass; otherwise a renamed schedule silently stops reacting to timer and
item updates until the integration is reloaded.

Home Assistant 2026.12 deprecates this re-add path for custom integrations
(removal in 2027.11, after which the entity_id is changed in place via
``async_entity_id_changed``); connecting the listeners on add stays harmless.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.scheduler import const
from custom_components.scheduler.switch import ScheduleEntity

SCHEDULE_ID = "abc123"


@pytest.fixture
def entity(hass):
    """Return a schedule entity with its store and handlers mocked out."""
    coordinator = SimpleNamespace(async_get_tags_for_schedule=lambda _id: [])
    store = SimpleNamespace(async_get_schedule=lambda _id: {})
    timer_handler = MagicMock(async_unload=AsyncMock())
    action_handler = MagicMock(async_empty_queue=AsyncMock())

    with patch(
        "custom_components.scheduler.switch.async_get_registry",
        AsyncMock(return_value=store),
    ), patch(
        "custom_components.scheduler.switch.TimerHandler",
        return_value=timer_handler,
    ), patch(
        "custom_components.scheduler.switch.ActionHandler",
        return_value=action_handler,
    ), patch.object(
        ScheduleEntity, "async_item_updated", AsyncMock()
    ), patch.object(
        ScheduleEntity, "async_timer_updated", AsyncMock()
    ), patch.object(
        ScheduleEntity, "async_timer_finished", AsyncMock()
    ):
        yield ScheduleEntity(
            coordinator, hass, SCHEDULE_ID, "switch.schedule_abc123"
        )


async def _dispatch_all(hass):
    """Send the three events the entity is expected to listen to."""
    async_dispatcher_send(hass, const.EVENT_ITEM_UPDATED, SCHEDULE_ID)
    async_dispatcher_send(hass, const.EVENT_TIMER_UPDATED, SCHEDULE_ID)
    async_dispatcher_send(hass, const.EVENT_TIMER_FINISHED, SCHEDULE_ID)
    await hass.async_block_till_done()


async def test_listens_after_being_added(hass, entity):
    """A freshly added entity reacts to dispatcher events."""
    await entity.async_added_to_hass()

    await _dispatch_all(hass)

    entity.async_item_updated.assert_awaited_once_with(SCHEDULE_ID)
    entity.async_timer_updated.assert_awaited_once_with(SCHEDULE_ID)
    entity.async_timer_finished.assert_awaited_once_with(SCHEDULE_ID)

    await entity.async_will_remove_from_hass()


async def test_listens_after_readd_on_entity_id_change(hass, entity):
    """The same instance must keep listening after remove + add (rename)."""
    await entity.async_added_to_hass()
    await entity.async_will_remove_from_hass()
    await entity.async_added_to_hass()

    await _dispatch_all(hass)

    entity.async_item_updated.assert_awaited_once_with(SCHEDULE_ID)
    entity.async_timer_updated.assert_awaited_once_with(SCHEDULE_ID)
    entity.async_timer_finished.assert_awaited_once_with(SCHEDULE_ID)

    await entity.async_will_remove_from_hass()


async def test_stops_listening_after_removal(hass, entity):
    """A removed entity must not receive dispatcher events."""
    await entity.async_added_to_hass()
    await entity.async_will_remove_from_hass()

    await _dispatch_all(hass)

    entity.async_item_updated.assert_not_awaited()
    entity.async_timer_updated.assert_not_awaited()
    entity.async_timer_finished.assert_not_awaited()
