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
- [ ] the tests of A2 and A6, red at the pin
- [ ] R1 to R8: public.json's reads, the full read, the screen, the check form, the catalogue
- [ ] the remaining tests, green under 3.9 and 3.12
- [ ] R9: two wish-list rows
- [ ] R10: 0.5.0 and one HANDOFF row, the last commit under `plugin/`
- [ ] the full check queued through the gate

## Handover
- none yet

## Waits on the owner
- none

## Next act
The tests of A2 and A6, shown red at the pin.

## Exit
open
