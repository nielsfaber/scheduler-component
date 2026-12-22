"""Tests for per-timeslot weekdays.

A timeslot may carry its own optional ``weekdays`` list. Absent/empty
inherits the schedule weekdays (existing schedules are unchanged). A
non-empty list is *intersected* with the schedule weekdays: it can only
restrict a timeslot to fewer days, never add days the schedule does
not run on. So a "sat" timeslot in a daily schedule runs on Saturdays,
while the same timeslot in a mon-fri schedule never runs.

Reference week: Mon 2026-12-21 .. Sun 2026-12-27, Mon 2026-12-28.
"""

import datetime
from zoneinfo import ZoneInfo

import pytest
import voluptuous as vol

import homeassistant.util.dt as dt_util

from custom_components.scheduler import const, timer as timer_module
from custom_components.scheduler.store import (
    ScheduleEntry,
    ScheduleStorage,
    TimeslotEntry,
    parse_schedule_data,
)
from custom_components.scheduler.timer import TimerHandler

TZ = ZoneInfo("Europe/Rome")
MON_FRI = ["mon", "tue", "wed", "thu", "fri"]


@pytest.fixture(autouse=True)
def local_timezone(hass):
    previous = dt_util.DEFAULT_TIME_ZONE
    hass.config.time_zone = "Europe/Rome"
    dt_util.set_default_time_zone(TZ)
    yield
    dt_util.set_default_time_zone(previous)


def at(day, hour=10, minute=0, second=0):
    """2026-12-<day> at the given local time."""
    return datetime.datetime(2026, 12, day, hour, minute, second, tzinfo=TZ)


def make_timer(hass, schedule_weekdays, slots, start_date=None, end_date=None):
    """Build a TimerHandler without starting its timers/listeners."""
    handler = object.__new__(TimerHandler)
    handler.hass = hass
    handler.id = "test"
    handler._weekdays = schedule_weekdays
    handler._start_date = start_date
    handler._end_date = end_date
    handler._timeslots = [
        {
            const.ATTR_START: slot[0],
            const.ATTR_STOP: slot[1] if len(slot) > 1 else None,
            const.ATTR_WEEKDAYS: list(slot[2]) if len(slot) > 2 else [],
        }
        for slot in slots
    ]
    handler.slot_queue = []
    handler.timestamps = []
    handler.current_slot = None
    return handler


def freeze_now(monkeypatch, local_dt):
    utc = local_dt.astimezone(datetime.timezone.utc)
    monkeypatch.setattr(timer_module.dt_util, "utcnow", lambda: utc)


# --- inheritance -------------------------------------------------------


def test_absent_or_empty_timeslot_weekdays_inherit_schedule(hass):
    handler = make_timer(hass, MON_FRI, [("08:00:00", "09:00:00")])
    # Tuesday is a schedule day, Saturday is not
    assert handler.day_in_weekdays(at(22)) is True
    assert handler.day_in_weekdays(at(22), []) is True
    assert handler.day_in_weekdays(at(22), None) is True
    assert handler.day_in_weekdays(at(26)) is False
    assert handler.day_in_weekdays(at(26), []) is False


def test_daily_timeslot_weekdays_do_not_widen_schedule(hass):
    handler = make_timer(hass, MON_FRI, [("08:00:00", "09:00:00", ["daily"])])
    assert handler.day_in_weekdays(at(22), ["daily"]) is True
    assert handler.day_in_weekdays(at(26), ["daily"]) is False


# --- intersection ------------------------------------------------------


def test_slot_only_on_certain_days_inside_daily_schedule(hass):
    handler = make_timer(hass, ["daily"], [("08:00:00", "09:00:00", ["sat", "sun"])])
    assert handler.day_in_weekdays(at(26), ["sat", "sun"]) is True  # Sat
    assert handler.day_in_weekdays(at(27), ["sat", "sun"]) is True  # Sun
    assert handler.day_in_weekdays(at(22), ["sat", "sun"]) is False  # Tue


def test_intersection_never_adds_days_outside_schedule(hass):
    # schedule mon-fri + slot sat: replacement semantics would run on
    # Saturday, intersection semantics must not
    handler = make_timer(hass, MON_FRI, [("08:00:00", "09:00:00", ["sat"])])
    assert handler.day_in_weekdays(at(26), ["sat"]) is False
    for day in range(21, 29):
        assert handler.day_in_weekdays(at(day), ["sat"]) is False


def test_intersection_of_explicit_day_lists(hass):
    handler = make_timer(hass, ["mon", "tue", "wed"], [("08:00:00", "09:00:00")])
    slot_days = ["tue", "thu"]
    assert handler.day_in_weekdays(at(21), slot_days) is False  # Mon: slot no
    assert handler.day_in_weekdays(at(22), slot_days) is True  # Tue: both
    assert handler.day_in_weekdays(at(24), slot_days) is False  # Thu: sched no


def test_workday_and_weekend_slot_inside_daily_schedule(hass):
    # no workday sensor: workday = mon-fri, weekend = sat-sun
    handler = make_timer(hass, ["daily"], [("08:00:00", "09:00:00")])
    assert handler.day_in_weekdays(at(22), ["workday"]) is True  # Tue
    assert handler.day_in_weekdays(at(26), ["workday"]) is False  # Sat
    assert handler.day_in_weekdays(at(26), ["weekend"]) is True
    assert handler.day_in_weekdays(at(22), ["weekend"]) is False


def test_workday_schedule_intersected_with_explicit_slot_day(hass):
    handler = make_timer(hass, ["workday"], [("08:00:00", "09:00:00")])
    # Friday is a workday, Saturday is not (no sensor configured)
    assert handler.day_in_weekdays(at(25), ["fri"]) is True
    assert handler.day_in_weekdays(at(26), ["sat"]) is False
    # workday ∩ weekend is empty
    assert handler.day_in_weekdays(at(22), ["weekend"]) is False
    assert handler.day_in_weekdays(at(26), ["weekend"]) is False


def test_combined_day_types_and_explicit_days(hass):
    # [workday, sat] means workdays plus Saturdays
    handler = make_timer(hass, ["daily"], [("08:00:00", "09:00:00")])
    assert handler.day_in_weekdays(at(22), ["workday", "sat"]) is True
    assert handler.day_in_weekdays(at(26), ["workday", "sat"]) is True
    assert handler.day_in_weekdays(at(27), ["workday", "sat"]) is False  # Sun


# --- workday sensor ----------------------------------------------------


def test_workday_sensor_state_decides_today(hass):
    handler = make_timer(hass, ["daily"], [("08:00:00", "09:00:00")])
    today = dt_util.as_local(dt_util.utcnow()).replace(hour=10)
    today_name = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][today.weekday()]

    # sensor off = today is not a workday (e.g. public holiday),
    # whatever the calendar weekday is
    hass.states.async_set(
        const.WORKDAY_ENTITY, "off", {"workdays": MON_FRI}
    )
    assert handler.day_in_weekdays(today, ["workday"]) is False
    assert handler.day_in_weekdays(today, ["weekend"]) is True
    # an explicit day name still matches on a holiday
    assert handler.day_in_weekdays(today, [today_name]) is True
    assert handler.day_in_weekdays(today, ["workday", today_name]) is True

    # ...but intersected with a workday schedule it does not run
    workday_schedule = make_timer(hass, ["workday"], [("08:00:00", "09:00:00")])
    assert workday_schedule.day_in_weekdays(today, [today_name]) is False

    hass.states.async_set(const.WORKDAY_ENTITY, "on", {"workdays": MON_FRI})
    assert handler.day_in_weekdays(today, ["workday"]) is True
    assert handler.day_in_weekdays(today, ["weekend"]) is False


def test_workday_sensor_workdays_attribute_decides_future_days(hass):
    handler = make_timer(hass, ["daily"], [("08:00:00", "09:00:00")])
    # this "workday" sensor counts Saturday as a workday, not Monday
    hass.states.async_set(
        const.WORKDAY_ENTITY,
        "on",
        {"workdays": ["tue", "wed", "thu", "fri", "sat"]},
    )

    def future_weekday(weekday):
        day = dt_util.as_local(dt_util.utcnow()).date() + datetime.timedelta(days=30)
        while day.weekday() != weekday:
            day += datetime.timedelta(days=1)
        return datetime.datetime.combine(day, datetime.time(10), tzinfo=TZ)

    saturday = future_weekday(5)
    monday = future_weekday(0)
    assert handler.day_in_weekdays(saturday, ["workday"]) is True
    assert handler.day_in_weekdays(saturday, ["weekend"]) is False
    assert handler.day_in_weekdays(monday, ["workday"]) is False
    assert handler.day_in_weekdays(monday, ["weekend"]) is True


# --- calculate_timestamp / next / current ------------------------------


def test_calculate_timestamp_weekly_slot(hass):
    handler = make_timer(hass, ["daily"], [("08:00:00", "09:00:00", ["mon"])])
    # from Tuesday, a Monday-only slot is almost a week away; this must
    # be found well within the iteration cap
    ts = handler.calculate_timestamp("08:00:00", at(22), weekdays=["mon"])
    assert ts == at(28, hour=8)
    # from Monday before the slot: same day
    ts = handler.calculate_timestamp("08:00:00", at(21, hour=7), weekdays=["mon"])
    assert ts == at(21, hour=8)
    # stop time uses the same restriction
    ts = handler.calculate_timestamp("09:00:00", at(22), weekdays=["mon"])
    assert ts == at(28, hour=9)


def test_calculate_timestamp_empty_intersection_returns_none(hass):
    handler = make_timer(hass, MON_FRI, [("08:00:00", "09:00:00", ["sat"])])
    assert handler.calculate_timestamp("08:00:00", at(22), weekdays=["sat"]) is None


def test_calculate_timestamp_weekly_slot_with_start_date(hass):
    handler = make_timer(
        hass,
        ["daily"],
        [("08:00:00", "09:00:00", ["mon"])],
        start_date="2026-12-25",
    )
    # first Monday on/after the start date (Fri 25th) is Mon 28th
    ts = handler.calculate_timestamp("08:00:00", at(22), weekdays=["mon"])
    assert ts == at(28, hour=8)


def test_next_timeslot_uses_per_slot_weekdays(hass, monkeypatch):
    freeze_now(monkeypatch, at(22))  # Tuesday 10:00
    handler = make_timer(
        hass,
        ["daily"],
        [
            ("08:00:00", "09:00:00", ["sat"]),  # next: Sat 26th 08:00
            ("11:00:00", "12:00:00"),  # inherits daily: today 11:00
            ("07:00:00", "07:30:00", ["mon"]),  # next: Mon 28th 07:00
        ],
    )
    next_slot, ts = handler.next_timeslot()
    assert next_slot == 1
    assert ts == at(22, hour=11)
    assert handler.slot_queue == [1, 0, 2]
    # timestamps stay index-aligned with the slots
    assert handler.timestamps == [at(26, hour=8), at(22, hour=11), at(28, hour=7)]


def test_next_timeslot_skips_slot_that_can_never_run(hass, monkeypatch):
    freeze_now(monkeypatch, at(22))  # Tuesday 10:00
    handler = make_timer(
        hass,
        MON_FRI,
        [
            ("08:00:00", "09:00:00", ["sat"]),  # empty intersection
            ("11:00:00", "12:00:00"),
        ],
    )
    next_slot, ts = handler.next_timeslot()
    assert next_slot == 1
    assert ts == at(22, hour=11)
    assert handler.slot_queue == [1]
    assert handler.timestamps == [None, at(22, hour=11)]


def test_next_timeslot_all_slots_impossible(hass, monkeypatch):
    freeze_now(monkeypatch, at(22))
    handler = make_timer(hass, MON_FRI, [("08:00:00", "09:00:00", ["sat"])])
    assert handler.next_timeslot() == (None, None)
    assert handler.slot_queue == []
    assert handler.timestamps == [None]


def test_current_timeslot_uses_per_slot_weekdays(hass, monkeypatch):
    handler = make_timer(
        hass,
        ["daily"],
        [
            ("08:00:00", "12:00:00", ["mon"]),  # Mondays only
            ("08:00:00", "12:00:00", ["tue"]),  # Tuesdays only
        ],
    )
    # Monday 10:00: the Monday slot is current, ending today at 12:00
    assert handler.current_timeslot(at(21)) == (0, at(21, hour=12))
    # Tuesday 10:00: the Tuesday slot is current instead
    assert handler.current_timeslot(at(22)) == (1, at(22, hour=12))
    # Wednesday 10:00: neither slot runs today
    assert handler.current_timeslot(at(23)) == (None, None)


def test_current_timeslot_inherited_weekdays_unchanged(hass):
    handler = make_timer(hass, MON_FRI, [("08:00:00", "12:00:00")])
    assert handler.current_timeslot(at(22)) == (0, at(22, hour=12))
    assert handler.current_timeslot(at(26)) == (None, None)  # Saturday


def test_current_trigger_only_weekly_slot(hass):
    # single trigger (no stop) that only runs on Mondays
    handler = make_timer(hass, ["daily"], [("08:00:00", None, ["mon"])])
    # during the minute after the Monday 08:00 trigger it is current
    assert handler.current_timeslot(at(21, hour=8, minute=0, second=30)) == (0, None)
    # on Tuesday at the same time it is not
    assert handler.current_timeslot(at(22, hour=8, minute=0, second=30)) == (None, None)


# --- schema ------------------------------------------------------------


def schedule_data(timeslot):
    return {
        "weekdays": ["daily"],
        "timeslots": [timeslot],
        "repeat_type": "repeat",
    }


def test_schema_accepts_timeslot_weekdays():
    slot = {
        "start": "08:00:00",
        "weekdays": ["sat", "workday"],
        "actions": [{"service": "light.turn_on"}],
    }
    result = const.ADD_SCHEDULE_SCHEMA(schedule_data(slot))
    assert result["timeslots"][0]["weekdays"] == ["sat", "workday"]


def test_schema_accepts_absent_and_empty_timeslot_weekdays():
    for slot in (
        {"start": "08:00:00", "actions": [{"service": "light.turn_on"}]},
        {"start": "08:00:00", "weekdays": [], "actions": [{"service": "light.turn_on"}]},
    ):
        result = const.ADD_SCHEDULE_SCHEMA(schedule_data(slot))
        assert not result["timeslots"][0].get("weekdays")


def test_schema_rejects_invalid_timeslot_weekdays():
    for weekdays in (["funday"], ["sat", "sat"], "sat"):
        slot = {
            "start": "08:00:00",
            "weekdays": weekdays,
            "actions": [{"service": "light.turn_on"}],
        }
        if weekdays == "sat":
            # a single string is coerced to a one-item list, like the
            # schedule-level weekdays
            result = const.ADD_SCHEDULE_SCHEMA(schedule_data(slot))
            assert result["timeslots"][0]["weekdays"] == ["sat"]
        else:
            with pytest.raises(vol.Invalid):
                const.ADD_SCHEDULE_SCHEMA(schedule_data(slot))


def test_schema_schedule_weekdays_still_require_a_value():
    data = schedule_data({"start": "08:00:00", "actions": [{"service": "light.turn_on"}]})
    data["weekdays"] = []
    with pytest.raises(vol.Invalid):
        const.ADD_SCHEDULE_SCHEMA(data)


# --- storage -----------------------------------------------------------


def test_storage_round_trip_timeslot_weekdays(hass):
    storage = ScheduleStorage.__new__(ScheduleStorage)
    storage.schedules = {
        "abc123": ScheduleEntry(
            schedule_id="abc123",
            weekdays=["daily"],
            timeslots=[
                TimeslotEntry(start="08:00:00", stop="09:00:00", weekdays=["sat"]),
                TimeslotEntry(start="10:00:00", stop="11:00:00"),
            ],
            repeat_type="repeat",
        )
    }
    storage.tags = {}
    storage.time_shutdown = None

    saved = storage._data_to_save()["schedules"][0]
    assert saved["timeslots"][0]["weekdays"] == ["sat"]
    # unset weekdays are not stored at all: schedules without the new
    # field keep their previous storage format
    assert "weekdays" not in saved["timeslots"][1]

    parsed = parse_schedule_data({"timeslots": saved["timeslots"]})
    assert parsed["timeslots"][0].weekdays == ["sat"]
    assert parsed["timeslots"][1].weekdays == []


def test_parse_legacy_timeslot_without_weekdays():
    # storage written before per-timeslot weekdays existed
    parsed = parse_schedule_data(
        {"timeslots": [{"start": "08:00:00", "stop": "09:00:00"}]}
    )
    assert parsed["timeslots"][0].weekdays == []
    # explicit null is treated as absent (inherit)
    parsed = parse_schedule_data(
        {"timeslots": [{"start": "08:00:00", "weekdays": None}]}
    )
    assert parsed["timeslots"][0].weekdays == []
