---
adr: 7
title: Interactive terminal pane switching via agentik harness session
status: imported
area: Architecture
date: 2026-12-06
source: the owner's answer to decision 7, owner answer in sitting 2026-12-05-3 (design/46 choice 2)
---
# ADR 7: Interactive terminal pane switching via agentik harness session

## Context
(2026-12-06; the owner's answer to decision 7, owner answer in sitting 2026-12-05-3 (design/46 choice 2))

## Decision
- 7.0 agentik harness session runs agy directly on the terminal and re-attaches the same pane to agy -r <successor_cid> on clean /exit by default (--auto-rotate opts into idle auto-switching), while bare agy invocations surface cd <repo> && agy -r <successor_cid> in the status bar and observer.

## Consequences
