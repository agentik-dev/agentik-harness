# Sitting 2026-12-10-1: cw2a-suite-rows, the suite's low-hanging wish-list rows

| item | value |
|---|---|
| goal | the shared wish-list rows n233 and n291 to n320, triaged; the small ones built in `plugin/lib/agentik_suite/` and its tests |
| budget | builder, about 80 tool calls |
| pin | main `709afc7` (0.4.4) |
| window | 1000k |
| agents | 0 |

## Done-ness
- [x] the sitting's page written at open: this file
- [ ] n300: a failed uninstall's `ran:` row in remove's close is marked failed, held by a test
- [ ] n302: a child's line of escape sequences alone is not its last line, held by a test
- [ ] n305: the five dead `doctor.records.*` keys gone from `messages.md`, held by a test
- [ ] n315: a marketplace part in another case is compared with the public name case-folded
- [ ] n319, n320: `inbox`'s `--pick=x` named whole; `inbox answer`'s empty value read as none
- [ ] n299: `prog.typed_starts`, the one public answer `Command.by_door` reads
- [ ] the version moves to 0.4.5; tests green on 3.15 and /usr/bin/python3; lint, doclint, hygiene clean
- [ ] the full check queued through the gate after the last commit

## Handover
- A small change (suite entry 17): no packet; each row's verdict and reason live in the build's record.
- The page is named `2026-12-10-1-cw2a-suite-rows.md`, since another builder works in this repo beside this row.

## Waits on the owner
- none

## While waiting
- none

## Next act
Commit each row, then the version and the gate.

## Exit
open
