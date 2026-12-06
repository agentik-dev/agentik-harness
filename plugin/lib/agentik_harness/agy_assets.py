"""Templates compiled by `agentik harness sync` for Antigravity (`agentik-agy`) and Auggie."""

import json

from . import VERSION

__all__ = [
    "auggie_rules_markdown",
    "render_agy_plugin_files",
]

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="agentik-agy">
<title>agentik-agy</title>
<g fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
<circle cx="32" cy="16" r="6" fill="#fff"/>
<circle cx="16" cy="46" r="6" fill="#fff"/>
<circle cx="48" cy="46" r="6" fill="#fff"/>
<path d="M32 22 V32 M32 32 L19 41 M32 32 L45 41"/>
</g>
</svg>
"""


def render_agy_plugin_files(prefs, launcher_cmd="~/.local/bin/agentik-harness"):
    """Return `{rel_path: content}` for `~/.gemini/config/plugins/agentik-agy/`."""
    ctx = prefs.get("context") or {}
    align = prefs.get("alignment") or {}
    pacing = prefs.get("pacing") or {}
    models = (prefs.get("models") or {}).get("agy") or {}

    ceiling = int(ctx.get("ceiling_tokens", 350000))
    cp_tokens = int(round(ceiling * float(ctx.get("checkpoint_pct", 0.80))))
    rs_tokens = int(round(ceiling * float(ctx.get("respawn_pct", 0.90))))
    conf_pct = int(round(float(align.get("autonomous_reversible_confidence", 0.80)) * 100))
    cutoff = str(align.get("cutoff_severity", "S3"))
    wave_tokens = int(round(ceiling * float(ctx.get("swarm_wave_cutoff_pct", 0.70))))
    drain_tokens = int(ctx.get("swarm_drain_ceiling_tokens", 450000))
    pre_tool_matcher = "write_file|edit_file|replace_file_content|multi_replace_file_content|ask_question|run_command|swarm"
    if ctx.get("thin_orchestrator_guards"):
        pre_tool_matcher += "|read_file"

    manifest = {
        "name": "agentik-agy",
        "version": VERSION,
        "description": "Agentik multi-day unattended pacing, narrative vocabulary, and decision workflows for Antigravity.",
        "logo": "assets/logo.svg",
        "author": {"name": "Agentik"},
        "homepage": "https://github.com/agentik-dev",
        "repository": "https://github.com/agentik-dev/agentik-harness",
    }

    hooks_doc = {
        "agentik-harness": {
            "enabled": True,
            "SessionStart": [
                {
                    "type": "command",
                    "command": "%s hook SessionStart" % launcher_cmd,
                    "timeout": 10,
                }
            ],
            "PreInvocation": [
                {
                    "type": "command",
                    "command": "%s hook PreInvocation" % launcher_cmd,
                    "timeout": 8,
                }
            ],
            "PreToolUse": [
                {
                    "matcher": pre_tool_matcher,
                    "hooks": [
                        {
                            "type": "command",
                            "command": "%s hook PreToolUse" % launcher_cmd,
                            "timeout": 8,
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "swarm",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "%s hook PostToolUse" % launcher_cmd,
                            "timeout": 8,
                        }
                    ],
                }
            ],
            "Stop": [
                {
                    "type": "command",
                    "command": "%s hook Stop" % launcher_cmd,
                    "timeout": 8,
                }
            ],
        }
    }

    rules_md = """# Agentik Operating Contract (Antigravity)

- **Alignment before bursty parallelism.** Run at most %d active builder subagent by default (up to %d only across disjoint repos with no live session). Verify each packet with its repo check before starting the next dependent step.
- **Narrative and owner questions.** Write in concise technical prose: conclusion first, active voice, clickable `file://` links, and zero em-dashes. Pose owner questions in project vocabulary, never AI shorthand or bare internal row identifiers; wrap any code or packet identifier in backticks after stating its plain meaning.
- **Decisions and scope cutoff.** Treat `DECISIONS.md` (rendered into `CLAUDE.md` and `AGENTS.md`) as the binding ledger and `%s` as the build cutoff: execute S1 to %s work on the active build order (`HANDOFF.md`), and file S4 discoveries in `NICE_TO_HAVE.md` rather than churning on them mid-run.
- **Autonomous reversible choices.** During unattended runs, resolve reversible implementation choices autonomously at >= %d%% confidence and log them under `## Decided without asking` or the sitting charter; park irreversible or architectural forks in `OPEN-QUESTIONS.md` via `agentik decisions new` and move to the next unblocked item.
- **Context ceiling without compaction.** Target a `%s`-token ceiling: prepare handover at `%s` tokens (`CHECKPOINT`). At `%s` tokens (`RESPAWN`) the Stop hook runs one handover turn: update the sitting charter and run `agentik harness respawn --charter <charter.md>`, or with no charter write the out-of-tree handover under `$XDG_STATE_HOME` and run `agentik harness respawn --ephemeral`; never compact. Wrap noisy checks in `agentik harness run-bounded -- <cmd>` (4 KB summary, full log on disk).
- **`/swarm` waves.** Never rotate while workers are live (drain cap `%s` tokens); past `%s` tokens finish, land, and kill the active wave, then hand over to a fresh coordinator before the next wave.
- **Smooth usage-window pacing.** Follow `agentik harness band`: in `paced` (%d%%+ 5h), run 1 serial builder on `%s` with a %ds pause between packets; in `conserve` (%d%%+ 5h or %d%%+ weekly), pivot to routine well-scoped implementation and `NICE_TO_HAVE.md` items; in `reserve` (%d%%+ 5h or %d%%+ weekly), commit clean state, update the charter, and arm `schedule` until `reset_time + %ds`.
- **CLI surfaces and terminal UX.** When designing, scaffolding, or modifying any CLI command, flag, prompt, table, progress region, or refusal message, load the `cli-ux` skill and conform to the Cross-Project CLI Style Guide (`github.com/agentik-dev/cli-base` for Go, `agentik_term` for Python, `unknown` never exiting `0`, `Visible(Screen) == NO_COLOR`, and unprefixed copy-safe `fix` commands).
""" % (
        int(align.get("max_parallel_workers", 1)),
        int(align.get("max_parallel_disjoint_repos", 2)),
        cutoff,
        cutoff,
        conf_pct,
        "{:,}".format(ceiling),
        "{:,}".format(cp_tokens),
        "{:,}".format(rs_tokens),
        "{:,}".format(drain_tokens),
        "{:,}".format(wave_tokens),
        int(round(float(pacing.get("steady_max_5h", 0.65)) * 100)),
        models.get("workhorse_fast", "flash_lite"),
        int(pacing.get("paced_cooldown_seconds", 90)),
        int(round(float(pacing.get("paced_max_5h", 0.82)) * 100)),
        int(round(float(pacing.get("conserve_max_7d", 0.85)) * 100)),
        int(round(float(pacing.get("reserve_5h", 0.92)) * 100)),
        int(round(float(pacing.get("reserve_7d", 0.95)) * 100)),
        int(pacing.get("reset_buffer_seconds", 60)),
    )

    decisions_skill = """---
name: decisions
description: Consult DECISIONS.md, draft owner questions in project vocabulary, present Antigravity ask_question batches, record answers, and dual-render CLAUDE.md and AGENTS.md.
---

# Agentik Decisions (Antigravity)

1. **Read before changing a decided area.** Run `agentik decisions show <N>` or `agentik decisions show --area <name>` before modifying architecture, workflows, or guarded files. Never edit `DECISIONS.md`, `CLAUDE.md`, or `AGENTS.md` directly.
2. **Drafting an owner question.** When an architectural or irreversible choice arises, draft it with `agentik decisions new --title T --stands S --choice C --option "Label: Effect" ... --recommend R`. Ensure every line passes `agentik harness vocabulary check OPEN-QUESTIONS.md` with zero bare row codes and zero em-dashes.
3. **Asking interactively in Antigravity.** Run `agentik harness ask --format agy` to produce `ask_question` batches (up to 4 questions per call, `(Recommended)` prefix on the first option). Pass each batch directly to Antigravity's `ask_question` tool.
4. **Recording answers and dual rendering.** Record each owner answer via `agentik decisions answer <N> (--pick L | --other T) --source "owner sitting" ...`, then run `agentik harness render --agents-md` so both `CLAUDE.md` and `AGENTS.md` stay synchronized.
"""

    respeak_skill = """---
name: respeak
description: Enforce the owner's narrative register and project vocabulary (.agentik/vocabulary.yaml) across reports, READMEs, charters, and owner questions.
---

# Agentik Respeak & Project Vocabulary

1. **Register.** Lead with the outcome, evidence (`file://` path and command exit), and any remaining decision. Avoid AI filler, promotional adjectives, and em-dashes.
2. **Project vocabulary.** Before presenting a report, charter, or `OPEN-QUESTIONS.md` batch in a repository with `.agentik/vocabulary.yaml`, run:
   ```sh
   agentik harness vocabulary check <file>...
   ```
   Fix every `error` hit before presenting text to the owner.
3. **Headless narrative renders.** When rendering a README or report through `respeak-render.sh` under Antigravity, set `RESPEAK_RUNNER=agy`.
"""

    session_skill = """---
name: session
description: Manage Agentik sitting charters, context metering under the 350K ceiling, and clean non-compacting respawns via ConversationService.
---

# Agentik Sitting & Context Management

1. **Open with a charter.** Write or update `history/sittings/<YYYY-MM-DD>-<n>.md` (< 4,096 B) with `Done-ness`, `Handover`, `Waits on the owner`, and `Next act`.
2. **Check the band and meter.** Run `agentik harness band` at sitting open and before delegating heavy builds.
3. **Avoid compaction.** When the meter reaches `CHECKPOINT` (280K tokens), finish the current packet cleanly and update `Done-ness`, `Handover`, and `Next act`. At `RESPAWN` (315K tokens) the Stop hook asks for one handover turn; commit the charter by explicit path and invoke:
   ```sh
   agentik harness respawn --charter history/sittings/<YYYY-MM-DD>-<n>.md --mode interactive
   ```
   With no charter, write `$XDG_STATE_HOME/agentik-harness/sessions/<cid>/handover.md` (`## Goal`, `## Completed`, `## Working tree and branches`, `## Next act`, under 4,096 B) and run `agentik harness respawn --ephemeral`. Use `--mode unattended` for loops whose successor should run `Next act` at once. Cancel open `schedule` timers first.
4. **Bound noisy output.** Run heavy checks as `agentik harness run-bounded -- make check`; read the spilled log by line range only when needed.
5. **Switch panes after a handover.** Start interactive work with `agentik harness session [agy flags]`: once the successor exists, `/exit` reopens it in the same pane (`--auto-rotate` switches after 30 s idle). In a bare `agy`, paste the `cd <repo> && agy -r <successor>` line the banner shows.
"""

    unattended_skill = """---
name: unattended
description: Run 12-hour to multi-day unattended Agentik loops with smooth 5-hour and weekly usage-window pacing, conserve-band routine pivots, and zero-token reserve sleep.
---

# Agentik Unattended Orchestration

Use this skill when the owner sets you loose for an unattended multi-hour or multi-day sitting:

1. **Preflight.** Run `agentik harness band --refresh` and read `HANDOFF.md`, `OPEN-QUESTIONS.md`, and `NICE_TO_HAVE.md`.
2. **Serial packet loop (`run_workflow`).** Execute independent or staged packets one at a time via `skills/unattended/scripts/orchestrate.py` using `run_workflow` (read the `run-workflow` skill first), passing `model=band.build_model` (`flash` in `steady`, `flash_lite` in `paced`/`conserve`).
3. **Pacing transitions:**
   - `steady`: execute S1-S3 `HANDOFF.md` packets serially; run adversarial diff review on `pro`.
   - `paced`: keep 1 serial worker on `flash_lite` and respect the 90s inter-packet cooldown.
   - `conserve`: pause new frontier design forks; pivot to well-scoped implementation packets and `NICE_TO_HAVE.md` cleanup items.
   - `reserve`: launch zero subagents; commit clean state by explicit path, update the sitting charter, call Antigravity's `schedule(DurationSeconds=<sleep_seconds>, Prompt="Quota window reset: run agentik harness band --refresh and resume Next act")`, and end your turn so zero tokens are spent until reset.
"""

    cli_ux_skill = """---
name: cli-ux
description: Design, scaffold, and verify modern CLI surfaces in Go (cli-base), Python (agentik_term), and POSIX sh under the Cross-Project CLI Style Guide.
---

# Cross-Project CLI Style Guide (`cli-ux`)

Use this skill whenever building or modifying any CLI verb, flag, prompt, table, live progress region, or refusal message (`docs/CLI-STYLE-GUIDE.md` in `agentik-commons`):

1. **Shared runtimes and scaffolding.**
   - Go (`1.27+`, stdlib only): use `github.com/agentik-dev/cli-base` (`term`, `render`, `live`, `prompt`, `cli`, `buildinfo`, `cliguard`, `clitest`). Scaffold new CLIs with `go run github.com/agentik-dev/cli-base/cmd/cli-new@latest init <name> --module <mod> --env-prefix <PFX>` and preview scenes with `clidemo --static --width=80`.
   - Python (`3.9+`, stdlib only): use `from agentik_term import term` (`choose_mode`, `reading`, `empty_section`, `refusal_card`, `table`, `json`).
   - POSIX `sh` (`< 120` lines): thin escape-free front doors only (`bin/agentik`).
2. **Truth, streams, and exit codes (`0 / 1 / 2 / 3`).**
   - `unknown` is never a pass: render `?` in distinct violet `TokenUnknown`, never spin or shimmer `unknown` rows, and exit `3` (`Fail` `1` outranks `Unknown` `3`; `2` is usage/tool refusal).
   - `--json` emits clean UTF-8 JSON on `stdout` and never changes the exit code. Answer `--help` and `version` with zero network/socket I/O. Resolve knobs as `flag > $ENV > default`.
3. **Palette, degraded matrix, and motion.**
   - Route every glyph through `Glyphs.For(m)` / `glyphs_for(m)` (6 sealed marks `✓/+`, `✗/x`, `!/!`, `?/?`, `·/.`, `→/>`, lights `●/○`, cursor `❯/>`, 10-frame Braille spinner, `━/─` bars, and `─`, `│`, `├─`, `└─` chrome). Zero emoji and zero `U+2014` em-dashes.
   - Degrade `ColorTrue` -> `Color256` -> `Color16` -> `ColorNone` (`Visible(Screen) == NO_COLOR` byte-for-byte). Stop redraws/spinners/shimmer on pipes, `--plain`, `TERM=dumb`, `CI`, and `--accessible` / `*_ACCESSIBLE` / `CLI_ACCESSIBLE`.
   - Keep standard verbs scrollback-only (never `\\033[?1049h`), bracket live redraws in DEC Mode 2026 (`\\033[?2026h`..`\\033[?2026l`), restore `\\033[?25h` on signals, and draw bars strictly on bounded totals.
4. **Copy-safety, confirmations, and gates.**
   - Render `Screen` refusals with a red left `│` rail, zero right border, and standalone unprefixed `    <cmd>` lines so triple-click copies cleanly. Gate destructive writes behind `/dev/tty` target-name confirmation (`ConfirmWriteTTY`, no `-y` bypass).
   - Verify `cliguard` + `clitest` (Go), `scripts/screenlines check`, and `scripts/hygiene` pass before committing.
"""

    orchestrate_py = '''"""Antigravity `run_workflow` helper for paced serial Agentik packet execution.

Invoke via `run_workflow(ScriptPath=..., Args={"packets": [...], "repo": "..."})`.
Queries `agentik-harness band --json --refresh` before each packet so the loop
automatically steps down models in `paced`/`conserve` and halts cleanly before
quota exhaustion in `reserve`.
"""

import json
import subprocess
import time


def read_band(repo):
    proc = subprocess.run(
        ["agentik-harness", "band", "--json", "--refresh", "--repo", repo],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        return {"band": {"band": "steady", "build_model": "flash", "design_model": "pro", "cooldown_seconds": 0, "sleep_seconds": 0}}
    return json.loads(proc.stdout)


packets = list(args.get("packets") or [])
repo = str(args.get("repo") or ".")
completed = []
halted = None

for idx, pkt in enumerate(packets):
    snap = read_band(repo)
    b = snap.get("band") or {}
    mode = b.get("band", "steady")
    if mode == "reserve":
        halted = {
            "reason": "reserve",
            "sleep_seconds": b.get("sleep_seconds", 900),
            "remaining_packets": packets[idx:],
        }
        break
    if mode == "conserve" and pkt.get("kind") == "architecture":
        continue

    with phase("Packet %d: %s (%s)" % (idx + 1, pkt.get("name", "packet"), mode)):
        build_res = agent(
            pkt["brief"],
            role="Packet Builder",
            model=b.get("build_model", "flash"),
            workspace="branch",
        )
        review_model = b.get("design_model", "pro")
        review_res = agent(
            "Review the builder's changes and check exit status:\\n\\n%s" % build_res,
            role="Diff Reviewer",
            model=review_model,
        )
        completed.append({
            "name": pkt.get("name", "packet"),
            "band": mode,
            "build": str(build_res),
            "review": str(review_res),
        })

    cooldown = int(b.get("cooldown_seconds") or 0)
    if cooldown > 0 and idx + 1 < len(packets):
        time.sleep(min(cooldown, 180))

return json.dumps({"completed": completed, "halted": halted}, indent=2)
'''

    return {
        "plugin.json": json.dumps(manifest, indent=2) + "\n",
        "assets/logo.svg": LOGO_SVG,
        "hooks.json": json.dumps(hooks_doc, indent=2) + "\n",
        "rules/AGENTS.md": rules_md,
        "skills/cli-ux/SKILL.md": cli_ux_skill,
        "skills/decisions/SKILL.md": decisions_skill,
        "skills/respeak/SKILL.md": respeak_skill,
        "skills/session/SKILL.md": session_skill,
        "skills/unattended/SKILL.md": unattended_skill,
        "skills/unattended/scripts/orchestrate.py": orchestrate_py,
    }


def auggie_rules_markdown(prefs):
    """Compact <2 KB `.augment/rules/agentik.md` rule sheet for the $200/month Auggie tier."""
    models = (prefs.get("models") or {}).get("auggie") or {}
    budget = int(models.get("monthly_budget_usd", 200))
    ctx = int((prefs.get("context") or {}).get("auggie_ceiling_tokens", 140000))
    return """# Agentik Work Profile (`auggie_work`, $%d/month cap)

- **Credit discipline.** Operate single-threaded with zero unsolicited subagent fan-out. Prefer targeted file reads (`read_file` line ranges and symbol search) over broad directory dumps.
- **Narrative and vocabulary.** Lead with the conclusion and exact file paths. Never use em-dashes or bare internal row identifiers; follow `.agentik/vocabulary.yaml` when present.
- **CLI style contract.** Build Go CLIs on `github.com/agentik-dev/cli-base` and Python CLIs on `agentik_term`: `unknown` never exits `0`, `--json` never alters exit codes, `Visible(Screen) == NO_COLOR`, and runnable `fix` commands stand unprefixed on their own lines.
- **Decisions and scope.** Read `AGENTS.md` / `DECISIONS.md` before changing a decided area. Execute S1-S3 items on `HANDOFF.md` and log S4 ideas in `NICE_TO_HAVE.md`. Never edit `DECISIONS.md`, `CLAUDE.md`, or `AGENTS.md` directly.
- **Context ceiling.** Keep sittings under `%s` tokens; write a concise handover in `history/sittings/` before starting a fresh session rather than compacting.
""" % (budget, "{:,}".format(ctx))
