---
format: 2
---
# Decisions

<!-- Generated from decisions/ by `agentik decisions render`; never edit this file. -->

## In force

### Every session
- 1.0 Stage and commit named files only, never `git add -A`, `git add -u`, `git commit -a`, or `--amend`, and never push without the owner's word.

### Architecture
- 2.0 Everything under `plugin/` runs on the macOS system Python 3.9 standard library with zero external packages so hooks execute in milliseconds on a bare checkout or frozen launcher.
- 3.0 Repositories using Agentik decisions keep both `CLAUDE.md` and `AGENTS.md` synchronized from `DECISIONS.md` and listed on `.claude/edit-gates`, with zero em-dashes in generated blocks.
- 4.0 Antigravity sittings meter context against a 350,000-token ceiling, preparing charter handover at 280,000 tokens (`CHECKPOINT`) and starting a fresh continuation conversation via `ConversationService/CreateConversation` at 315,000 tokens (`RESPAWN`).
- 5.0 `sync` writes Antigravity customizations under `~/.gemini/config/plugins/agentik-agy/` and Auggie rules under `.augment/rules/`, leaving installed Claude Code plugins untouched unless explicitly requested.
- 6.0 When a non-swarm Antigravity turn ends idle at RESPAWN (315,000 tokens), Stop triggers at most one latched handover turn that updates the sitting charter when present or writes an out-of-tree handover file under XDG_STATE_HOME, spawning an orient-and-park successor for interactive tabs and an autonomous Next-act successor for unattended loops.
- 7.0 agentik harness session runs agy directly on the terminal and re-attaches the same pane to agy -r <successor_cid> on clean /exit by default (--auto-rotate opts into idle auto-switching), while bare agy invocations surface cd <repo> && agy -r <successor_cid> in the status bar and observer.
- 8.0 While /swarm workers are active, Stop suppresses handover under a 450,000-token drain cap so live workers are never orphaned; past 245,000 tokens (70%), the coordinator finishes landing and closing the active wave, records wave state and charter, and spawns a fresh coordinator conversation for the next wave without compacting.
