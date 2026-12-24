"""Tests for a timeslot that already ran, when its entity is created again."""

from custom_components.scheduler import const
from custom_components.scheduler.actions import ActionHandler
from custom_components.scheduler.store import RUN_STORAGE_KEY, async_get_run_registry
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.const import ATTR_ENTITY_ID, ATTR_NAME, ATTR_SERVICE_DATA, CONF_ACTION
import homeassistant.util.dt as dt_util

SCHEDULE_ID = "a1b2c3"
LIGHT = "light.salon"
START_TODAY = "2027-01-15T08:00:00+01:00"
START_YESTERDAY = "2027-01-14T08:00:00+01:00"
RAN = {"slot": 0, "start": START_TODAY, "queues": [LIGHT]}


@pytest.mark.parametrize(
    ("runs", "time_shutdown", "expected_calls"),
    [
        pytest.param(None, None, 1, id="nothing-known-runs"),
        pytest.param(
            None, "2027-01-15T08:30:00+00:00", 0, id="nothing-recorded-shut-down-after-start"
        ),
        pytest.param(
            None, "2027-01-15T06:30:00+00:00", 1, id="nothing-recorded-shut-down-before-start"
        ),
        pytest.param(RAN, None, 0, id="this-instance-ran"),
        pytest.param(
            {**RAN, "start": "2027-01-15T08:00:40+01:00"}, None, 0, id="this-instance-ran-sun-moved"
        ),
        pytest.param({**RAN, "start": START_YESTERDAY}, None, 1, id="yesterday-ran"),
        pytest.param({**RAN, "slot": 1}, None, 1, id="another-slot-ran"),
        pytest.param({**RAN, "queues": ["light.otra"]}, None, 1, id="another-queue-ran"),
        pytest.param(
            {**RAN, "start": START_YESTERDAY},
            "2027-01-15T08:30:00+00:00",
            1,
            id="yesterday-ran-shutdown-ignored",
        ),
    ],
)
async def test_start_up_runs_the_current_slot_only_if_it_has_not_run(
    hass, freezer, hass_storage, calls, runs, time_shutdown, expected_calls
):
    """A start-up after a power cut runs the slot instance only when it has not run."""
    if runs is not None:
        hass_storage[RUN_STORAGE_KEY] = _stored(RUN_STORAGE_KEY, {"runs": {SCHEDULE_ID: runs}})
    await _setup(hass, freezer, hass_storage, "2027-01-15 10:00:00", time_shutdown)

    assert len(calls) == expected_calls


async def test_a_slot_that_ran_is_not_run_again_on_a_reload(hass, freezer, hass_storage, calls):
    """A slot reached while running is stored, and a reload does not run it again."""
    entry = await _setup(hass, freezer, hass_storage, "2027-01-15 07:59:30")
    assert calls == []

    freezer.move_to(_local("2027-01-15 08:00:00"))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert hass_storage[RUN_STORAGE_KEY]["data"] == {
        "runs": {SCHEDULE_ID: {"slot": 0, "start": START_TODAY, "queues": [LIGHT]}}
    }

    freezer.move_to(_local("2027-01-15 08:05:00"))
    async_fire_time_changed(hass)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert len(calls) == 1


async def test_a_queue_waiting_on_an_unavailable_entity_runs_after_a_reload(
    hass, freezer, hass_storage, calls
):
    """A queue that never started is not stored, so it runs once its entity is back."""
    hass.states.async_set(LIGHT, "unavailable")
    entry = await _setup(hass, freezer, hass_storage, "2027-01-15 10:00:00")
    assert calls == []
    assert RUN_STORAGE_KEY not in hass_storage

    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set(LIGHT, "off")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert len(calls) == 1


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param([{const.ATTR_WEEKDAYS: ["daily"]}], id="edit"),
        pytest.param([{const.ATTR_ENABLED: False}, {const.ATTR_ENABLED: True}], id="turn-on"),
    ],
)
async def test_an_edit_or_turn_on_runs_the_current_slot_at_once(
    hass, freezer, hass_storage, calls, changes
):
    """An edit or a turn-on runs the current slot, as before, even when it already ran."""
    await _setup(hass, freezer, hass_storage, "2027-01-15 10:00:00")
    assert len(calls) == 1

    for change in changes:
        hass.data[const.DOMAIN]["coordinator"].async_edit_schedule(SCHEDULE_ID, change)
        await hass.async_block_till_done()

    assert len(calls) == 2


async def test_a_deleted_schedule_forgets_its_run(hass, freezer, hass_storage, calls):
    """Deleting a schedule drops what it ran."""
    await _setup(hass, freezer, hass_storage, "2027-01-15 10:00:00")
    runs = await async_get_run_registry(hass)
    assert SCHEDULE_ID in runs.runs

    hass.data[const.DOMAIN]["coordinator"].async_delete_schedule(SCHEDULE_ID)
    await hass.async_block_till_done()

    assert runs.runs == {}


async def test_queues_that_ran_are_skipped_and_the_rest_recorded_before_running(hass):
    """Only the queues not in ran execute, each stored before its first action."""
    order = []

    async def record_service(call):
        order.append(("call", call.data[ATTR_ENTITY_ID]))

    async def on_run(queue):
        order.append(("ran", queue))

    hass.services.async_register("test", "turn_on", record_service)
    for entity in ("light.a", "light.b"):
        hass.states.async_set(entity, "off")

    handler = ActionHandler(hass, SCHEDULE_ID)
    await handler.async_queue_actions(
        _timeslot(["light.a", "light.b"]),
        "Luces",
        "switch.schedule_luces",
        ran=["light.a"],
        on_run=on_run,
    )
    await hass.async_block_till_done()

    assert order == [("ran", "light.b"), ("call", ["light.b"])]


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def expected_lingering_timers():
    # the coordinator turns ready 10 seconds after start-up
    return True


@pytest.fixture
def calls(hass):
    calls = []

    async def record_service(call):
        calls.append(call)

    hass.services.async_register("test", "turn_on", record_service)
    hass.states.async_set(LIGHT, "off")
    return calls


async def _setup(hass, freezer, hass_storage, now, time_shutdown=None):
    await hass.config.async_update(time_zone="Europe/Madrid")
    freezer.move_to(_local(now))
    data = {"schedules": [_schedule()], "tags": []}
    if time_shutdown:
        data["time_shutdown"] = time_shutdown
    hass_storage["scheduler.storage"] = _stored("scheduler.storage", data, version=3)
    entry = MockConfigEntry(domain=const.DOMAIN, unique_id="scheduler", version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _local(now):
    return dt_util.parse_datetime(now).replace(tzinfo=dt_util.get_default_time_zone())


def _stored(key, data, version=1):
    return {"version": version, "minor_version": 1, "key": key, "data": data}


def _schedule():
    slot = {
        const.ATTR_START: "08:00:00",
        const.ATTR_STOP: "23:00:00",
        "conditions": [],
        const.ATTR_CONDITION_TYPE: const.CONDITION_TYPE_AND,
        const.ATTR_TRACK_CONDITIONS: False,
        const.ATTR_ACTIONS: [{"service": "test.turn_on", ATTR_ENTITY_ID: LIGHT, ATTR_SERVICE_DATA: {}}],
    }
    return {
        const.ATTR_SCHEDULE_ID: SCHEDULE_ID,
        const.ATTR_WEEKDAYS: ["daily"],
        const.ATTR_START_DATE: None,
        const.ATTR_END_DATE: None,
        const.ATTR_TIMESLOTS: [slot],
        const.ATTR_REPEAT_TYPE: const.REPEAT_TYPE_REPEAT,
        ATTR_NAME: "Luz",
        const.ATTR_ENABLED: True,
    }


def _timeslot(entities):
    return {
        const.ATTR_START: "08:00",
        "conditions": [],
        const.ATTR_CONDITION_TYPE: const.CONDITION_TYPE_AND,
        const.ATTR_TRACK_CONDITIONS: False,
        const.ATTR_ACTIONS: [
            {CONF_ACTION: "test.turn_on", ATTR_ENTITY_ID: entity, ATTR_SERVICE_DATA: {}}
            for entity in entities
        ],
    }
