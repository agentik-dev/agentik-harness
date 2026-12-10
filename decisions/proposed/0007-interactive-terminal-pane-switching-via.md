---
adr: 7
title: Interactive terminal pane switching via agentik harness session
status: proposed
area: Architecture
date: 2026-12-06
source: the owner's answer to decision 7, owner answer in sitting 2026-12-05-3 (design/46 choice 2)
---
# ADR 7: Interactive terminal pane switching via agentik harness session

## Context
(2026-12-06; the owner's answer to decision 7, owner answer in sitting 2026-12-05-3 (design/46 choice 2))

The owner works in one terminal tab, so a handover must land the successor in that same tab, and a session started without the wrapper still needs one line to reach it. Evidence: `SessionSupervisor` in `session_loop.py` starts `agy` by `subprocess.Popen` with the terminal's own streams, and `_loop` hops to `strip_pinning_flags(args) + ["-r", succ]` when `agy` exits 0 and its meter names a `successor_cid`, within `may_rotate`'s `max_rotations_24h` (12) cap; `wait_child` ends `agy` only under `--auto-rotate` or `context.auto_rotate_tui`. Without the wrapper, `handover_segment` in `statusline.py` renders `HANDED -> agy -r <successor[:8]>` and `_handover_callout` in `hooks.py` gives the paste line of `successor_attach_command`. This repo writes the meter the observer reads; what the observer shows is not in this repo.

## Decision
- 7.1 With the host `agy`, `agentik harness session` MUST run `agy` as a child process on the terminal's own stdin, stdout and stderr, with no PTY copy loop.
- 7.2 `SessionSupervisor` MUST start `agy -r <successor_cid>` in the same terminal when `agy` exits 0 and its meter names a `successor_cid`, unless `may_rotate` refuses the hop.
- 7.3 `SessionSupervisor` MUST NOT end a running `agy` to switch conversations unless `--auto-rotate` or `context.auto_rotate_tui` is set.
- 7.4 `handover_segment` MUST render `HANDED -> agy -r <successor[:8]>` when the meter names a `successor_cid` and `is_interactive_wrapper` is false.
- 7.5 `_handover_callout` MUST give a session without the wrapper the paste line `cd <repo> && agy -r <successor_cid>` from `successor_attach_command`.

## Consequences
A contributor who changes the hop keeps the switch in the same tab on a clean exit and keeps the paste line identical in the status bar, the hook callout and `respawn`'s output.

## Coverage
- 7.1 to 7.5: agentik harness session runs agy directly on the terminal and re-attaches the same pane to agy -r <successor_cid> on clean /exit by default (--auto-rotate opts into idle auto-switching), while bare agy invocations surface cd <repo> && agy -r <successor_cid> in the status bar and observer.
