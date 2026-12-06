# agentik-harness

<img src="assets/icon.svg" alt="" width="56" align="left">

agentik-harness compiles declarative Agentik preferences and project vocabulary into native configurations, hooks, and unattended pacing for Antigravity, Claude Code, and Auggie.
Use it when one owner runs unattended multi-day sessions across Antigravity Ultra, Claude Code Ultra, and Auggie and wants identical narrative discipline, decision cutoffs, and smooth quota pacing.

Install the launcher on `PATH`, then sync the Antigravity native plugin:

```
make install
agentik harness sync --host agy
```

It runs on the macOS Python 3.9 standard library with zero external packages, and preserves existing Claude Code plugin installs.
Part of [agentik](https://github.com/agentik-dev): the other tools, and how to leave.

## Verbs

| Verb | What it does |
| --- | --- |
| `sync [--host agy\|claude\|auggie\|all] [--dry-run] [REPO...]` | compile preferences into `~/.gemini/config/plugins/agentik-agy/`, `.augment/rules/agentik.md`, and dual-rendered `AGENTS.md` |
| `band [--refresh] [--json]` | compute smooth 5h + weekly pacing (`steady`, `paced`, `conserve`, `reserve`) and context meter banner |
| `vocabulary check [FILE...] [--repo DIR] [--json]` | check prose against `.agentik/vocabulary.yaml` in zero tokens |
| `render [--repo DIR] [--check] [--agents-md]` | lint `DECISIONS.md` and synchronize `CLAUDE.md` and `AGENTS.md` |
| `ask [N...] [--repo DIR] [--format agy\|claude]` | emit open questions as Antigravity `ask_question` or Claude `AskUserQuestion` JSON |
| `respawn --charter FILE [--state FILE] [--model M]` | start a clean continuation conversation via `ConversationService/CreateConversation` |
| `status [--json]` | join Antigravity metered sessions and live conversations with `agentik-observer` |
| `hook <SessionStart\|PreInvocation\|PreToolUse\|PostToolUse\|Stop>` | native Antigravity lifecycle hook dispatcher |
| `doctor [--json]` | verify Python floor, launcher on `PATH`, preferences layers, and Antigravity plugin |
| `describe [--json] \| describe config --json [KEY]` | `GUIDE.md` section 11 suite plug |
| `install-cli [--prefix P] [--force]` | freeze `plugin/lib/` and write `agentik-harness` and `agentik` under `~/.local/bin` |

## Declarative files

- `~/.config/agentik/preferences.yaml`: user defaults across repositories (350K context ceiling, 80% reversible confidence threshold, S3 cutoff, pacing thresholds, and model tiers).
- `<repo>/.agentik/config.yaml` and gitignored `<repo>/.agentik/config.local.yaml`: repository overrides and `command_guards`.
- `<repo>/.agentik/vocabulary.yaml`: domain terms, `preferred` replacements, `retired` phrases/patterns with `exceptions` and path `scopes`, `no_bare_row_codes_to_owner`, and `no_em_dash`.

## Status

Status: version `0.1.2`, rendered `2026-12-05`, `15` unittest cases.

## License

[MIT](/LICENSE); LICENSE names the copyright holder.
