"""Only admin users may add, edit, copy or remove schedules.

A schedule can run any action on any entity, so letting a non-admin user
create one would let them run actions they are otherwise kept from.
"""

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scheduler import async_setup_entry, const
from custom_components.scheduler.websockets import (
    SchedulesAddView,
    SchedulesEditView,
    SchedulesRemoveView,
)

SCHEDULE = {
    "weekdays": ["daily"],
    "timeslots": [
        {"start": "08:00", "actions": [{"service": "light.turn_on"}]}
    ],
    "repeat_type": "repeat",
}


@pytest.mark.parametrize(
    "view", [SchedulesAddView, SchedulesEditView, SchedulesRemoveView]
)
async def test_views_reject_non_admin(view, hass_read_only_user):
    """The HTTP views refuse non-admin users before touching any data."""
    request = MagicMock()
    request.__getitem__.side_effect = {"hass_user": hass_read_only_user}.__getitem__

    with pytest.raises(Unauthorized):
        await view().post(request)


async def test_add_service_requires_admin(
    hass, hass_admin_user, hass_read_only_user
):
    """scheduler.add refuses non-admin users but still works for admins."""
    entry = MockConfigEntry(domain=const.DOMAIN)
    entry.add_to_hass(hass)
    coordinator = MagicMock(id="scheduler")
    with patch(
        "custom_components.scheduler.SchedulerCoordinator",
        return_value=coordinator,
    ), patch(
        "custom_components.scheduler.async_get_registry"
    ), patch(
        "custom_components.scheduler.async_register_websockets"
    ), patch.object(
        hass.config_entries, "async_forward_entry_setups"
    ):
        assert await async_setup_entry(hass, entry)

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            const.DOMAIN,
            const.SERVICE_ADD,
            SCHEDULE,
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    coordinator.async_create_schedule.assert_not_called()

    await hass.services.async_call(
        const.DOMAIN,
        const.SERVICE_ADD,
        SCHEDULE,
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    coordinator.async_create_schedule.assert_called_once()
