"""Shared fixtures for the Scheduler tests."""
import datetime
import os

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.core import HomeAssistant

from custom_components.scheduler import const

try:
    from pytest_homeassistant.common import async_fire_time_changed
except ImportError:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed


@pytest.fixture
def hass_config_dir():
    """Serve the repository root as the Home Assistant config directory.

    The Scheduler integration is a custom integration living in
    custom_components/ at the repository root; the Home Assistant test
    instance needs its configuration directory to point there for the
    integration loader to discover it.
    """
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
async def scheduler_cleanup(hass: HomeAssistant):
    """Clean up the timers that the Scheduler integration leaves behind.

    pytest-homeassistant fails a test that leaves a pending timer.
    Setting up the Scheduler integration always arms a startup timer
    (10 seconds; its cancel handle is not kept, so it can only be
    consumed, not cancelled) and a daily workday poll timer, and every
    schedule arms a point in time timer. This fixture removes the
    remaining schedules, consumes the pending startup timer and
    cancels the workday trackers, so that any test that sets up the
    integration can finish cleanly. Tests that do not set up the
    integration are not affected.
    """
    yield
    data = hass.data.get(const.DOMAIN)
    if not data or "coordinator" not in data or "schedules" not in data:
        return
    coordinator = data["coordinator"]

    # remove the remaining schedules, which cancels their timers
    for schedule_id in list(data["schedules"]):
        coordinator.async_delete_schedule(schedule_id)
    await hass.async_block_till_done()

    # consume the pending startup timer of the coordinator
    async_fire_time_changed(
        hass, dt_util.utcnow() + datetime.timedelta(seconds=11)
    )
    await hass.async_block_till_done()

    # cancel the daily workday poll timer and the workday state tracker;
    # the references are cleared as well, because the coordinator cancels
    # the tracker again when the config entry is unloaded and the state
    # change listener cannot be cancelled twice
    if coordinator._workday_timer:
        coordinator._workday_timer()
        coordinator._workday_timer = None
    if coordinator._workday_tracker:
        coordinator._workday_tracker()
        coordinator._workday_tracker = None
    await hass.async_block_till_done()
