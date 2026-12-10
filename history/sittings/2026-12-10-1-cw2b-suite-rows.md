# Sitting 2026-12-10-1: cw2b-suite-rows, commons' wish-list rows n321 to n348 triaged and the small ones built in the suite's code

| item | value |
|---|---|
| goal | commons' rows n321 to n348: the small ones on `plugin/lib/agentik_suite/` built with a test red at the pin, the rest left with a reason |
| budget | builder, about 80 tool calls |
| pin | main `709afc7` |
| window | 1000k |
| agents | 0 |

## Done-ness
- [x] the sitting's page written at open: this file
- [x] triage: rows on commons' own files, gone code, decided behaviour and outside races left with a reason
- [x] init.py rows: n341, n342, n343, n345, n346, n347 held by tests; n344 left
- [x] inbox.py rows: n322, n323 held by tests
- [x] issues.py rows: n330, n332 held by tests; n331 left
- [x] tests green on 3.12, 3.15 and /usr/bin/python3; lint and doclint clean
- [ ] the version move (outside this row's files, see the handover); the full check queued

## Handover
- A small change (suite entry 17): no packet; the rows and their reasons live in the build's record.
- The page is named for the row, since another row works beside this one on 2026-12-10.
- decide, owner: the coordinator (consumer: the landing). `plugin-version-check` is red until the version moves from 0.4.4: `plugin/.claude-plugin/plugin.json` and `VERSION` in `plugin/lib/agentik_harness/__init__.py`, which two tests hold equal; that file is outside this row's files, and the row beside this one moves the same line, so the second to land takes the next patch.
- n341's choice: SIGINT and SIGTERM are blocked (held, then delivered) across `mkdtemp`, not ignored, so a signal there still ends init after the stage is removed.
- n323's choice: `tools.run_all` gains an optional `drop` keyword (keys whose stdout is read and thrown away); with no `drop` the call is as it was.
- n330, n332: two new messages in `agentik_term/messages.md`, `err.issues.write.posted` and `err.issues.closed`, each exit 1.

## Waits on the owner
- none

## While waiting
- none

## Next act
Review 1 of the branch, after the version moves; a red check goes to a fix round.

## Exit
closed: n322, n323, n330, n332, n341 to n343, n345 to n347 built with tests; the rest left with reasons; the version move owed to the coordinator; the full check queued through the gate
