# Specification: Scheduler component

Status: reconstructed from README.md, services.yaml, const.py, manifest.json
and the implementation (v3.3.9), as the reference for the regression test
suite. This document describes the implemented behaviour, not a redesign.
Where the implementation and this document disagree, that is an issue to
resolve: fix the document, or fix the code.

## Purpose and context

The Scheduler component is a Home Assistant custom component (domain
`scheduler`) for controlling existing devices based on time. A schedule
defines action(s) at a certain time, on selected days, optionally guarded
by conditions. Each schedule is exposed as a `switch` entity and is managed
with the Lovelace scheduler card, the `scheduler.*` services or the
component's websocket API.

Context facts (v3.3.9):

- Home Assistant minimum version: 2024.11.0 (hacs.json).
- Config flow: enabled (manifest.json); dependencies: `http`,
  `websocket_api`.
- Persisted configuration: `scheduler.storage` in the HA `.storage` folder;
  entities are recreated from it on (re)start.

## Roles

- End user: creates, edits, copies, removes, enables and disables
  schedules (scheduler card, websocket API or services).
- Automations/scripts: call the `scheduler.*` services and use the schedule
  switch entities like any other `switch`.
- Companion integrations: `binary_sensor.workday_sensor` (workday
  integration) and `sun.sun` modify the timing behaviour. Both are optional.

## Functional requirements

FR-1 Integration setup. The user adds the Scheduler integration from the
HA UI (config flow). One integration instance manages all schedules.
Acceptance: after setup the integration is loaded and its services are
registered; setup succeeds without the workday integration and without the
sun integration present.

FR-2 Schedule entities. Each schedule is a `switch` entity following the
pattern `switch.schedule_<token>`, with the schedule name as friendly name.
States: `off` (disabled, no time tracking), `on` (timer running, attribute
`next_trigger` gives the expiration moment), `triggered` (action executed;
the entity resets after 1 minute), `unknown` (not running). Acceptance: the
state transitions and attributes are observable on a real entity.

FR-3 Timeslots. A schedule has one or more timeslots. Each timeslot has a
required `start` (HH:MM, 00:00-23:59) and an optional `stop` (HH:MM,
00:01-00:00 of the next day, at least one minute after start). A timeslot
without `stop` triggers once at `start`. `start` may be relative to the sun:
`sunrise+HH:MM` or `sunset+HH:MM` (sign `-` or `+`), which requires the sun
integration. Acceptance: the timer for `next_trigger` is computed from the
timeslot, including relative sun times.

FR-4 Days. `weekdays` selects `mon`..`sun`, `daily`, `workday` or `weekend`.
`workday`/`weekend` evaluate the state of `binary_sensor.workday_sensor`
(the workday integration). `start_date`/`end_date` (yyyy-mm-dd) bound the
first and last day the schedule triggers. Acceptance: schedules do not
trigger outside their selected days or their date window.

FR-5 Workday resilience. If the workday sensor is missing at startup (not
set up yet, or added later), the component still installs its state-change
tracker and its daily 00:05 poll, and dispatches its internal
workday-sensor-updated event when the sensor appears or changes, after
logging a warning. Workday/weekend schedules degrade to the weekday mask
while the sensor is unavailable; the evaluation for future days is a
separate design choice (#382). Acceptance: regression test
tests/test_workday_init.py (PR #557).

FR-6 Actions. At each trigger the schedule executes its actions: a HA
service call with an optional `entity_id` and optional `service_data`
(`service` is required, `entity_id` is optional). The `scheduler.run_action`
service manually triggers a schedule: a single-timeslot schedule always
triggers its timeslot; a multi-timeslot schedule triggers the timeslot
overlapping now, or the one overlapping the provided `time`.
`skip_conditions` bypasses condition validation.

FR-7 Conditions. A timeslot may carry conditions on entity states:
`entity_id`, `value`, optional `attribute`, `match_type` in `is`, `not`,
`below`, `above`. `condition_type` (`and`/`or`) combines them. With
`track_conditions`, the actions are repeated once the conditions become
valid while the schedule is armed. Acceptance: actions do not execute while
conditions are invalid.

FR-8 Repeat behaviour. `repeat_type` controls the behaviour after a
trigger: `repeat` (loop), `single` (the schedule deletes itself after
triggering), `pause` (the schedule turns off after triggering and can be
reset by turning it on).

FR-9 Services. `scheduler.add`, `scheduler.edit`, `scheduler.remove`,
`scheduler.copy`, `scheduler.run_action`, `scheduler.disable_all`,
`scheduler.enable_all`, `scheduler.reload_storage`, validated by the
voluptuous schemas in const.py (ADD_SCHEDULE_SCHEMA, EDIT_SCHEDULE_SCHEMA).
`add` requires `timeslots` and `repeat_type`. Two documented/implemented
discrepancies to resolve with tests: the README documents `repeat_type` as
optional with default `repeat`, while ADD_SCHEDULE_SCHEMA makes it required;
the README states that `edit` only changes provided parameters, while
EDIT_SCHEDULE_SCHEMA defaults `start_date` and `end_date` to None.
`remove` deletes the schedule and its entity. `copy` duplicates a schedule
under a new name and token.

FR-10 Persistence. Schedules persist in `.storage/scheduler.storage`.
Entities are recreated from the file on (re)start.
`scheduler.reload_storage` reloads the file from disk. Format changes
require a store version bump with a migration. Acceptance: a restart
recreates the same entities.

FR-11 Websocket API. The component exposes websocket commands, consumed by
the scheduler card, to read and mutate schedule configurations
(websockets.py).

FR-12 Logbook. Schedule triggers are observable in the logbook
(logbook.py).

## Data model

Schedule record (reconstructed; verify against store.py before relying on
it in tests): schedule_id, name, enabled, weekdays, start_date, end_date,
timeslots[{start, stop, conditions[{entity_id, value, attribute,
match_type}], condition_type, track_conditions, actions[{entity_id,
service, service_data}]}], repeat_type, tags.

## Non-functional requirements

NFR-1 Scheduler card compatibility. A schedule consists of either a single
timeslot with only `start`, or of timeslots which all have `start` and
`stop`, non overlapping and not relative to the sun; conditions are the
same for all timeslots; the actions list holds a single service/service_data
combination (multiple actions only differ in entity_id). The card performs
part of the validation; the schemas validate the rest.

NFR-2 Platform constraints. Home Assistant >= 2024.11.0; the component
lives entirely in custom_components/scheduler/ and is installed through
HACS or manual copy.

NFR-3 Time correctness. Times are evaluated in the configured HA timezone,
including DST transitions and midnight-crossing timeslots.

NFR-4 Optional integrations. Missing optional dependencies (workday
sensor, sun) must not break setup and must not silently disable tracking
(regression class of #557).

NFR-5 Input validation. All service payloads and websocket payloads are
validated by the voluptuous schemas; invalid payloads are rejected without
partial application.

NFR-6 Storage integrity. Store migrations are idempotent; a corrupted or
outdated store file must not crash startup.

## Acceptance criteria summary

The regression test suite must cover, at minimum, one functional test of
the setup and configuration flow (integration setup, schedule creation,
entity behaviour, removal: FR-1, FR-2, FR-9), plus critical tests for
FR-3..FR-11 and the NFRs above. The TODO issue in the issue tracker
  carries the current test backlog; PLAN.md the phasing.

## Out of scope

- The weekday-mask evaluation for future days (issue #382).
- The Lovelace scheduler card and the workday integration themselves.
- Re-specification of the service interface: the schemas are the
  implemented contract; discrepancies are tracked, not silently changed.
