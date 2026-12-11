# Sitting 2026-12-11-2: hr1-spec-revisions, the spec tool's waiting revisions in status

| item | value |
|---|---|
| goal | `status` and `status --check` read `agentik-spec status --check --json` and show each requirements revision that waits for its intake (packet hr1-spec-revisions, R1 to R10) |
| budget | builder, about 90 tool calls |
| pin | main `6efe13f` (0.4.9) |
| window | 1000k |
| agents | 0 |

## Done-ness
- [x] the packet committed, and its section 3 heading corrected in a second commit
- [x] the tests of A2 and A6, red at the pin (230dea7)
- [x] R1 to R8: public.json's reads, the full read, the screen, the check form, the catalogue; the one test that pinned `reads` (test_suite_plane's spec registration) now pins `spec: [revisions]`; the pin's `status --check` with any watcher raised UnboundLocalError (a local `rows` list), fixed by a rename
- [x] the remaining tests, A3 to A5 and A7 to A12, 13 tests green under 3.9 and 3.12.7; a revisions read that ran makes the owner part read (partial at least), so the screen draws `not counted` (A4)
- [x] R9: two wish-list rows, n26 and n27, after n25
- [x] R10: 0.5.0 (plugin.json and `agentik_harness.VERSION`, as 0.4.9's commit moved both) and HANDOFF row 6, the last commit under `plugin/`
- [ ] the full check queued through the gate

## Handover
- none yet

## Waits on the owner
- none

## Next act
The full check through the gate.

## Exit
open
