"""Unified command-line entry point for `agentik-harness` and the `agentik` suite front door."""

import argparse
import contextlib
import sys

from . import VERSION
from .band import cmd_band
from .conversations_client import cmd_respawn, cmd_spawn
from .decisions_bridge import cmd_ask, cmd_render
from .hooks import cmd_hook
from .plug import cmd_describe
from .statusline import cmd_statusline
from .sync import cmd_sync
from .vocabulary import cmd_vocabulary

__all__ = [
    "ALL_VERB_SUMMARIES",
    "HARNESS_ONLY_SUMMARIES",
    "HARNESS_ONLY_VERBS",
    "TOP_VERBS",
    "VERBS",
    "VERB_SUMMARIES",
    "build_parser",
    "main",
]

HARNESS_ONLY_SUMMARIES = {
    "sync": "compile preferences into Antigravity, Claude Code, and Auggie targets",
    "band": "compute usage-window pacing band and context meter banner",
    "vocabulary": "check files against .agentik/vocabulary.yaml in zero tokens",
    "render": "lint DECISIONS.md and synchronize CLAUDE.md and AGENTS.md",
    "ask": "emit open owner questions as Antigravity ask_question or Claude JSON",
    "spawn": "start a new Antigravity conversation via ConversationService",
    "respawn": "start a clean continuation conversation from a sitting charter",
    "statusline": "render the unified single-line Agentik TUI status bar for Antigravity, Claude Code, and Auggie",
    "hook": "handle Antigravity and Auggie lifecycle hooks",
}

SUITE_VERB_SUMMARIES = {
    "setup": "bootstrap plugins, launchers, and host targets across installed hosts",
    "update": "bring installed plugins, launchers, and host targets current",
    "remove": "uninstall chosen plugins or the full suite while keeping user state",
    "status": "show cross-tool suite status and Antigravity sessions on one screen",
    "doctor": "check Python floor, launchers, preferences, host targets, and sibling tools",
    "config": "inspect and search active configuration settings across tools",
    "inbox": "list open owner questions, charter waits, and backlog handoffs",
    "issue": "draft and scrub an issue report locally before terminal approval",
    "issues": "list, view, reply to, close, or label open public issues",
    "init": "initialize a fresh coordinating hq repository from the suite scaffold",
    "records": "resolve where a repository keeps its working records",
    "scrub": "scrub private paths, hosts, emails, and secrets from text",
    "send": "review and send a waiting issue draft from a terminal",
    "completion": "emit zsh or bash tab-completion scripts and completion words",
    "help": "list verbs, tools on PATH, and per-verb examples",
    "version": "print the installed agentik-harness version",
    "describe": "print the suite plug metadata, active configuration, or sources",
    "install-cli": "freeze plugin/lib and install agentik-harness and agentik on PATH",
}

TOP_VERBS = frozenset({
    "setup",
    "update",
    "remove",
    "status",
    "doctor",
    "config",
    "inbox",
    "issue",
    "issues",
    "init",
    "records",
    "scrub",
    "send",
    "completion",
    "help",
    "version",
})

ALL_VERB_SUMMARIES = {}
ALL_VERB_SUMMARIES.update(SUITE_VERB_SUMMARIES)
ALL_VERB_SUMMARIES.update(HARNESS_ONLY_SUMMARIES)
VERB_SUMMARIES = dict(ALL_VERB_SUMMARIES)


def _suite_verb(verb):
    def _runner(args, out, err):
        from agentik_suite import cli as suite_cli
        raw = getattr(args, "_raw_argv", [verb])
        return suite_cli.main(raw, out=out, err=err)
    return _runner


HARNESS_ONLY_VERBS = {
    "sync": cmd_sync,
    "band": cmd_band,
    "vocabulary": cmd_vocabulary,
    "render": cmd_render,
    "ask": cmd_ask,
    "spawn": cmd_spawn,
    "respawn": cmd_respawn,
    "statusline": cmd_statusline,
    "hook": cmd_hook,
}

VERBS = dict(HARNESS_ONLY_VERBS)
VERBS["describe"] = cmd_describe
for _v in SUITE_VERB_SUMMARIES:
    if _v not in VERBS:
        VERBS[_v] = _suite_verb(_v)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="agentik harness",
        description="Declarative multi-host bootstrap and control plane for Antigravity, Claude Code, and Auggie.",
    )
    parser.add_argument("--version", action="version", version="agentik-harness %s" % VERSION)
    subs = parser.add_subparsers(dest="verb", metavar="<verb>")

    p_sync = subs.add_parser("sync", help=HARNESS_ONLY_SUMMARIES["sync"])
    p_sync.add_argument("--host", choices=("agy", "claude", "auggie", "all"), default="all")
    p_sync.add_argument("--plugin-dir", default=None, help="override Antigravity plugin destination")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--json", action="store_true")
    p_sync.add_argument("repos", nargs="*", metavar="REPO")

    p_band = subs.add_parser("band", help=HARNESS_ONLY_SUMMARIES["band"])
    p_band.add_argument("--repo", default=None)
    p_band.add_argument("--model", default=None)
    p_band.add_argument("--refresh", action="store_true")
    p_band.add_argument("--json", action="store_true")

    p_vocab = subs.add_parser("vocabulary", help=HARNESS_ONLY_SUMMARIES["vocabulary"])
    p_vocab.add_argument("action", nargs="?", choices=("check",), default="check")
    p_vocab.add_argument("files", nargs="*", metavar="FILE")
    p_vocab.add_argument("--repo", default=None)
    p_vocab.add_argument("--vocabulary", default=None, help="explicit vocabulary.yaml path")
    p_vocab.add_argument("--json", action="store_true")

    p_render = subs.add_parser("render", help=HARNESS_ONLY_SUMMARIES["render"])
    p_render.add_argument("--repo", default=None)
    p_render.add_argument("--check", action="store_true")
    p_render.add_argument("--agents-md", action="store_true", default=True)

    p_ask = subs.add_parser("ask", help=HARNESS_ONLY_SUMMARIES["ask"])
    p_ask.add_argument("numbers", nargs="*", type=int, metavar="N")
    p_ask.add_argument("--repo", default=None)
    p_ask.add_argument("--format", choices=("agy", "claude"), default="agy")

    p_spawn = subs.add_parser("spawn", help=HARNESS_ONLY_SUMMARIES["spawn"])
    p_spawn.add_argument("prompt_words", nargs="*", metavar="PROMPT")
    p_spawn.add_argument("-p", "--prompt", default=None)
    p_spawn.add_argument("-f", "--prompt-file", default=None)
    p_spawn.add_argument("-t", "--title", default=None)
    p_spawn.add_argument("-m", "--model", default="pro")
    p_spawn.add_argument("--project-id", default=None)
    p_spawn.add_argument("--environment-id", default=None)
    p_spawn.add_argument("--tag", action="append", dest="tags", default=None)
    p_spawn.add_argument("--dry-run", action="store_true")
    p_spawn.add_argument("--json", action="store_true")

    p_respawn = subs.add_parser("respawn", help=HARNESS_ONLY_SUMMARIES["respawn"])
    p_respawn.add_argument("--charter", required=True)
    p_respawn.add_argument("--state", default=None)
    p_respawn.add_argument("--title", default=None)
    p_respawn.add_argument("--model", default="pro")
    p_respawn.add_argument("--project-id", default=None)
    p_respawn.add_argument("--environment-id", default=None)
    p_respawn.add_argument("--dry-run", action="store_true")
    p_respawn.add_argument("--json", action="store_true")

    p_sline = subs.add_parser("statusline", help=HARNESS_ONLY_SUMMARIES["statusline"])
    p_sline.add_argument("--host", choices=("auto", "agy", "claude", "auggie"), default="auto")
    p_sline.add_argument("--no-color", action="store_true")

    p_hook = subs.add_parser("hook", help=HARNESS_ONLY_SUMMARIES["hook"])
    p_hook.add_argument("--host", choices=("auto", "agy", "auggie"), default="auto")
    p_hook.add_argument(
        "event",
        choices=(
            "SessionStart",
            "UserPromptSubmit",
            "PreInvocation",
            "PostInvocation",
            "PreToolUse",
            "PostToolUse",
            "Stop",
        ),
    )

    p_desc = subs.add_parser("describe", help=SUITE_VERB_SUMMARIES["describe"])
    p_desc.add_argument("words", nargs="*")
    p_desc.add_argument("--json", action="store_true")

    return parser


def _first_positional(argv):
    for arg in argv:
        if arg == "--":
            break
        if not arg.startswith("-") or arg == "-":
            return arg
    return None


def main(argv=None, out=None, err=None, env=None):
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    if argv is None:
        with contextlib.suppress(ImportError):
            import agentik_install
            agentik_install.restore_parent_env()
        argv = sys.argv[1:]
    argv = list(argv)

    # `help <harness-verb>` delegates to the harness parser's `--help`
    if len(argv) == 2 and argv[0] == "help" and argv[1] in HARNESS_ONLY_VERBS:
        argv = [argv[1], "--help"]

    first = _first_positional(argv)
    if first in HARNESS_ONLY_VERBS or first == "describe":
        if first == "describe" and argv[1:2] == ["sources"]:
            from agentik_suite import cli as suite_cli
            return suite_cli.main(argv, env=env, out=out, err=err)
        parser = build_parser()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                args, extra = parser.parse_known_args(argv)
                if args.verb == "describe" and extra and not any(w.startswith("-") for w in extra):
                    args.words = list(args.words or []) + extra
                elif extra:
                    parser.error("unrecognized arguments: %s" % " ".join(extra))
        except SystemExit as exc:
            return 2 if exc.code else 0
        args._env = env
        return VERBS[args.verb](args, out, err)

    from agentik_suite import cli as suite_cli
    return suite_cli.main(argv, env=env, out=out, err=err)
