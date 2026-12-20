"""The admin-only option for adding, editing, copying and removing schedules.

Off by default, so non-admin users can manage schedules. When it is on, a
non-admin user cannot create a schedule that runs actions they are otherwise
kept from.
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

VIEWS = [SchedulesAddView, SchedulesEditView, SchedulesRemoveView]


def _request(hass, user):
    request = MagicMock()
    request.app = {"hass": hass}
    request.__getitem__.side_effect = {"hass_user": user}.__getitem__
    return request


@pytest.mark.parametrize("view", VIEWS)
async def test_views_reject_non_admin_when_admin_only(view, hass, hass_read_only_user):
    """With the option on, the HTTP views refuse non-admin users."""
    hass.data[const.DOMAIN] = {const.CONF_ADMIN_ONLY: True}

    with pytest.raises(Unauthorized):
        await view().post(_request(hass, hass_read_only_user))


@pytest.mark.parametrize("view", VIEWS)
async def test_views_allow_non_admin_by_default(view, hass, hass_read_only_user):
    """With the option off, the admin check lets non-admin users through."""
    hass.data[const.DOMAIN] = {const.CONF_ADMIN_ONLY: False}
    request = _request(hass, hass_read_only_user)
    # Past the admin check, the data validator reads the body: reaching it
    # shows the user was let through.
    request.json.side_effect = RuntimeError("reached validator")

    with pytest.raises(RuntimeError, match="reached validator"):
        await view().post(request)


async def _setup(hass, options):
    entry = MockConfigEntry(domain=const.DOMAIN, options=options)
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
    return coordinator


async def _add(hass, user):
    await hass.services.async_call(
        const.DOMAIN,
        const.SERVICE_ADD,
        SCHEDULE,
        blocking=True,
        context=Context(user_id=user.id),
    )


async def test_add_service_allows_non_admin_by_default(hass, hass_read_only_user):
    """Without the option, scheduler.add works for non-admin users."""
    coordinator = await _setup(hass, {})

    await _add(hass, hass_read_only_user)
    coordinator.async_create_schedule.assert_called_once()


async def test_services_require_admin_when_admin_only(
    hass, hass_admin_user, hass_read_only_user
):
    """With the option on, the change services refuse non-admin users."""
    coordinator = await _setup(hass, {const.CONF_ADMIN_ONLY: True})

    for service, data in (
        (const.SERVICE_ADD, SCHEDULE),
        (const.SERVICE_EDIT, {"entity_id": "switch.schedule_x", **SCHEDULE}),
        (const.SERVICE_REMOVE, {"entity_id": "switch.schedule_x"}),
        (const.SERVICE_COPY, {"entity_id": "switch.schedule_x"}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                const.DOMAIN,
                service,
                data,
                blocking=True,
                context=Context(user_id=hass_read_only_user.id),
            )
    coordinator.async_create_schedule.assert_not_called()

    await _add(hass, hass_admin_user)
    coordinator.async_create_schedule.assert_called_once()
