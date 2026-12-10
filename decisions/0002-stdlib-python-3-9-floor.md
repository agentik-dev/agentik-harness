---
adr: 2
title: Stdlib Python 3.9 floor
status: imported
area: Architecture
date: 2026-12-05
source: design/44 ruling 1
---
# ADR 2: Stdlib Python 3.9 floor

## Context
(2026-12-05; design/44 ruling 1)

## Decision
- 2.0 Everything under `plugin/` runs on the macOS system Python 3.9 standard library with zero external packages so hooks execute in milliseconds on a bare checkout or frozen launcher.

## Consequences
