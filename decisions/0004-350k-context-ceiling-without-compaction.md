---
adr: 4
title: 350K context ceiling without compaction
status: accepted
area: Architecture
date: 2026-12-05
source: the owner's acceptance of 2026-12-10, hq sitting 2026-12-10-4
---
# ADR 4: 350K context ceiling without compaction

## Context
(2026-12-05; design/44 ruling 3)

A compacted conversation loses detail without notice, so a long session hands over to a fresh conversation instead, at marks set well inside the model's window. Evidence: `update_meter` in `band.py` reads `context.ceiling_tokens`, `context.checkpoint_pct` and `context.respawn_pct` with the defaults 350000, 0.80 and 0.90 (280,000 and 315,000 tokens), estimating tokens as transcript bytes over 4.2 when no exact count is given; `create_spawned_conversation` in `conversations_client.py` posts `CreateConversation` through `call_conversation_service`, which builds the URL `http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/<method>`. The defaults are literals repeated at each reader (`band.py`, `hooks.py`, `statusline.py`, `agy_assets.py`), not one named constant.

## Decision
- 4.1 `update_meter` MUST take the context ceiling from `context.ceiling_tokens`, 350000 tokens when unset.
- 4.2 `update_meter` MUST set `mark` to `CHECKPOINT` once the estimate reaches `context.checkpoint_pct` of the ceiling, 0.80 (280,000 tokens) when unset.
- 4.3 `update_meter` MUST set `mark` to `RESPAWN` once the estimate reaches `context.respawn_pct` of the ceiling, 0.90 (315,000 tokens) when unset.
- 4.4 `agentik-harness respawn` MUST start the successor conversation by a POST to `product.v1.ConversationService/CreateConversation` at `$ANTIGRAVITY_LS_ADDRESS`.

## Consequences
A contributor who changes a default changes every reader of the same key together, and a successor is always a new conversation, never a compaction of the current one.

## Coverage
- 4.1 to 4.4: Antigravity sittings meter context against a 350,000-token ceiling, preparing charter handover at 280,000 tokens (`CHECKPOINT`) and starting a fresh continuation conversation via `ConversationService/CreateConversation` at 315,000 tokens (`RESPAWN`).
