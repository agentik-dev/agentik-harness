---
adr: 5
title: Non-destructive Claude Code coexistence
status: imported
area: Architecture
date: 2026-12-05
source: design/44 ruling 4
---
# ADR 5: Non-destructive Claude Code coexistence

## Context
(2026-12-05; design/44 ruling 4)

## Decision
- 5.0 `sync` writes Antigravity customizations under `~/.gemini/config/plugins/agentik-agy/` and Auggie rules under `.augment/rules/`, leaving installed Claude Code plugins untouched unless explicitly requested.

## Consequences
