# Handoff

<!-- decisions: build order -->
## Build order

| # | item | level | repo | where | state |
|---|---|---|---|---|---|
| 2 | `cx1-ephemeral-respawn`: out-of-tree XDG handover fallback, `--mode interactive\|unattended`, `successor_cid` in `meter.json`, and statusline indicator | S3 | harness | `conversations_client.py`, `statusline.py`, `cli.py`; hq `design/46` §4.2 | open (decisions 6, 7, 8 recorded) |
| 3 | `cx2-stop-handover`: at-most-once `Stop` handover trigger, `/swarm` 245K cutoff and 450K drain guard, stale-schedule stop, and `run-bounded` | S3 | harness | `hooks.py`, `agy_assets.py`, `cli.py`; hq `design/46` §4.2 | open (depends on row 2) |
| 4 | `cx3-session-wrapper`: `agentik harness session` TTY supervisor switching the pane to `agy -r <successor_cid>` on `/exit` (`--auto-rotate` optional) | S3 | harness | `session_loop.py`, `cli.py`; hq `design/46` §4.2 | open (depends on row 2) |
