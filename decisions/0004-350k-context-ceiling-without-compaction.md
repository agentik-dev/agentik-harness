---
adr: 4
title: 350K context ceiling without compaction
status: imported
area: Architecture
date: 2026-12-05
source: design/44 ruling 3
---
# ADR 4: 350K context ceiling without compaction

## Context
(2026-12-05; design/44 ruling 3)

## Decision
- 4.0 Antigravity sittings meter context against a 350,000-token ceiling, preparing charter handover at 280,000 tokens (`CHECKPOINT`) and starting a fresh continuation conversation via `ConversationService/CreateConversation` at 315,000 tokens (`RESPAWN`).

## Consequences
