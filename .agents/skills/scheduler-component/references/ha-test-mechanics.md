# Verified pytest-homeassistant test mechanics

Findings verified against the Home Assistant dev tree through the
unpinned pytest-homeassistant package and by the passing suite in
tests/. Read before writing or debugging tests in this repository.

## Freezer (freezegun)

- The freezer fixture patches time.time AND time.monotonic, so
  hass.loop.time() follows the frozen clock as well.
- Advance with freezer.move_to(...) or freezer.tick(...); both clocks
  advance together.
- After advancing, call async_fire_time_changed(hass) with NO datetime
  argument: it fires the loop TimerHandles whose when() is at or before
  the moved frozen time. Never pass an explicit datetime while the
  freezer is active (the mock offset is computed against frozen
  time.time(), and past or future dates behave unexpectedly).
- Never move the freezer backward: nothing fires, pending timers linger
  and verify_cleanup reports a lingering timer. The sensitive one is the
  startup timer (async_call_later(10) in SchedulerCoordinator
  handle_startup); any forward move of 10 s or more fires it.

## Entity registry (HA 2026)

- An entity's explicit entity_id is only a suggested object id; the
  entity platform overwrites entity.entity_id with the registry
  entry's ID.
- registry.async_remove(entity_id) pops the entry synchronously into
  deleted_entities; a later async_get_or_create with the SAME unique_id
  RESTORES the deleted entry with its OLD entity_id. A rename (remove +
  recreate, same unique_id) therefore updates the entity in place and
  keeps the old entity_id.
- registry.async_update_entity(entity_id, *, new_entity_id=...) takes
  the ENTITY_ID, not the registry entry UUID (passing the UUID raises
  KeyError).
- The registry platform is the integration domain (scheduler), not
  "schedule".

## Store and mock storage

- hass_storage[key] is a dict envelope: {"version": n, "data": {...}}.
- Store.async_load returns the PENDING in-memory data when a delayed
  save is pending (async_delay_save); it reads the mock storage only
  when no save is pending. A reload therefore cannot observe external
  storage changes while a save is pending.
- Flush a delayed save with freezer.tick(11) plus
  async_fire_time_changed(hass); the write overwrites the key with the
  JSON envelope {"version", "minor_version", "key", "data"}.

## Component timer semantics

- next_timeslot arms only SLOT STARTS; async_start_timer arms the
  closest of [current slot end, next slot start].
- The state attribute "next_trigger" is the NEXT SLOT START, not the
  armed timestamp: a slot end armed earlier than the next start is not
  reflected in it.
- A slot stop "00:00" is stored as entered, not normalized to
  "00:00:00", so current_timeslot's unwrap_end_of_day never matches
  it: a midnight slot end is computed as next-day 00:00 and the slot
  stays active across midnight.

## CI monitoring from an agent environment

- The workflow runs pytest on the current Python with the unpinned
  pytest-homeassistant package; failing tests are reported as workflow
  annotations (at most 10 summary lines) and in the run log.
- To read the check runs from outside a developer clone, open a draft
  pull request inside the fork (base main, head the work branch) and
  read its check runs; wait roughly 150 to 170 seconds after a push
  before reading.
- Stored schedule IDs are secrets.token_hex(3): 6 hexadecimal
  characters.
