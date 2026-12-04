# PLAN: regression test expansion

Phase 0 - test infrastructure (delivered)

- pytest configuration (pyproject.toml), CI workflow running the suite on
  every push and pull request (.github/workflows/test.yaml), first
  regression tests: tests/test_actions.py, tests/test_unload.py and
  tests/test_workday_init.py (regression test for #557).
- Done: delivered with #557. Deliberately left: coverage reporting; the
  pinning strategy for pytest-homeassistant in CI.

Phase 1 - functional setup and configuration flow (FR-1, FR-2, FR-9)

- One end-to-end functional test covering: integration setup, schedule
  creation, entity and state behaviour, edit, disable/enable, removal.
- Service schema validation tests: invalid payloads rejected (NFR-5).
- Acceptance: tests pass against the HA test instance provided by
  pytest-homeassistant; the functional test fails if setup, creation or
  removal breaks; security pass closed (schemas reject invalid input, no
  partial application).

Phase 2 - timing and behaviour (FR-3..FR-8)

- Condition evaluation, workday/weekend arming with a present workday
  sensor, repeat types, sun-relative times, date window, and the edit
  semantics including the two README/schema discrepancies of FR-9.
- Acceptance: each behaviour covered by a test that fails on a regression
  of that behaviour; security pass closed (condition values and service
  data handled as data, never evaluated).

Phase 3 - persistence, restart and APIs (FR-10..FR-12, NFR-3, NFR-6)

- Storage round-trip across a restart, reload_storage, a store migration
  test for the next format bump, websocket and logbook coverage.
- Acceptance: the restart test proves recreation of entities from storage;
  the migration test migrates the previous store version; security pass
  closed.

Later / on demand

- Coverage tooling in CI, DST-transition suite, schema fuzzing.

The TODO issue in the issue tracker holds the concrete steps in
progress, including the current test backlog for the phases above.
