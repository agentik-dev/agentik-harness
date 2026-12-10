---
adr: 1
title: Commit by explicit path
status: imported
area: Every session
date: 2026-12-05
source: sitting 2026-12-05-1
---
# ADR 1: Commit by explicit path

## Context
(2026-12-05; sitting 2026-12-05-1)

## Decision
- 1.0 Stage and commit named files only, never `git add -A`, `git add -u`, `git commit -a`, or `--amend`, and never push without the owner's word.

## Consequences
