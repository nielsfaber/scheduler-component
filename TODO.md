# TODO: regression test expansion

Steps in progress, in priority order. Purge each step once its test
lands; completed work lives in the git history. FR and NFR numbers refer
to docs/SPECIFICATION.md, phase numbers to PLAN.md.

1. tests/test_functional_setup.py - phase 1 - FR-1, FR-2, FR-6, FR-9
   One functional test of the setup and configuration flow: set up the
   integration from a config entry, create a schedule with
   scheduler.add (daily, one timeslot, repeat), assert the
   switch.schedule_<token> entity exists with the expected name and
   attributes (weekdays, actions, next_trigger), edit it with
   scheduler.edit and assert the update, turn it off and on through the
   switch, run scheduler.run_action and assert the action service was
   called, then scheduler.remove and assert entity and store entry are
   gone. Pitfall: the coordinator waits 10 seconds after startup before
   becoming ready and dispatching EVENT_STARTED (async_call_later in
   SchedulerCoordinator.__init__); advance the clock or wait for the
   started event before asserting on timers.

2. tests/test_service_schemas.py - phase 1 - FR-9, NFR-5
   Schema validation: invalid time (const.validate_time), unknown
   weekday, invalid repeat_type, empty timeslots list and invalid date
   format are rejected by scheduler.add; scheduler.edit, scheduler.remove
   and scheduler.copy with an unknown entity_id raise vol.Invalid
   ("Entity not found"). Cover the two README/schema discrepancies: add
   without repeat_type (schema requires it, README documents a default)
   and edit omitting start_date/end_date (schema defaults both to None,
   README states omitted values are kept). Pin the implemented behaviour
   and open an issue if a stored value is cleared unexpectedly.

3. tests/test_timer.py - phase 2 - FR-3, FR-4, NFR-3
   TimerHandler: single-timeslot schedule triggers at start
   (async_track_point_in_time), multi-timeslot schedules pick the slot
   overlapping now and fire at the slot end, midnight-crossing stop
   times, date window (start_date in the future delays the first
   trigger, end_date in the past leaves no next_trigger), next_trigger
   computed in the configured HA timezone (set an explicit test
   timezone, never rely on the machine timezone).

4. tests/test_sun_times.py - phase 2 - FR-3, NFR-4
   Sun-relative times: with a sun entity carrying next_rising and
   next_setting, next_trigger is computed from the sun offset and
   recomputed when the sun entity updates (sun tracker installed);
   an absent sun entity degrades with a warning while tracking is still
   installed (regression class of #557, mirror test_workday_init.py).

5. tests/test_workday_schedules.py - phase 2 - FR-4, FR-5
   Workday/weekend schedules with a present workday sensor: the schedule
   arms per the sensor state, and flipping
   binary_sensor.workday_sensor re-arms the timers
   (EVENT_WORKDAY_SENSOR_UPDATED end-to-end, going beyond the
   initialization regression test).

6. tests/test_conditions.py - phase 2 - FR-7
   Condition evaluation: match types is, not, below and above (on state
   and on attribute values), condition_type and/or, track_conditions
   re-queueing the actions once conditions become valid, run_action
   with skip_conditions bypassing validation, and an unavailable target
   entity (entity_is_available) blocking execution.

7. tests/test_repeat_types.py - phase 2 - FR-8, FR-2
   Repeat behaviour: repeat re-arms, single removes the schedule after
   triggering, pause leaves it turned off; the triggered entity resets
   after 1 minute (STATE_COMPLETED handling in switch.py).

8. tests/test_persistence.py - phase 3 - FR-10, NFR-6
   Storage round-trip: save, mock restart, entities recreated from
   scheduler.storage; scheduler.reload_storage drops stale entities and
   dispatches EVENT_ITEM_CREATED for stored schedules; time_shutdown: a
   schedule that should have fired while HA was down triggers after
   restart (the coordinator reads store.async_get_time_shutdown at
   setup to detect the missed interval).

9. tests/test_store_migrations.py - phase 3 - NFR-6
   Store migrations: v1 data and v2 data migrate to the current
   STORAGE_VERSION (3) without losing schedules
   (MigratableStore._async_migrate_func); config entry migration from
   version 1 to 2 (async_migrate_entry).

10. tests/test_websockets.py - phase 3 - FR-11
    Websocket commands: get schedules, get schedule item, get tags, and
    subscribe_updates events on add, edit and remove; tag assignment
    reflected in the entity attributes.

11. tests/test_entity_id_change.py - phase 3
    Renaming an entity referenced in a schedule updates the stored
    timeslots (EVENT_ENTITY_REGISTRY_UPDATED handling in the
    coordinator).

Later / on demand (not yet actionable, do not start): coverage
reporting in CI, further logbook assertions beyond test_actions.py,
the legacy HTTP API views in websockets.py (SchedulesListView and
related).
