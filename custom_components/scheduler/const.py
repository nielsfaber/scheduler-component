"""Store constants."""
import datetime
import math

import voluptuous as vol
import re
import homeassistant.util.dt as dt_util
from homeassistant.helpers import config_validation as cv
from homeassistant.const import (
    WEEKDAYS,
    ATTR_ENTITY_ID,
    SUN_EVENT_SUNRISE,
    SUN_EVENT_SUNSET,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    CONF_CONDITIONS,
    CONF_ATTRIBUTE,
    ATTR_NAME,
)

VERSION = "3.3.9"

DOMAIN = "scheduler"

SUN_ENTITY = "sun.sun"

DAY_TYPE_DAILY = "daily"
DAY_TYPE_WORKDAY = "workday"
DAY_TYPE_WEEKEND = "weekend"

WORKDAY_ENTITY = "binary_sensor.workday_sensor"

ATTR_SKIP_CONDITIONS = "skip_conditions"
ATTR_CONDITION_TYPE = "condition_type"
CONDITION_TYPE_AND = "and"
CONDITION_TYPE_OR = "or"

ATTR_MATCH_TYPE = "match_type"
MATCH_TYPE_EQUAL = "is"
MATCH_TYPE_UNEQUAL = "not"
MATCH_TYPE_BELOW = "below"
MATCH_TYPE_ABOVE = "above"
# numeric-range conditions: the condition value is a user-configurable
# "min..max" range (e.g. "18..22", "-5.5..2.5"), chosen per condition,
# like the "MM-DD..MM-DD" value of date-range conditions. A single
# string value reuses the existing value schema (int/float/str) and
# storage, so no new fields are needed. Both bounds are inclusive for
# "between"; "not_between" is its complement (strictly below min or
# strictly above max). Unlike date ranges there is no wrap-around:
# min must not exceed max, and an inverted range is rejected instead
# of being silently swapped.
MATCH_TYPE_BETWEEN = "between"
MATCH_TYPE_NOT_BETWEEN = "not_between"
NUMERIC_RANGE_MATCH_TYPES = [
    MATCH_TYPE_BETWEEN,
    MATCH_TYPE_NOT_BETWEEN,
]
# sun-relative conditions: the condition value is a user-configurable offset
# (e.g. "00:16" or 16 minutes) from sunrise/sunset, not a fixed amount
MATCH_TYPE_BEFORE_SUNRISE = "before_sunrise"
MATCH_TYPE_AFTER_SUNRISE = "after_sunrise"
MATCH_TYPE_BEFORE_SUNSET = "before_sunset"
MATCH_TYPE_AFTER_SUNSET = "after_sunset"
SUN_MATCH_TYPES = [
    MATCH_TYPE_BEFORE_SUNRISE,
    MATCH_TYPE_AFTER_SUNRISE,
    MATCH_TYPE_BEFORE_SUNSET,
    MATCH_TYPE_AFTER_SUNSET,
]
# time-of-day conditions: the condition value is a user-configurable local
# time ("HH:MM" or "HH:MM:SS"). Unlike sun-relative conditions there is no
# entity to compare against, so entity_id is omitted for these match types
# instead of pointing at a fake/placeholder entity.
MATCH_TYPE_BEFORE_TIME = "before_time"
MATCH_TYPE_AFTER_TIME = "after_time"
TIME_MATCH_TYPES = [
    MATCH_TYPE_BEFORE_TIME,
    MATCH_TYPE_AFTER_TIME,
]
# date-range conditions: the condition value is a user-configurable
# annually recurring range of month-days, "MM-DD..MM-DD" (e.g.
# "12-01..01-06" spans the new year). Like time-of-day conditions there
# is no entity to compare against, so entity_id is omitted. This is
# different from the schedule start_date/end_date, which are absolute
# dates bounding the whole schedule.
MATCH_TYPE_IN_DATE_RANGE = "in_date_range"
DATE_RANGE_MATCH_TYPES = [
    MATCH_TYPE_IN_DATE_RANGE,
]
# match types whose condition has no entity_id
ENTITYLESS_MATCH_TYPES = TIME_MATCH_TYPES + DATE_RANGE_MATCH_TYPES

ATTR_TRACK_CONDITIONS = "track_conditions"

ATTR_REPEAT_TYPE = "repeat_type"
REPEAT_TYPE_REPEAT = "repeat"
REPEAT_TYPE_SINGLE = "single"
REPEAT_TYPE_PAUSE = "pause"

EVENT = "scheduler_updated"
EVENT_SCHEDULE_TRIGGERED = "scheduler_triggered"

ATTR_SOURCE = "source"

SERVICE_REMOVE = "remove"
SERVICE_EDIT = "edit"
SERVICE_ADD = "add"
SERVICE_COPY = "copy"
SERVICE_DISABLE_ALL = "disable_all"
SERVICE_ENABLE_ALL = "enable_all"
SERVICE_RELOAD_STORAGE = "reload_storage"

OffsetTimePattern = re.compile(r"^([a-z]+)([-|\+]{1})([0-9:]+)$")
DatePattern = re.compile(r"^[0-9]+\-[0-9]+\-[0-9]+$")

ATTR_START = "start"
ATTR_STOP = "stop"
ATTR_TIMESLOTS = "timeslots"
ATTR_WEEKDAYS = "weekdays"
ATTR_ENABLED = "enabled"
ATTR_SCHEDULE_ID = "schedule_id"
ATTR_ACTIONS = "actions"
ATTR_VALUE = "value"
ATTR_TAGS = "tags"
ATTR_SCHEDULES = "schedules"
ATTR_START_DATE = "start_date"
ATTR_END_DATE = "end_date"

EVENT_TIMER_FINISHED = "scheduler_timer_finished"
EVENT_TIMER_UPDATED = "scheduler_timer_updated"
EVENT_ITEM_UPDATED = "scheduler_item_updated"
EVENT_ITEM_CREATED = "scheduler_item_created"
EVENT_ITEM_REMOVED = "scheduler_item_removed"
EVENT_STARTED = "scheduler_started"
EVENT_WORKDAY_SENSOR_UPDATED = "workday_sensor_updated"

STATE_INIT = "init"
STATE_READY = "ready"
STATE_COMPLETED = "completed"


def validate_time(time):
    res = OffsetTimePattern.match(time)
    if not res:
        if dt_util.parse_time(time):
            return time
        else:
            raise vol.Invalid("Invalid time entered: {}".format(time))
    else:
        if res.group(1) not in [SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET]:
            raise vol.Invalid("Invalid time entered: {}".format(time))
        elif res.group(2) not in ["+", "-"]:
            raise vol.Invalid("Invalid time entered: {}".format(time))
        elif not dt_util.parse_time(res.group(3)):
            raise vol.Invalid("Invalid time entered: {}".format(time))
        else:
            return time


def validate_date(value: str) -> str:
    """Input must be either none or a valid date."""
    if value is None:
        return None
    date = dt_util.parse_date(value)
    if date is None:
        raise vol.Invalid("Invalid date entered: {}".format(value))
    else:
        return date.strftime("%Y-%m-%d")


def parse_sun_offset(value):
    """Parse the configurable offset of a sun-relative condition.

    The offset is chosen by the user per condition and may be any
    non-negative amount: a number is interpreted as minutes (e.g. 16),
    a string as a time offset (e.g. "00:16" or "01:30:00").
    Returns a timedelta, or None if the value cannot be parsed.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if value < 0:
            return None
        return datetime.timedelta(minutes=value)
    if isinstance(value, str):
        offset = dt_util.parse_time(value)
        if offset is None:
            return None
        return datetime.timedelta(
            hours=offset.hour, minutes=offset.minute, seconds=offset.second
        )
    return None


TimeValuePattern = re.compile(r"^([0-9]{1,2}):([0-5][0-9])(?::([0-5][0-9]))?$")


def parse_time_value(value):
    """Parse the configurable time of a time-of-day condition.

    The time is chosen by the user per condition and must be a local
    time of day in "HH:MM" or "HH:MM:SS" format (a single-digit hour
    is also accepted). Returns a datetime.time, or None if the value
    cannot be parsed. "24:00" is not a valid time of day; use "00:00".
    """
    if not isinstance(value, str):
        return None
    res = TimeValuePattern.match(value.strip())
    if not res:
        return None
    hour = int(res.group(1))
    if hour > 23:
        return None
    return datetime.time(hour, int(res.group(2)), int(res.group(3) or 0))


def format_time_value(value):
    """Normalize a parsed time value to "HH:MM" (or "HH:MM:SS")."""
    if value.second:
        return value.strftime("%H:%M:%S")
    return value.strftime("%H:%M")


DateRangeValuePattern = re.compile(
    r"^([0-9]{1,2})-([0-9]{1,2})\.\.([0-9]{1,2})-([0-9]{1,2})$"
)


def _is_valid_month_day(month, day):
    # validate against a leap year so "02-29" is a valid month-day;
    # how it behaves in non-leap years is defined by the comparison
    # in actions.validate_date_range_condition
    try:
        datetime.date(2000, month, day)
    except ValueError:
        return False
    return True


def parse_date_range_value(value):
    """Parse the configurable range of a date-range condition.

    The range is chosen by the user per condition and must be an
    annually recurring "MM-DD..MM-DD" range (single-digit month/day
    are also accepted). Both bounds are inclusive; a start after the
    end (e.g. "12-01..01-06") wraps across the new year. Returns a
    ((start_month, start_day), (end_month, end_day)) tuple, or None
    if the value cannot be parsed or a month-day does not exist
    (e.g. "02-30" or "04-31"; "02-29" is valid).
    """
    if not isinstance(value, str):
        return None
    res = DateRangeValuePattern.match(value.strip())
    if not res:
        return None
    start = (int(res.group(1)), int(res.group(2)))
    end = (int(res.group(3)), int(res.group(4)))
    if not _is_valid_month_day(*start) or not _is_valid_month_day(*end):
        return None
    return (start, end)


def format_date_range_value(value):
    """Normalize a parsed date range to "MM-DD..MM-DD"."""
    (start_month, start_day), (end_month, end_day) = value
    return "{:02d}-{:02d}..{:02d}-{:02d}".format(
        start_month, start_day, end_month, end_day
    )


_NumericBoundPattern = (
    r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
)

NumericRangeValuePattern = re.compile(
    r"^\s*({0})\s*\.\.\s*({0})\s*$".format(_NumericBoundPattern)
)


def parse_numeric_range_value(value):
    """Parse the configurable range of a numeric-range condition.

    The bounds are chosen by the user per condition and must be a
    "min..max" string (e.g. "18..22"). Negatives and decimals are
    supported (e.g. "-5.5..2.5"), as are a leading "+" and exponent
    notation; surrounding whitespace is ignored. Both bounds are
    inclusive. Returns a (min, max) tuple of floats, or None if the
    value cannot be parsed, is not finite, or min exceeds max (an
    inverted range is invalid, it is never silently swapped; unlike
    date ranges there is no wrap-around). Equal bounds are valid and
    match exactly that value.
    """
    if not isinstance(value, str):
        return None
    res = NumericRangeValuePattern.match(value)
    if not res:
        return None
    lower = float(res.group(1))
    upper = float(res.group(2))
    if not (math.isfinite(lower) and math.isfinite(upper)):
        return None
    if lower > upper:
        return None
    return (lower, upper)


def _format_numeric_bound(value):
    if value == 0:
        # also normalizes "-0" to "0"
        return "0"
    if value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    # repr round-trips through parse_numeric_range_value, including
    # exponent notation for very small/large bounds
    return repr(value)


def format_numeric_range_value(value):
    """Normalize a parsed numeric range to "min..max".

    Integral bounds lose their fraction ("18.0..22.50" becomes
    "18..22.5") and a leading "+" is dropped.
    """
    lower, upper = value
    return "{}..{}".format(
        _format_numeric_bound(lower), _format_numeric_bound(upper)
    )


_CONDITION_SCHEMA = vol.Schema(
    {
        # entity_id is only required for entity/sun conditions; it is
        # omitted for time-of-day and date-range conditions. None is
        # accepted (and stripped in validate_condition) because stored
        # conditions are returned to the card with entity_id/attribute
        # set to None.
        vol.Optional(ATTR_ENTITY_ID): vol.Any(None, cv.entity_id),
        vol.Required(ATTR_VALUE): vol.Any(int, float, str),
        vol.Optional(CONF_ATTRIBUTE): vol.Any(None, cv.string),
        vol.Required(ATTR_MATCH_TYPE): vol.In(
            [
                MATCH_TYPE_EQUAL,
                MATCH_TYPE_UNEQUAL,
                MATCH_TYPE_BELOW,
                MATCH_TYPE_ABOVE,
            ]
            + NUMERIC_RANGE_MATCH_TYPES
            + SUN_MATCH_TYPES
            + ENTITYLESS_MATCH_TYPES
        ),
    }
)


def validate_condition(value):
    """Validate a condition, including sun, time and date-range ones."""
    condition = _CONDITION_SCHEMA(value)
    # strip None placeholders coming from stored conditions
    condition = {k: v for k, v in condition.items() if v is not None}
    if condition[ATTR_MATCH_TYPE] in TIME_MATCH_TYPES:
        if ATTR_ENTITY_ID in condition:
            raise vol.Invalid(
                "Time conditions do not take an entity_id, "
                "omit it and set value to a time of day"
            )
        parsed = parse_time_value(condition[ATTR_VALUE])
        if parsed is None:
            raise vol.Invalid(
                'Invalid time entered: {} (use "HH:MM" or "HH:MM:SS")'.format(
                    condition[ATTR_VALUE]
                )
            )
        condition[ATTR_VALUE] = format_time_value(parsed)
        condition.pop(CONF_ATTRIBUTE, None)
        return condition
    if condition[ATTR_MATCH_TYPE] in DATE_RANGE_MATCH_TYPES:
        if ATTR_ENTITY_ID in condition:
            raise vol.Invalid(
                "Date-range conditions do not take an entity_id, "
                'omit it and set value to a "MM-DD..MM-DD" range'
            )
        parsed = parse_date_range_value(condition[ATTR_VALUE])
        if parsed is None:
            raise vol.Invalid(
                'Invalid date range entered: {} (use "MM-DD..MM-DD", '
                'e.g. "12-01..01-06")'.format(condition[ATTR_VALUE])
            )
        condition[ATTR_VALUE] = format_date_range_value(parsed)
        condition.pop(CONF_ATTRIBUTE, None)
        return condition
    if ATTR_ENTITY_ID not in condition:
        raise vol.Invalid("entity_id is required for this condition")
    if condition[ATTR_MATCH_TYPE] in NUMERIC_RANGE_MATCH_TYPES:
        parsed = parse_numeric_range_value(condition[ATTR_VALUE])
        if parsed is None:
            raise vol.Invalid(
                'Invalid numeric range entered: {} (use "min..max" '
                'with min not greater than max, e.g. "18..22")'.format(
                    condition[ATTR_VALUE]
                )
            )
        condition[ATTR_VALUE] = format_numeric_range_value(parsed)
        return condition
    if condition[ATTR_MATCH_TYPE] in SUN_MATCH_TYPES:
        if condition[ATTR_ENTITY_ID] != SUN_ENTITY:
            raise vol.Invalid(
                "Sun-relative conditions require entity_id {}".format(SUN_ENTITY)
            )
        if parse_sun_offset(condition[ATTR_VALUE]) is None:
            raise vol.Invalid(
                "Invalid sun offset entered: {} (use minutes, e.g. 16, "
                'or a time offset, e.g. "00:16")'.format(condition[ATTR_VALUE])
            )
    return condition


CONDITION_SCHEMA = validate_condition

ACTION_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_SERVICE): cv.entity_id,
        vol.Optional(ATTR_SERVICE_DATA): dict,
    }
)

WEEKDAY_VALUES = WEEKDAYS + [
    DAY_TYPE_WORKDAY,
    DAY_TYPE_WEEKEND,
    DAY_TYPE_DAILY,
]

# weekdays of a whole schedule: at least one value is required
WEEKDAYS_SCHEMA = vol.All(
    cv.ensure_list,
    vol.Unique(),
    vol.Length(min=1),
    [vol.In(WEEKDAY_VALUES)],
)

# weekdays of a single timeslot: optional, and an empty list is allowed.
# Absent/empty means the timeslot inherits the schedule weekdays; a
# non-empty list further restricts the timeslot to the intersection of
# the schedule weekdays and the timeslot weekdays (it never widens the
# schedule, e.g. a "sat" timeslot in a mon-fri schedule never runs).
TIMESLOT_WEEKDAYS_SCHEMA = vol.All(
    cv.ensure_list,
    vol.Unique(),
    [vol.In(WEEKDAY_VALUES)],
)

TIMESLOT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_START): validate_time,
        vol.Optional(ATTR_STOP): validate_time,
        vol.Optional(ATTR_WEEKDAYS): TIMESLOT_WEEKDAYS_SCHEMA,
        vol.Optional(CONF_CONDITIONS): vol.All(
            cv.ensure_list, vol.Length(min=1), [CONDITION_SCHEMA]
        ),
        vol.Optional(ATTR_CONDITION_TYPE): vol.In(
            [
                CONDITION_TYPE_AND,
                CONDITION_TYPE_OR,
            ]
        ),
        vol.Optional(ATTR_TRACK_CONDITIONS): cv.boolean,
        vol.Required(ATTR_ACTIONS): vol.All(
            cv.ensure_list, vol.Length(min=1), [ACTION_SCHEMA]
        ),
    }
)

ADD_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_WEEKDAYS, default=[DAY_TYPE_DAILY]): WEEKDAYS_SCHEMA,
        vol.Optional(ATTR_START_DATE, default=None): validate_date,
        vol.Optional(ATTR_END_DATE, default=None): validate_date,
        vol.Required(ATTR_TIMESLOTS): vol.All(
            cv.ensure_list, vol.Length(min=1), [TIMESLOT_SCHEMA]
        ),
        vol.Required(ATTR_REPEAT_TYPE): vol.In(
            [
                REPEAT_TYPE_REPEAT,
                REPEAT_TYPE_SINGLE,
                REPEAT_TYPE_PAUSE,
            ]
        ),
        vol.Optional(ATTR_NAME): vol.Any(cv.string, None),
        vol.Optional(ATTR_TAGS): vol.All(cv.ensure_list, vol.Unique(), [cv.string]),
    }
)

EDIT_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_WEEKDAYS): WEEKDAYS_SCHEMA,
        vol.Optional(ATTR_START_DATE, default=None): validate_date,
        vol.Optional(ATTR_END_DATE, default=None): validate_date,
        vol.Optional(ATTR_TIMESLOTS): vol.All(
            cv.ensure_list, vol.Length(min=1), [TIMESLOT_SCHEMA]
        ),
        vol.Optional(ATTR_REPEAT_TYPE): vol.In(
            [
                REPEAT_TYPE_REPEAT,
                REPEAT_TYPE_SINGLE,
                REPEAT_TYPE_PAUSE,
            ]
        ),
        vol.Optional(ATTR_NAME): vol.Any(cv.string, None),
        vol.Optional(ATTR_TAGS): vol.All(cv.ensure_list, vol.Unique(), [cv.string]),
    }
)
