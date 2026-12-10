---
adr: 8
title: Multi-wave /swarm coordinator rotation at wave boundaries
status: imported
area: Architecture
date: 2026-12-06
source: the owner's answer to decision 8, owner answer in sitting 2026-12-05-3 (design/46 choice 3)
---
# ADR 8: Multi-wave /swarm coordinator rotation at wave boundaries

## Context
(2026-12-06; the owner's answer to decision 8, owner answer in sitting 2026-12-05-3 (design/46 choice 3))

## Decision
- 8.0 While /swarm workers are active, Stop suppresses handover under a 450,000-token drain cap so live workers are never orphaned; past 245,000 tokens (70%), the coordinator finishes landing and closing the active wave, records wave state and charter, and spawns a fresh coordinator conversation for the next wave without compacting.

## Consequences
