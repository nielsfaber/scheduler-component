"""Functional tests for conditions of the Scheduler integration.

Covers the conditions of a timeslot (docs/SPECIFICATION.md FR-7;
TODO.md item 6): the actions of a timeslot are executed when its
conditions pass, aborted when they fail, postponed when conditions are
tracked and become passing later, combined with the and/or
condition type, compared numerically for above/below matches, and
matched against the state of the entity (an attribute of a condition
is currently not taken into account).
"""

import datetime

import pytest

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from custom_components.scheduler import const

try:
    from pytest_homeassistant.common import async_fire_time_changed
except ImportError:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")

ACTION = {"service": "test.record", "entity_id": "light.my_lamp"}


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


async def async_fire(hass: HomeAssistant, when: datetime.datetime) -> None:
    """Advance the time of the test instance to the given moment."""
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()
    await hass.async_block_till_done()


async def async_create_test_schedule(
    hass: HomeAssistant, name: str, timeslots: list, **extra
):
    """Add a schedule and return its entity id and the recorded calls."""
    hass.states.async_set("light.my_lamp", "off")
    calls = []

    async def async_record(call):
        calls.append(call)

    hass.services.async_register("test", "record", async_record)

    data = {
        "name": name,
        "repeat_type": "repeat",
        "timeslots": timeslots,
    }
    data.update(extra)
    await hass.services.async_call(const.DOMAIN, "add", data, blocking=True)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    return "switch.schedule_{}".format(slugify(name)), calls


def next_trigger(hass: HomeAssistant, entity_id: str):
    """Return the moment for which the schedule timer is armed."""
    return dt_util.parse_datetime(
        hass.states.get(entity_id).attributes["next_trigger"]
    )


async def async_fire_slot(hass: HomeAssistant, entity_id: str) -> None:
    """Trigger the first timeslot of the schedule."""
    trigger = next_trigger(hass, entity_id)
    await async_fire(hass, trigger + datetime.timedelta(seconds=5))


async def test_passing_condition_executes_actions(hass: HomeAssistant) -> None:
    """Actions are executed when the condition of the timeslot passes."""
    await async_start_config_flow(hass)
    hass.states.async_set("binary_sensor.condition_sensor", "on")

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Condition schedule",
        [
            {
                "start": (dt_util.as_local(dt_util.utcnow())
                          + datetime.timedelta(minutes=2)).strftime("%H:%M"),
                "conditions": [
                    {
                        "entity_id": "binary_sensor.condition_sensor",
                        "value": "on",
                        "match_type": "is",
                    }
                ],
                "actions": [ACTION],
            }
        ],
    )

    await async_fire_slot(hass, entity_id)
    assert len(calls) == 1
    assert hass.states.get(entity_id).state == "triggered"


async def test_failing_condition_aborts_actions(hass: HomeAssistant) -> None:
    """Actions are aborted when the condition fails and is not tracked."""
    await async_start_config_flow(hass)
    hass.states.async_set("binary_sensor.condition_sensor", "on")

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Failing schedule",
        [
            {
                "start": (dt_util.as_local(dt_util.utcnow())
                          + datetime.timedelta(minutes=2)).strftime("%H:%M"),
                "conditions": [
                    {
                        "entity_id": "binary_sensor.condition_sensor",
                        "value": "off",
                        "match_type": "is",
                    }
                ],
                "actions": [ACTION],
            }
        ],
    )

    await async_fire_slot(hass, entity_id)
    assert len(calls) == 0


async def test_tracked_condition_executes_when_met(hass: HomeAssistant) -> None:
    """Tracked conditions postpone the actions until they are met."""
    await async_start_config_flow(hass)
    hass.states.async_set("binary_sensor.condition_sensor", "on")

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Tracking schedule",
        [
            {
                "start": (dt_util.as_local(dt_util.utcnow())
                          + datetime.timedelta(minutes=2)).strftime("%H:%M"),
                "conditions": [
                    {
                        "entity_id": "binary_sensor.condition_sensor",
                        "value": "off",
                        "match_type": "is",
                    }
                ],
                "track_conditions": True,
                "actions": [ACTION],
            }
        ],
    )

    # the condition fails at the start of the timeslot, the actions are postponed
    await async_fire_slot(hass, entity_id)
    assert len(calls) == 0

    # the condition becomes true, the actions are executed
    hass.states.async_set("binary_sensor.condition_sensor", "off")
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_condition_type_and_or(hass: HomeAssistant) -> None:
    """The condition type combines several conditions."""
    await async_start_config_flow(hass)
    hass.states.async_set("binary_sensor.first_sensor", "on")
    hass.states.async_set("binary_sensor.second_sensor", "off")

    conditions = [
        {
            "entity_id": "binary_sensor.first_sensor",
            "value": "on",
            "match_type": "is",
        },
        {
            "entity_id": "binary_sensor.second_sensor",
            "value": "on",
            "match_type": "is",
        },
    ]
    slot = (dt_util.as_local(dt_util.utcnow())
            + datetime.timedelta(minutes=2)).strftime("%H:%M")

    # with condition type and, all conditions must pass
    entity_id, calls = await async_create_test_schedule(
        hass,
        "And schedule",
        [
            {
                "start": slot,
                "conditions": conditions,
                "condition_type": "and",
                "actions": [ACTION],
            }
        ],
    )
    await async_fire_slot(hass, entity_id)
    assert len(calls) == 0

    # with condition type or, one passing condition is sufficient
    hass.states.async_set("binary_sensor.second_sensor", "on")
    await hass.async_block_till_done()
    entity_id, calls = await async_create_test_schedule(
        hass,
        "Or schedule",
        [
            {
                "start": slot,
                "conditions": conditions,
                "condition_type": "or",
                "actions": [ACTION],
            }
        ],
    )
    await async_fire_slot(hass, entity_id)
    assert len(calls) == 1


async def test_numeric_condition_matches(hass: HomeAssistant) -> None:
    """Above and below matches compare the state numerically."""
    await async_start_config_flow(hass)
    hass.states.async_set("sensor.temperature", "20")

    slot = (dt_util.as_local(dt_util.utcnow())
            + datetime.timedelta(minutes=2)).strftime("%H:%M")

    # 20 is below 25
    entity_id, calls = await async_create_test_schedule(
        hass,
        "Below schedule",
        [
            {
                "start": slot,
                "conditions": [
                    {
                        "entity_id": "sensor.temperature",
                        "value": "25",
                        "match_type": "below",
                    }
                ],
                "actions": [ACTION],
            }
        ],
    )
    await async_fire_slot(hass, entity_id)
    assert len(calls) == 1

    # 20 is not above 25
    entity_id, calls = await async_create_test_schedule(
        hass,
        "Above schedule",
        [
            {
                "start": slot,
                "conditions": [
                    {
                        "entity_id": "sensor.temperature",
                        "value": "25",
                        "match_type": "above",
                    }
                ],
                "actions": [ACTION],
            }
        ],
    )
    await async_fire_slot(hass, entity_id)
    assert len(calls) == 0


async def test_condition_matches_state_not_attribute(hass: HomeAssistant) -> None:
    """A condition is matched against the state, not the attribute.

    The attribute field of a condition is stored, but the evaluation
    of the condition only reads the state of the entity. This test
    documents the current behaviour.
    """
    await async_start_config_flow(hass)
    # the state of the entity does not satisfy the condition,
    # the attribute does
    hass.states.async_set(
        "sensor.temperature", "15", {"current_temperature": "20"}
    )

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Attribute schedule",
        [
            {
                "start": (dt_util.as_local(dt_util.utcnow())
                          + datetime.timedelta(minutes=2)).strftime("%H:%M"),
                "conditions": [
                    {
                        "entity_id": "sensor.temperature",
                        "attribute": "current_temperature",
                        "value": "20",
                        "match_type": "is",
                    }
                ],
                "actions": [ACTION],
            }
        ],
    )

    await async_fire_slot(hass, entity_id)
    # the condition is evaluated against the state (15), so it fails
    assert len(calls) == 0


async def test_run_action_skips_conditions(hass: HomeAssistant) -> None:
    """run_action with skip_conditions bypasses the condition validation."""
    await async_start_config_flow(hass)
    hass.states.async_set("binary_sensor.condition_sensor", "on")

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Skip schedule",
        [
            {
                "start": (dt_util.as_local(dt_util.utcnow())
                          + datetime.timedelta(minutes=2)).strftime("%H:%M"),
                "conditions": [
                    {
                        "entity_id": "binary_sensor.condition_sensor",
                        "value": "off",
                        "match_type": "is",
                    }
                ],
                "actions": [ACTION],
            }
        ],
    )

    # the condition fails, but skip_conditions bypasses the validation
    await hass.services.async_call(
        const.DOMAIN,
        "run_action",
        {"entity_id": entity_id, "skip_conditions": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_unavailable_target_waits_and_executes(hass: HomeAssistant) -> None:
    """Actions on an unavailable target wait and run once it is available."""
    await async_start_config_flow(hass)

    entity_id, calls = await async_create_test_schedule(
        hass,
        "Unavailable schedule",
        [
            {
                "start": (dt_util.as_local(dt_util.utcnow())
                          + datetime.timedelta(minutes=2)).strftime("%H:%M"),
                "actions": [ACTION],
            }
        ],
    )

    # the target entity of the action becomes unavailable before the
    # timeslot starts
    hass.states.async_set("light.my_lamp", "unavailable")

    # the timeslot starts, but the target is unavailable
    await async_fire_slot(hass, entity_id)
    assert len(calls) == 0

    # the target becomes available, the actions are executed
    hass.states.async_set("light.my_lamp", "on")
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert len(calls) == 1
