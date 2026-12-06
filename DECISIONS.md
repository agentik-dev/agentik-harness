# Decisions

## In force

### Every session

1. **Commit by explicit path.** Stage and commit named files only, never `git add -A`, `git add -u`, `git commit -a`, or `--amend`, and never push without the owner's word. (2026-12-05; sitting 2026-12-05-1)

### Architecture

2. **Stdlib Python 3.9 floor.** Everything under `plugin/` runs on the macOS system Python 3.9 standard library with zero external packages so hooks execute in milliseconds on a bare checkout or frozen launcher. (2026-12-05; design/44 ruling 1)
3. **Dual instruction rendering.** Repositories using Agentik decisions keep both `CLAUDE.md` and `AGENTS.md` synchronized from `DECISIONS.md` and listed on `.claude/edit-gates`, with zero em-dashes in generated blocks. (2026-12-05; design/44 ruling 2)
4. **350K context ceiling without compaction.** Antigravity sittings meter context against a 350,000-token ceiling, preparing charter handover at 280,000 tokens (`CHECKPOINT`) and starting a fresh continuation conversation via `ConversationService/CreateConversation` at 315,000 tokens (`RESPAWN`). (2026-12-05; design/44 ruling 3)
5. **Non-destructive Claude Code coexistence.** `sync` writes Antigravity customizations under `~/.gemini/config/plugins/agentik-agy/` and Auggie rules under `.augment/rules/`, leaving installed Claude Code plugins untouched unless explicitly requested. (2026-12-05; design/44 ruling 4)

## Proposed

## Superseded
