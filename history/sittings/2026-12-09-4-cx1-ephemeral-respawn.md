# Sitting 2026-12-09-4: cx1-ephemeral-respawn, respawn's remaining gaps against the owner's answers

| item | value |
|---|---|
| goal | the interactive paste line and fallback carry the orient-and-park prompt; every interactive tab hands over at RESPAWN unless `context.auto_handover_interactive: false` |
| budget | builder, about 80 tool calls |
| pin | main `69e1480` |
| window | 1000k |
| agents | 0 |

## Done-ness
- [x] the sitting's page written at open: this file; the packet `design/packets/cx1-ephemeral-respawn.md`
- [x] R1: the interactive paste line's `-i` is the successor's `initial_prompt`
- [x] R2: the fallback by mode; `HTTPException` caught
- [x] R3: `auto_handover_interactive: true` by default; `bare-interactive` gone
- [x] R4: version 0.4.0; one HANDOFF row
- [x] tests red at the pin and green; doclint, hygiene clean; the full check queued through the gate after this commit

- [x] fix 1 (review 1): F1 [x], F2 [x], F6 [x], F5 [x], F4 [x]; tests, lint, doclint, hygiene clean; the check queued after this commit

## Handover
- open by level: S3 review of fix 1; F3 goes to the observer at the landing, F7 needs nothing
- Version 0.4.1 after fix 1: plugin-version-check reads any plugin/ change after the commit that set 0.4.0 as red, and the harness has no stamp target. The landing may renumber it.
- The notice under an explicit false no longer asks for a missing charter: it is passive wherever `evaluate_stop_handover` returns `opt-out`, charter or not.
- decide, owner: the observer's session (consumer: `unspawned_line` in the observer's verdict). It builds its own `Read <path> and continue`; it should print the meter's `fallback_command` when that is a string.
- The page is named `2026-12-09-4-cx1-ephemeral-respawn.md`, after rows hw1-harness-wish and cw1b-suite-in-harness, which work beside this one.

## Waits on the owner
- none

## While waiting
- none

## Next act
Review 2 of this row; then the landing at 0.4.1 (above main's, or the next minor if main has moved).

## Exit
closed: R1 to R4 and fix 1 (F1, F2, F4 to F6) built; the full check queued through the gate
