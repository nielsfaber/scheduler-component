"""Tests for the service data schemas of the Scheduler integration.

Covers the schema validation of the scheduler.add, scheduler.edit,
scheduler.remove and scheduler.copy services
(docs/SPECIFICATION.md FR-9, NFR-5; TODO.md item 2), including two
discrepancies between the documented service data and the implemented
schemas, which are pinned here as implemented:

* scheduler.add requires repeat_type while the README documents a
  default value for it,
* scheduler.edit defaults start_date and end_date to None, so an edit
  that omits them clears any stored dates, while the README states
  that omitted values are kept.
"""

import datetime

import pytest
import voluptuous as vol

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant

from custom_components.scheduler import const

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")

VALID_ADD = {
    "repeat_type": "repeat",
    "timeslots": [
        {
            "start": "12:00",
            "actions": [{"service": "light.turn_on", "entity_id": "light.my_lamp"}],
        }
    ],
}


def test_add_schema_fills_defaults() -> None:
    """Omitted optional fields get their documented defaults."""
    data = const.ADD_SCHEDULE_SCHEMA(dict(VALID_ADD))

    assert data["weekdays"] == ["daily"]
    assert data["start_date"] is None
    assert data["end_date"] is None
    assert data["repeat_type"] == "repeat"
    assert "name" not in data
    assert "tags" not in data


def test_add_schema_requires_repeat_type() -> None:
    """Pin: the add schema requires repeat_type.

    The README documents a default value for repeat_type; the schema in
    const.py is implemented with a required field instead.
    """
    payload = dict(VALID_ADD)
    del payload["repeat_type"]

    with pytest.raises(vol.Invalid):
        const.ADD_SCHEDULE_SCHEMA(payload)


@pytest.mark.parametrize(
    "field, value",
    [
        ("weekdays", ["holiday"]),
        ("weekdays", []),
        ("repeat_type", "hourly"),
        ("start_date", "2026-02-30"),
        ("end_date", "tomorrow"),
        ("timeslots", []),
    ],
)
def test_add_schema_rejects_invalid_values(field: str, value) -> None:
    """Invalid field values are rejected."""
    payload = dict(VALID_ADD)
    payload[field] = value

    with pytest.raises(vol.Invalid):
        const.ADD_SCHEDULE_SCHEMA(payload)


@pytest.mark.parametrize(
    "start",
    ["25:00", "12:60", "12:00:61", "sunrise", "moonrise+00:10", "sunrise+25:00"],
)
def test_add_schema_rejects_invalid_times(start: str) -> None:
    """Invalid time strings, fixed and sun relative, are rejected."""
    payload = dict(VALID_ADD)
    payload["timeslots"] = [
        {"start": start, "actions": [{"service": "light.turn_on"}]}
    ]

    with pytest.raises(vol.Invalid):
        const.ADD_SCHEDULE_SCHEMA(payload)


@pytest.mark.parametrize(
    "timeslot",
    [
        {"actions": [{"service": "light.turn_on"}]},
        {"start": "12:00"},
        {"start": "12:00", "actions": []},
        {
            "start": "12:00",
            "actions": [
                {"entity_id": "light.my_lamp"},
            ],
        },
    ],
)
def test_add_schema_rejects_incomplete_timeslots(timeslot: dict) -> None:
    """Timeslots without start or without a valid action are rejected."""
    payload = dict(VALID_ADD)
    payload["timeslots"] = [timeslot]

    with pytest.raises(vol.Invalid):
        const.ADD_SCHEDULE_SCHEMA(payload)


def test_edit_schema_defaults_dates_to_none() -> None:
    """Pin: omitted start_date and end_date default to None on edit.

    The README states that values omitted on edit are kept; the schema
    in const.py defaults both fields to None instead, so they are
    included in every edit service call that does not set them.
    """
    data = const.EDIT_SCHEDULE_SCHEMA({"start_date": "2026-01-01"})

    assert data["start_date"] == "2026-01-01"
    assert data["end_date"] is None

    data = const.EDIT_SCHEDULE_SCHEMA({"weekdays": ["mon"]})

    assert data["start_date"] is None
    assert data["end_date"] is None
    assert data["weekdays"] == ["mon"]


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


async def test_add_service_rejects_invalid_time(hass: HomeAssistant) -> None:
    """The add service validates the payload against the schema."""
    await async_start_config_flow(hass)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            const.DOMAIN,
            "add",
            {
                "repeat_type": "repeat",
                "timeslots": [
                    {
                        "start": "25:00",
                        "actions": [{"service": "light.turn_on"}],
                    }
                ],
            },
            blocking=True,
        )

    assert hass.data[const.DOMAIN]["schedules"] == {}


async def test_add_service_rejects_missing_repeat_type(hass: HomeAssistant) -> None:
    """The add service rejects a schedule without repeat_type."""
    await async_start_config_flow(hass)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            const.DOMAIN,
            "add",
            {
                "timeslots": [
                    {
                        "start": "12:00",
                        "actions": [{"service": "light.turn_on"}],
                    }
                ],
            },
            blocking=True,
        )


@pytest.mark.parametrize("service", ["edit", "remove", "copy"])
async def test_service_with_unknown_entity_raises(
    hass: HomeAssistant, service: str
) -> None:
    """Edit, remove and copy raise on an unknown entity id."""
    await async_start_config_flow(hass)

    with pytest.raises(vol.Invalid, match="Entity not found"):
        await hass.services.async_call(
            const.DOMAIN,
            service,
            {"entity_id": "switch.schedule_nonexistent"},
            blocking=True,
        )


async def test_edit_clears_stored_dates_when_omitted(hass: HomeAssistant) -> None:
    """Pin: an edit without dates clears the stored dates.

    The edit schema defaults start_date and end_date to None, so the
    service handler passes None for both on every edit that does not
    set them explicitly, clearing any stored values.
    """
    await async_start_config_flow(hass)

    today = dt_util.as_local(dt_util.utcnow()).date().isoformat()
    await hass.services.async_call(
        const.DOMAIN,
        "add",
        {
            "name": "Dated schedule",
            "repeat_type": "repeat",
            "start_date": today,
            "end_date": (
                dt_util.as_local(dt_util.utcnow()).date()
                + datetime.timedelta(days=30)
            ).isoformat(),
            "timeslots": [
                {
                    "start": "12:00",
                    "actions": [{"service": "light.turn_on"}],
                }
            ],
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    coordinator = hass.data[const.DOMAIN]["coordinator"]
    schedule_id = next(iter(hass.data[const.DOMAIN]["schedules"]))
    stored = coordinator.store.schedules[schedule_id]
    assert stored.start_date == today
    assert stored.end_date is not None

    # edit without date fields
    await hass.services.async_call(
        const.DOMAIN,
        "edit",
        {
            "entity_id": "switch.schedule_dated_schedule",
            "weekdays": ["mon", "tue"],
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    stored = coordinator.store.schedules[schedule_id]
    assert stored.start_date is None
    assert stored.end_date is None
    assert stored.weekdays == ["mon", "tue"]
