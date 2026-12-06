# agentik-harness

<img src="assets/icon.svg" alt="" width="56" align="left">

agentik-harness is the multi-host driver of the agentik suite. One stdlib Python CLI, `agentik harness`, compiles declarative preferences and project vocabulary into native plugins, rules, and hooks for Antigravity, Claude Code, and Auggie.
Use it when one owner works across Antigravity Ultra, Claude Code Ultra, and Auggie. You get the same narrative register, decision cutoffs, and usage-window pacing without wrapping each host in a lowest-common-denominator shell.

Install the launcher from a checkout, then sync the Antigravity plugin:

```sh
make install
agentik harness sync --host agy
```

It needs git and the system's Python at 3.9 or newer, installs no external package, and leaves installed Claude Code plugins untouched.
Part of [agentik](https://github.com/agentik-dev): the other tools, and how to leave.

## Why it exists

One owner runs 12-hour and multi-day sittings across three Claude Code Ultra accounts, an Antigravity Ultra account, and an Auggie work seat capped at $200 a month.
The sibling plugins (`session`, `decisions`, `respeak`, `observer`, `agents`) hold their domain logic in stdlib Python, while their manifests, TypeScript banners, and `AskUserQuestion` payloads speak Claude Code's native format.
Antigravity and Auggie wire the same concerns differently. Antigravity loads root `hooks.json` files that must exit `0` with JSON verdicts and injects zero-token UI banners through `metadata.user_markdown`. It paces batch work through `run_workflow` and `schedule` and starts fresh conversations over `ConversationService`. Auggie reads `AGENTS.md` and `.augment/rules/*.md`.

`agentik-harness` is a compiler and bridge, not a wrapper around `claude` or `agy`.
You keep starting each host the native way. `agentik harness sync` translates one set of YAML preferences, project vocabulary rules, and `DECISIONS.md` entries into the exact files each host loads at startup.

## How the three hosts fit together

| Host | How you start a session | What runs natively | What `agentik-harness` provides |
| --- | --- | --- | --- |
| Claude Code (`claude`) | `claude` or `agentik session start` / `run` as before | `session@agentik`, `decisions@agentik`, `respeak@agentik`, `observer@agentik`, `agents@agentik` | Preserves your installed Claude setup; shares `~/.config/agentik/preferences.yaml`, `.agentik/vocabulary.yaml`, and dual-rendered `CLAUDE.md` + `AGENTS.md` |
| Antigravity (`agy`) | `agy` or the Antigravity editor directly (no wrapper) | `~/.gemini/config/plugins/agentik-agy/` (`plugin.json`, root `hooks.json`, `rules/AGENTS.md`, four skills) | Hook dispatcher (`hook`), live 5h/weekly quota pacing (`band`), 350K context metering, `ask --format agy`, and non-compacting charter `respawn` |
| Auggie (`auggie`) | `auggie` directly in the repository | `AGENTS.md` and `.augment/rules/agentik.md` | Compiles a compact `<2 KB` `auggie_work` rule file enforcing single-threaded credit discipline, S1-S3 scope cutoff, and a 140K context ceiling |

Nothing requires two hosts to run in the same checkout at the same time.
All three hosts read the same `DECISIONS.md`, `HANDOFF.md`, `NICE_TO_HAVE.md`, `OPEN-QUESTIONS.md`, `history/sittings/`, and `.agentik/vocabulary.yaml`. A sitting started in Claude Code hands off cleanly to Antigravity or Auggie on the next turn.

## Install

Freeze `plugin/lib/` under `~/.local/share/agentik-harness/<hash>/` and place `~/.local/bin/agentik-harness` and the `agentik` front door:

```sh
make install
agentik harness sync --host agy
agentik harness doctor
```

`doctor` checks six surfaces in one read and writes nothing:

```text
$ agentik harness doctor
ok python: 3.9.6 (/Library/Developer/CommandLineTools/usr/bin/python3)
ok tool: agentik-harness 0.1.5 (~/.local/bin/agentik-harness)
ok preferences: layers [default, user, tree], ceiling 350000 tokens
ok agy-plugin: ~/.gemini/config/plugins/agentik-agy (plugin.json + root hooks.json)
ok vocabulary: /opt/work/project/.agentik/vocabulary.yaml (11 compiled rules)
ok decisions: ~/.local/bin/agentik-decisions
```

Validate the generated Antigravity plugin strictly at any time with `agy plugin validate --strict ~/.gemini/config/plugins/agentik-agy`.

## The tool

`agentik harness <verb>` runs on `/usr/bin/python3` (`-I`, stdlib only) and answers the suite front door's `GUIDE.md` §11 plug, so `agentik doctor`, `agentik config`, and `agentik status` include `harness` automatically.

| verb | what it does | writes |
| --- | --- | --- |
| `sync [--host agy\|claude\|auggie\|all] [--plugin-dir DIR] [--dry-run] [REPO...]` | compiles merged preferences into `agentik-agy`, `.augment/rules/agentik.md`, and dual-rendered `AGENTS.md` | target plugin/rule files and `AGENTS.md` (unless `--dry-run`) |
| `band [--repo DIR] [--refresh] [--json]` | reads cached `agy usage --json` (180 s TTL) and session `meter.json`, computes the pacing band, and prints the one-line status banner | `agy-usage.json` when refreshed |
| `vocabulary check [FILE...] [--repo DIR] [--vocabulary V] [--json]` | scans prose outside code fences and backticks against `.agentik/vocabulary.yaml` in zero tokens | nothing |
| `render [--repo DIR] [--check] [--agents-md]` | runs `agentik decisions render` when installed and keeps `AGENTS.md` and `.claude/edit-gates` synchronized with `CLAUDE.md` | `CLAUDE.md`, `AGENTS.md`, `.claude/edit-gates` (nothing under `--check`) |
| `ask [N...] [--repo DIR] [--format agy\|claude]` | formats open questions from `OPEN-QUESTIONS.md` into 4-question Antigravity `ask_question` batches or Claude `AskUserQuestion` JSON | nothing in standalone `agy` mode |
| `spawn [PROMPT] [-p TEXT] [-f FILE] [--title T] [--model M] [--dry-run]` | creates a new Antigravity conversation in the active project via `ConversationService/CreateConversation` | new local conversation (nothing under `--dry-run`) |
| `respawn --charter FILE [--state FILE] [--model M] [--dry-run]` | starts a fresh Antigravity conversation seeded with the sitting charter via `ConversationService/CreateConversation` | new local conversation (nothing under `--dry-run`) |
| `status [--json]` | joins Antigravity metered sessions and live `ConversationService/ListConversations` state with `agentik-observer` | nothing |
| `statusline [--no-color]` | renders the persistent bottom-of-screen TUI banner for Antigravity `/statusline` from `stdin` JSON | `sessions/<cid>/meter.json` |
| `hook <SessionStart\|PreInvocation\|PostInvocation\|PreToolUse\|PostToolUse\|Stop>` | native Antigravity hook handler reading camelCase JSON on `stdin` and emitting JSON on `stdout` | `sessions/<cid>/meter.json` |
| `doctor [--json]` | checks the Python 3.9 floor, `PATH` launcher, preference layers, `agentik-agy` files, active vocabulary, and `decisions` CLI | nothing |
| `describe --json \| describe config --json [KEY]` | emits `agentik.describe/1` or `agentik.config/1` for `agentik-suite` | nothing |
| `install-cli [--prefix P] [--force]` | freezes `plugin/lib/` and writes `agentik-harness` and `agentik` under `P/bin` (default `~/.local`) | `P/share/agentik-harness/` and `P/bin/` |

Exit codes follow the suite convention:

| code | meaning |
| --- | --- |
| `0` | done; also every Antigravity `hook` call, including `{"decision": "deny"}` blocks |
| `1` | a check said no (`vocabulary check` found an `error` hit, or `render --check` found a stale block) |
| `2` | usage, an unknown verb, a missing charter, an unreadable file, or a failed `doctor` check |
| `3` | launcher invoked when its frozen tree or Python interpreter is missing |

One example per common workflow:

```sh
agentik harness sync --host agy /opt/work/my-repo    # sync agentik-agy and dual-render AGENTS.md
agentik harness sync --host auggie --dry-run .       # preview .augment/rules/agentik.md and AGENTS.md
agentik harness band --refresh                       # refresh 5h/weekly quota and print the banner
agentik harness vocabulary check OPEN-QUESTIONS.md   # catch retired words and bare row ids in 0 tokens
agentik harness ask --format agy                     # emit Antigravity ask_question JSON batches
agentik harness render --check                       # verify CLAUDE.md and AGENTS.md are both fresh
agentik harness spawn --title "Orientation" -f brief.md
agentik harness respawn --charter history/sittings/2026-12-05-1.md
# inside any agy CLI session, turn on the live bottom banner:
#   /statusline ~/.local/bin/agentik-harness statusline
```

## Declarative layers and vocabulary

Preferences resolve across five layers from lowest to highest, and the layer nearest the working directory wins:

| Layer | Path | Travels with repo | Typical use |
| --- | --- | --- | --- |
| `default` | `DEFAULT_PREFERENCES` in `yaml_lite.py` | yes (code) | 350K ceiling, S3 cutoff, 80% reversible confidence, smooth pacing marks |
| `user` | `~/.config/agentik/preferences.yaml` | no | personal defaults across every tree and host |
| `tree` | `<tree>/.agentik/config.yaml` | no | shared rules and `command_guards` across a multi-repo organisation folder |
| `repo` | `<repo>/.agentik/config.yaml` | yes | repository-committed overrides and device guards |
| `local` | `<repo>/.agentik/config.local.yaml` | no (gitignored) | temporary per-checkout overrides |

Project vocabulary lives in `<tree_or_repo>/.agentik/vocabulary.yaml` and runs deterministically in Python with zero model tokens.
It enforces preferred domain terms, retires coined metaphors with regex `exceptions` and path `scopes`, and forbids em-dashes when `no_em_dash: true`. It also refuses bare internal row codes (such as `p8c` or `nm13`) in owner-facing questions unless wrapped in backticks (`k8s`, `p2p`, and `c2c` are excluded):

```yaml
version: 1
domain: "appliance platform, stages, API gateway, and mTLS seats"
rules:
  no_bare_row_codes_to_owner: true
  no_em_dash: true
preferred:
  - term: "API gateway"
    instead_of: ["hub", "the hub"]
    severity: error
    exceptions: ["GitHub", "Docker Hub"]
retired:
  - phrase: "window"
    severity: error
    exceptions: ["usage window", "context window", "stop window"]
    fix: "retired metaphor; name the concrete state, lease, or stage"
  - phrase: "source"
    severity: error
    scopes: ["*chores*/*.md", "OPEN-QUESTIONS.md"]
    exceptions: ["open source", "source code", "--source"]
    fix: "use 'backend' behind the API gateway, or 'reader' in chores"
```

## Pacing bands and context ceiling

`agentik harness band` caches `agy usage --json` under `~/.local/state/agentik-harness/agy-usage.json` for 180 seconds so `PreInvocation` reads in under 2 ms.
It evaluates both `gemini-5h` and `gemini-weekly` buckets (comparing weekly usage against linear 7-day elapsed time from `reset_time`) and classifies each turn into one of four smooth bands:

| Band | Trigger | Max builders | Model routing (`agy`) | Unattended behaviour |
| --- | --- | --- | --- | --- |
| `steady` | 5h < 65% and weekly within +8% of linear pace | 1 (2 on disjoint sessionless repos) | `pro` design/review, `flash` builds | normal S1-S3 `HANDOFF.md` execution |
| `paced` | 5h 65-82% or weekly +8% to +15% ahead of pace | 1 serial | `pro` design/review, `flash_lite` builds | 90 s cooldown between completed packets |
| `conserve` | 5h 82-92% or weekly >= 85% | 1 serial | `flash` design/review, `flash_lite` builds | pauses new frontier forks; pivots to routine implementation and `NICE_TO_HAVE.md` items |
| `reserve` | 5h >= 92% or weekly >= 95% | 0 | none spawned | finishes atomic commit, updates charter, arms Antigravity `schedule` until `reset_time + 60s` at zero token cost |

On 1M Antigravity context windows, `agentik-harness` enforces a `350,000`-token ceiling rather than waiting for engine compaction:

- **`OK` (< 280K tokens / 80%):** `SessionStart` and `PreInvocation` emit the inline UI banner via `metadata.user_markdown` (`**Agentik** · band \`steady\` (5h 10% · wk 3%, reset 3h01m) · ctx \`42k/350k\` (12%) · gate \`0 open\` · decisions \`0 open\``) with an empty model `systemMessage`, costing zero prompt tokens.
- **`CHECKPOINT` (280K tokens / 80%):** injects a concise model notice to finish the current packet and update `Done-ness`, `Handover`, and `Next act` in the sitting charter.
- **`RESPAWN` (315K tokens / 90%):** instructs the agent to commit the charter by explicit path and call `agentik harness respawn --charter <file>`, which posts to `http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/CreateConversation` to continue in a clean window.

## What sync writes for Antigravity and Auggie

`agentik harness sync --host agy` populates `~/.gemini/config/plugins/agentik-agy/`:

- `plugin.json` and `assets/logo.svg`: native Antigravity plugin manifest validated by `agy plugin validate --strict`.
- `hooks.json` (placed at the plugin root, as Antigravity requires for native plugins): wires `SessionStart`, `PreInvocation`, `PreToolUse`, and `Stop` to `~/.local/bin/agentik-harness hook <Event>`. Because non-zero hook exits fail open in Antigravity, `PreToolUse` always exits `0` and emits `{"decision": "deny", "reason": "..."}`. It blocks direct edits to `.claude/edit-gates` files (`DECISIONS.md`, `CLAUDE.md`, `AGENTS.md`), `ask_question` calls that violate `.agentik/vocabulary.yaml` or contain em-dashes, and `run_command` lines matching `command_guards`.
- `rules/AGENTS.md`: the concise operating contract compiled from your active `preferences.yaml` numbers.
- `skills/{decisions,respeak,session,unattended}/SKILL.md` and `skills/unattended/scripts/orchestrate.py`: progressive-disclosure runbooks plus a `run_workflow` script that checks `agentik-harness band --json --refresh` before each packet.

For repositories with a `DECISIONS.md`, `sync` also writes `AGENTS.md` beside `CLAUDE.md`, keeping the generated block synchronized and listed in `.claude/edit-gates`. Under `--host auggie`, it writes `.augment/rules/agentik.md`.

## Tests

Stdlib `unittest`, run under both Python 3.12 and macOS `/usr/bin/python3` (3.9 floor) with a cleared environment and temp `HOME`, `XDG_CONFIG_HOME`, and `XDG_STATE_HOME`:

| Class in [tests/test_harness.py](/tests/test_harness.py) | What it pins |
| --- | --- |
| `YamlAndLayersTest` | nested maps, lists, multiline `>-` blocks, and five-layer preference precedence |
| `BandAndMeterTest` | `steady`, `paced`, `conserve`, and `reserve` transitions, live nested `buckets[]` schema, sleep math, and `OK` / `CHECKPOINT` / `RESPAWN` marks |
| `VocabularyScannerTest` | retired metaphors, preferred replacements, path-scoped globs, backticked row ids, `k8s`/`p2p`/`c2c` exemptions, and em-dash refusals |
| `HooksContractTest` | zero-token `user_markdown` banner in `steady`, exit-0 JSON `deny` on `edit-gates`, `ask_question` vocabulary refusals, `command_guards`, and `Stop` loop prevention |
| `SyncDualRenderAndPlugTest` | `sync --host all`, dual `AGENTS.md` block sync, standalone `ask --format agy`, `respawn --dry-run`, and `agentik.{describe,config,doctor}/1` schemas |

`make check` runs under `scripts/bounded`, in order: `test` (3.12 and 3.9 floor), `lint` (`compileall` and `scripts/readme-top`), `doclint` (`scripts/doclint` and `scripts/recordlint`), `hygiene` (`vendored.sha256`, `doclint` sha256, and `scripts/hygiene`), `plugin-version-check`, `descriptions`, `decisions` (`render --check` on both `CLAUDE.md` and `AGENTS.md`), `rendered.sha256` freshness, and the tracked em-dash check.

## Conventions shared with the sibling plugins

This tool is built to the same conventions as its siblings, the agentik guide (`GUIDE.md` in agentik-commons).
`scripts/agentik` (the front door), `scripts/hygiene` (the name and path lint), `scripts/recordlint`, `scripts/readme-top`, `scripts/bounded`, `scripts/plugin-version-check`, and `scripts/plugin-description-bytes` are vendored from agentik-commons, with their sha256 pinned in `scripts/vendored.sha256` and verified by `make check`. `scripts/doclint` (charters, packets, links) is byte-identical across siblings and pinned by hash in the [Makefile](/Makefile).
`scripts/hygiene` keeps only generic patterns. The private ones (a person, a private repo, a host, a domain) live outside it, in `$AGENTIK_HYGIENE_PRIVATE` or `~/.config/agentik/hygiene-private.tsv`, `group<TAB>regex` rows.
Without it the scan warns once and runs the generic groups; `--require-private` exits 2.
Each README is rendered from its source, and the sidecar `design/readme/rendered.sha256` holds the two hashes `make check` reads.

| id | range | role |
| --- | --- | --- |
| `decisions@agentik` | `>=0.23.0,<1.0.0` | optional CLI that `render` and `ask --format claude` delegate to when on `PATH` |
| `respeak@agentik` | `>=0.15.0,<1.0.0` | renders this README via `make readme` (`RESPEAK_RUNNER=agy` or `claude`) |
| `observer@agentik` | `>=0.5.0,<1.0.0` | optional CLI whose live Claude Code session table `status` joins |

## Status

Status: version `0.1.5`, rendered `2026-12-05`, `19` unittest cases.

| Surface | State |
| --- | --- |
| Multi-host `sync` (`agy`, `auggie`, `claude`) and dual `AGENTS.md` render | Working |
| Smooth 5h + weekly pacing (`band`) and 350K context meter | Working |
| Zero-token project vocabulary check (`vocabulary`) | Working |
| Native Antigravity lifecycle hooks (`hook`) and `ConversationService` `respawn` | Working |
| Suite plug (`describe`, `describe config`, `doctor`, `install-cli`) | Working |

The decisions in force are in [DECISIONS.md](/DECISIONS.md), rendered into [CLAUDE.md](/CLAUDE.md) and [AGENTS.md](/AGENTS.md).

## Layout

```text
.claude/edit-gates             guarded files (DECISIONS.md, CLAUDE.md, AGENTS.md)
.claude/respeak/config.yaml    this repo's respeak style check configuration
.hygiene-allow                 per-path allowlist for scripts/hygiene
AGENTS.md                      dual-rendered agent contract for Antigravity and Auggie
CLAUDE.md                      rendered agent contract for Claude Code
DECISIONS.md                   the decisions in force for this repo
HANDOFF.md                     the build order, held by scripts/recordlint
Makefile                       make check, make readme, make doctor, make install
NICE_TO_HAVE.md                deferred S4 items, held by scripts/recordlint
OPEN-QUESTIONS.md              open owner questions and reversible log
assets/icon.svg                64-box monoline currentColor icon
design/readme/                 source.md, contract.txt, and rendered.sha256
history/sittings/              one charter per working session
plugin/.claude-plugin/         plugin manifest (version pin)
plugin/bin/                    vendored plugin-launcher and agentik front door
plugin/lib/agentik_harness/    stdlib Python 3.9 package (13 modules)
plugin/skills/harness/         Claude skill wrapper
scripts/                       vendored commons linters and readme-render.sh
tests/test_harness.py          hermetic stdlib unittest suite
```

`make readme` renders this README from `design/readme/source.md` in technical mode; `make check` refuses a README whose hashes drift from `design/readme/rendered.sha256`.

## License

[MIT](/LICENSE); LICENSE names the copyright holder.
