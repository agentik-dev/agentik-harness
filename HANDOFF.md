# Handoff

<!-- decisions: build order -->
## Build order

| # | item | level | repo | where | state |
|---|---|---|---|---|---|
| 2 | `cx1-ephemeral-respawn`: out-of-tree XDG handover fallback, `--mode interactive\|unattended`, `successor_cid` in `meter.json`, and statusline indicator | S3 | harness | `conversations_client.py`, `statusline.py`, `cli.py`; hq `design/46` §4.2 | done (branch `cx-four-layer-context` at 0becd18 + dcd5f10, verifier pass) |
| 3 | `cx2-stop-handover`: at-most-once `Stop` handover trigger, `/swarm` 245K cutoff and 450K drain guard, stale-schedule stop, and `run-bounded` | S3 | harness | `hooks.py`, `agy_assets.py`, `cli.py`; hq `design/46` §4.2 | done (branch `cx-four-layer-context` at 48e808c + 82c4f41, 33be78b, 2c78245; verifier pass) |
| 4 | `cx3-session-wrapper`: `agentik harness session` TTY supervisor switching the pane to `agy -r <successor_cid>` on `/exit` (`--auto-rotate` optional) | S3 | harness | `session_loop.py`, `cli.py`; hq `design/46` §4.2 | done (branch `cx-four-layer-context` at 32a915c + 45213af; verifier pass) |
| 5 | `cx1-ephemeral-respawn`: respawn's remaining gaps against the owner's answers (design/46 §4.1a): R1 the interactive paste line's `-i` is the successor's orient-and-park prompt; R2 the unspawned fallback orients and parks in interactive mode, keeps `Read <path> and continue` in unattended, and an HTTP protocol error is a reported failure; R3 `context.auto_handover_interactive` defaults to true, so every interactive tab hands over at RESPAWN unless it is set false | S3 | harness | `conversations_client.py`, `hooks.py`, `yaml_lite.py`; hq `design/46` §4.1a | built on branch cx1-ephemeral-respawn |
