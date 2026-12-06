# Decisions for the owner

## Decided without asking

- 2026-12-05: Use a stdlib-only YAML subset parser (`yaml_lite.py`) so hooks run on macOS system Python 3.9 without requiring a virtualenv or external package.
- 2026-12-06: (coordinator ruling on the cx2 review) A `/swarm` worker conversation, one with board `[swarm]` wakeups and no roster of its own, never auto-hands-over; at RESPAWN it is told once per wakeup to post its state to the board and ask the coordinator for a replacement, and board wakeups are exempt from the stale-wakeup terminate rule.
- 2026-12-06: (cx2) A live `/swarm` wave past the 450K drain cap no longer suppresses Stop: the handover turn records the live workers and kills them first. A new wave refused past the 245K cutoff marks the conversation a coordinator, so Stop hands over at that boundary.
- 2026-12-06: (coordinator landing ruling) The context-rotation work lands on `main` as one squash commit at version `0.2.3`, as the owner asked; branch `cx-four-layer-context` keeps the per-slice history, where review fixes moved the version through `0.2.3-rc.1` to `0.2.6` because `scripts/plugin-version-check` needs a bump on every commit that touches `plugin/`.

## Answered

- 6. At-most-once Stop handover and XDG fallback for interactive tabs: Warm a parked successor (2026-12-06; owner answer in sitting 2026-12-05-3 (design/46 choice 1))
- 7. Interactive terminal pane switching via agentik harness session: Switch pane on /exit (2026-12-06; owner answer in sitting 2026-12-05-3 (design/46 choice 2))
- 8. Multi-wave /swarm coordinator rotation at wave boundaries: Rotate between waves (2026-12-06; owner answer in sitting 2026-12-05-3 (design/46 choice 3))
