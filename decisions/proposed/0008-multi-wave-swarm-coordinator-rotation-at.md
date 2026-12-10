---
adr: 8
title: Multi-wave /swarm coordinator rotation at wave boundaries
status: proposed
area: Architecture
date: 2026-12-06
source: the owner's answer to decision 8, owner answer in sitting 2026-12-05-3 (design/46 choice 3)
---
# ADR 8: Multi-wave /swarm coordinator rotation at wave boundaries

## Context
(2026-12-06; the owner's answer to decision 8, owner answer in sitting 2026-12-05-3 (design/46 choice 3))

A `/swarm` coordinator that hands over while its workers run would orphan them, so it rotates at a wave boundary, and a hard drain cap bounds how long live workers can hold it. Evidence: `_ctx_thresholds` in `hooks.py` reads `context.swarm_wave_cutoff_pct` (default 0.70, 245,000 tokens of the 350000 ceiling) and `context.swarm_drain_ceiling_tokens` (default 450000); `evaluate_stop_handover` returns `swarm-active`, `wave-boundary` or `drain-cap`; `_guard_swarm_call` denies a `swarm` `add` past either mark unless `AGENTIK_ALLOW_SWARM_WAVE=1`; `_swarm_notices` tells the coordinator to land the active wave; `build_handover_instruction` asks for `wave-state.json` and `respawn --state`.

## Decision
- 8.1 `evaluate_stop_handover` MUST NOT fire while the meter's `swarm_active` holds and its tokens are below `context.swarm_drain_ceiling_tokens`, 450000 when unset.
- 8.2 `_guard_swarm_call` MUST deny a `swarm` `add` with an empty roster once the tokens reach `context.swarm_wave_cutoff_pct` of the ceiling, 0.70 (245,000 tokens) when unset.
- 8.3 `_guard_swarm_call` MUST deny every `swarm` `add` once the tokens reach `context.swarm_drain_ceiling_tokens`.
- 8.4 `_swarm_notices` MUST tell a coordinator whose `swarm_active` holds past the wave cutoff to finish and land the active wave and kill its workers before the next wave.
- 8.5 `evaluate_stop_handover` MUST fire for a coordinator (`swarm_waves` above 0 or `swarm_wave_denied`) with `swarm_active` unset once its tokens reach the wave cutoff, when the turn passes the idle, latch and opt-out predicates.
- 8.6 `evaluate_stop_handover` MUST fire with the trigger `drain-cap` when `swarm_active` holds and the tokens reach both the respawn mark and `context.swarm_drain_ceiling_tokens`, when the turn passes the idle, latch and opt-out predicates.
- 8.7 `build_handover_instruction` MUST tell a coordinator's handover turn to write `wave-state.json` in its `session_dir` with `epoch`, `completed_waves`, `repo_heads`, `remaining_waves` and `open_decisions`.

## Consequences
A contributor who changes the swarm flow keeps the guard, the notices and the Stop predicates on the same two marks, so a coordinator is never told to rotate where Stop would refuse it.

## Coverage
- 8.1 to 8.7: While /swarm workers are active, Stop suppresses handover under a 450,000-token drain cap so live workers are never orphaned; past 245,000 tokens (70%), the coordinator finishes landing and closing the active wave, records wave state and charter, and spawns a fresh coordinator conversation for the next wave without compacting.
