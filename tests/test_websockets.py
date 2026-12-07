"""Functional tests for the websocket API of the Scheduler integration.

Covers the websocket commands of the integration
(docs/SPECIFICATION.md FR-12; TODO.md item 10): the list of
schedules, a single schedule item and the list of tags are served to
the frontend, and the subscribe command pushes an event when a
schedule is added, edited or removed.
"""

import pytest

from homeassistant.core import HomeAssistant

from custom_components.scheduler import const

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "scheduler_cleanup")

ACTION = {"service": "test.record", "entity_id": "light.my_lamp"}


async def async_start_config_flow(hass: HomeAssistant):
    """Initialize the Scheduler config flow as a user."""
    from homeassistant.config_entries import SOURCE_USER

    result = await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.async_block_till_done()
    return result


async def async_create_test_schedule(
    hass: HomeAssistant, name: str, **extra
) -> str:
    """Add a schedule and return its schedule id."""
    hass.states.async_set("light.my_lamp", "off")
    data = {
        "name": name,
        "repeat_type": "repeat",
        "timeslots": [{"start": "12:00", "actions": [ACTION]}],
    }
    data.update(extra)
    await hass.services.async_call(const.DOMAIN, "add", data, blocking=True)
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    coordinator = hass.data[const.DOMAIN]["coordinator"]
    return next(iter(coordinator.store.schedules))


async def test_websocket_get_schedules(hass: HomeAssistant, hass_ws_client) -> None:
    """The list of schedules is served with its tags."""
    await async_start_config_flow(hass)
    schedule_id = await async_create_test_schedule(
        hass, "Websocket schedule", tags=["kitchen", "lights"]
    )

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": const.DOMAIN})
    msg = await client.receive_json()

    assert msg["id"] == 1
    assert msg["success"]
    assert len(msg["result"]) == 1
    item = msg["result"][0]
    assert item["schedule_id"] == schedule_id
    assert item["name"] == "Websocket schedule"
    assert item["entity_id"] == "switch.schedule_websocket_schedule"
    assert item["tags"] == ["kitchen", "lights"]
    assert len(item["timeslots"]) == 1

    # the tags are exposed on the entity as well
    state = hass.states.get("switch.schedule_websocket_schedule")
    assert state.attributes["tags"] == ["kitchen", "lights"]


async def test_websocket_get_schedule_item(hass: HomeAssistant, hass_ws_client) -> None:
    """A single schedule is served by its schedule id."""
    await async_start_config_flow(hass)
    schedule_id = await async_create_test_schedule(hass, "Item schedule")

    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": f"{const.DOMAIN}/item", "schedule_id": schedule_id}
    )
    msg = await client.receive_json()

    assert msg["success"]
    assert msg["result"]["schedule_id"] == schedule_id
    assert msg["result"]["name"] == "Item schedule"

    # an unknown schedule id yields an empty result
    await client.send_json(
        {"id": 2, "type": f"{const.DOMAIN}/item", "schedule_id": "unknown"}
    )
    msg = await client.receive_json()
    assert msg["success"]
    assert msg["result"] is None


async def test_websocket_get_tags(hass: HomeAssistant, hass_ws_client) -> None:
    """The tags of the schedules are served."""
    await async_start_config_flow(hass)
    first_id = await async_create_test_schedule(hass, "Tagged schedule", tags=["a"])
    second_id = await async_create_test_schedule(hass, "Untagged schedule")

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{const.DOMAIN}/tags"})
    msg = await client.receive_json()

    assert msg["success"]
    tags = msg["result"]
    assert len(tags) == 1
    assert tags[0]["name"] == "a"
    assert tags[0]["schedules"] == [first_id]


async def async_receive_event(client, expected: str, max_messages: int = 10) -> dict:
    """Receive messages until the expected schedule event arrives.

    The subscription also pushes timer update events, which are not
    relevant for these tests and are discarded.
    """
    for _ in range(max_messages):
        msg = await client.receive_json()
        if (
            msg.get("type") == "event"
            and msg["event"]["event"] == expected
        ):
            return msg
    pytest.fail(f"websocket event {expected} was not received")


async def test_websocket_subscribe_updates(hass: HomeAssistant, hass_ws_client) -> None:
    """The subscribe command pushes events for schedule changes."""
    await async_start_config_flow(hass)

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": const.EVENT})
    msg = await client.receive_json()
    assert msg["id"] == 1
    assert msg["success"]

    # adding a schedule pushes the created event
    schedule_id = await async_create_test_schedule(hass, "Subscribed schedule")
    msg = await async_receive_event(client, const.EVENT_ITEM_CREATED)
    assert msg["id"] == 1
    assert msg["event"]["schedule_id"] == schedule_id

    # editing the schedule pushes the updated event
    await hass.services.async_call(
        const.DOMAIN,
        "edit",
        {
            "entity_id": "switch.schedule_subscribed_schedule",
            "weekdays": ["mon"],
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    msg = await async_receive_event(client, const.EVENT_ITEM_UPDATED)
    assert msg["event"]["schedule_id"] == schedule_id

    # removing the schedule pushes the removed event
    await hass.services.async_call(
        const.DOMAIN,
        "remove",
        {"entity_id": "switch.schedule_subscribed_schedule"},
        blocking=True,
    )
    await hass.async_block_till_done()
    msg = await async_receive_event(client, const.EVENT_ITEM_REMOVED)
    assert msg["event"]["schedule_id"] == schedule_id
