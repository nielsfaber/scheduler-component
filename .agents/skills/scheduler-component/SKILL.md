---
name: scheduler-component
description: Working conventions for the scheduler-component Home Assistant
  custom component (time-based schedules with a switch entity per schedule).
  Load before any work on this repository: specification location, the
  TODO issue and PLAN.md discipline, running the test suite, commit and
  push discipline, issue tracker usage and the definition of done.
---

# Working conventions for scheduler-component

Load and follow this file before touching anything in this repository.

## Locations

- Specification (single source of truth): docs/SPECIFICATION.md. Never
  build a feature that is not in it; when the scope changes, update it in
  the same commit as the code, with the FR number in the commit message.
- Plan and phasing: PLAN.md, with a short "Done" paragraph appended under
  each item as it is delivered.
- Steps in progress: the repository's TODO issue in the issue tracker
  (owned by its creator, never closed). Update it after each completed
  step, not at the end of the session; mark done items as checked.
  Only the issue owner can edit the body, so reservations are
  comments: a comment line `- [ ] Reserved: DESCRIPTION` reserves
  that item to the comment author. An agent must not start a reserved
  item, nor any item of a TODO issue owned by another user, unless
  the first line of the issue says "Multi-user TODO list".
  Anything not yet actionable goes to its own issue.
- CI: .github/workflows/test.yaml (pytest on every push and pull request);
  pytest configuration in pyproject.toml; local test dependencies in
  requirements_test.txt.
- Component code: custom_components/scheduler/ (domain `scheduler`).

## Pinned references

- Home Assistant minimum: 2024.11.0 (hacs.json). The CI suite installs the
  unpinned pytest-homeassistant package, which tracks current HA dev; the
  local suite from requirements_test.txt pins its own dependency set.
- Component version: VERSION in custom_components/scheduler/const.py must
  match custom_components/scheduler/manifest.json in the same commit.
- Tests run against a real Home Assistant test instance provided by
  pytest-homeassistant. Do not mock HA core helpers beyond the fixtures
  the plugin provides.

## Commit discipline

- Factual commit messages, referencing the FR number of the change when
  applicable. When work happens outside a developer clone (agent
  environment), push through the repository hosting API and verify the
  pushed content byte for byte after every push (compare the reported blob
  SHA with the locally computed one); binary or non-ASCII content is pushed
  base64-encoded by the machine that pushes, never retyped.
- Never leave completed work uncommitted "because it is only
  documentation": specification, plan, TODO and code all land in commits.
- Build and push in the same turn: when a change involves a build or a
  generated artifact, run it and push its output in the same turn as the
  change itself.

## Repo hygiene (.gitignore)

- Any file downloaded or generated for testing or CI is added to
  .gitignore. Current entries: report, __pycache__/, *.py[cod]. The check:
  `git status` stays clean after a full local test run; an untracked
  residue means the .gitignore entry is missing.

## Action log

- One entry per session (date, actor, goal, actions, files and objects
  touched, decisions, open questions, next step) in an append-only log
  kept outside this repository (for example a project wiki page or the
  contributor's own notes). Never rewrite or delete a past entry. Update
  it at the end of each session.

## Issues / work items

- Any problem or task not tracked in the TODO issue or PLAN.md becomes a
  GitHub issue with a short factual title and labels (bug, feature,
  spec, infra, security, question). When picked up, mirror it as an item
  in the TODO issue and reference the issue number in commits. A
  security finding is an issue with the security label, never a code
  comment that silently documents a weakness.

## Sub-agents

- Bounded written objectives (files, sections, checks); each sub-agent
  follows these same conventions and the main agent consolidates,
  commits and writes the action log entry; the action log states which
  sub-agent produced what.

## Development constraints (quick reference)

- All component code stays in custom_components/scheduler/; never patch
  Home Assistant core at runtime.
- Every change to a service schema lands as a matching change in
  services.yaml and README.md in the same commit.
- A change to the stored schedule format bumps the store version in
  store.py with a migration, plus a test that migrates the previous
  version.
- Version bumps in const.py and manifest.json in the same commit; the
  hacs.json HA minimum moves only deliberately.
- Every bug fix lands with a regression test in tests/ that fails on the
  unfixed code.
- Times are evaluated in the HA configured timezone; tests must not
  depend on the machine timezone.
- Optional dependencies (binary_sensor.workday_sensor, sun.sun) may be
  absent at startup; the component must install its trackers anyway and
  degrade with a warning (see PR #557 for the regression class).

## Definition of done

- The specification and plan exist and are committed, and the TODO issue
  exists in the issue tracker; the pipeline is green end to end; the work
  is committed and pushed, completed steps checked off in the TODO issue,
  the action log entry appended; follow-up work is in the TODO issue,
  PLAN.md or filed as an issue.
- The tests of the delivered change ran with the task: the new or changed
  behaviour is covered by a test that fails without it, the full local
  test run passes and the CI tests are green. A red or missing test is a
  fix or a tracked issue; "it works" is not "it is tested".
- The security audit of the delivered surface ran with the task: what
  the change exposes, who may reach it, who must not (verified as a
  failing forbidden case), inputs validated by the schemas, outputs
  escaped. Its findings are a fix or a tracked issue; "it works" is not
  "it is safe".

## References

- references/ha-test-mechanics.md: verified pytest-homeassistant and
  Home Assistant test-instance mechanics (freezer pattern, entity
  registry, mock storage, component timer semantics, CI monitoring).
  Read it before writing or debugging tests in tests/.
