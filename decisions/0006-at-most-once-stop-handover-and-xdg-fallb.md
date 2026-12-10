---
adr: 6
title: At-most-once Stop handover and XDG fallback for interactive tabs
status: imported
area: Architecture
date: 2026-12-06
source: the owner's answer to decision 6, owner answer in sitting 2026-12-05-3 (design/46 choice 1)
---
# ADR 6: At-most-once Stop handover and XDG fallback for interactive tabs

## Context
(2026-12-06; the owner's answer to decision 6, owner answer in sitting 2026-12-05-3 (design/46 choice 1))

## Decision
- 6.0 When a non-swarm Antigravity turn ends idle at RESPAWN (315,000 tokens), Stop triggers at most one latched handover turn that updates the sitting charter when present or writes an out-of-tree handover file under XDG_STATE_HOME, spawning an orient-and-park successor for interactive tabs and an autonomous Next-act successor for unattended loops.

## Consequences
