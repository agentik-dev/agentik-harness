"""Command-line entry point for `agentik-harness` (`agentik harness <verb>`)."""

import argparse
import contextlib
import difflib
import sys

from . import VERSION
from .band import cmd_band
from .conversations_client import cmd_respawn, cmd_spawn, cmd_status
from .decisions_bridge import cmd_ask, cmd_render
from .doctor import cmd_doctor
from .hooks import cmd_hook
from .plug import cmd_describe
from .statusline import cmd_statusline
from .sync import cmd_sync
from .vocabulary import cmd_vocabulary

__all__ = ["VERBS", "VERB_SUMMARIES", "build_parser", "main"]

VERB_SUMMARIES = {
    "sync": "compile preferences into Antigravity, Claude Code, and Auggie targets",
    "band": "compute usage-window pacing band and context meter banner",
    "vocabulary": "check files against .agentik/vocabulary.yaml in zero tokens",
    "render": "lint DECISIONS.md and synchronize CLAUDE.md and AGENTS.md",
    "ask": "emit open owner questions as Antigravity ask_question or Claude JSON",
    "spawn": "start a new Antigravity conversation via ConversationService",
    "respawn": "start a clean continuation conversation from a sitting charter",
    "status": "join Antigravity sessions with Claude observer status",
    "statusline": "render the dynamic Agentik TUI banner for Antigravity /statusline",
    "hook": "handle Antigravity SessionStart, PreInvocation, PreToolUse, and Stop hooks",
    "doctor": "check Python floor, launcher, preferences, and Antigravity plugin",
    "describe": "print the suite plug metadata or active configuration settings",
    "install-cli": "freeze plugin/lib and install agentik-harness on PATH",
}


def cmd_install_cli(args, out, err):
    import agentik_install
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        return agentik_install.install_cli(args.prefix, force=args.force, takes_force=True)


VERBS = {
    "sync": cmd_sync,
    "band": cmd_band,
    "vocabulary": cmd_vocabulary,
    "render": cmd_render,
    "ask": cmd_ask,
    "spawn": cmd_spawn,
    "respawn": cmd_respawn,
    "status": cmd_status,
    "statusline": cmd_statusline,
    "hook": cmd_hook,
    "doctor": cmd_doctor,
    "describe": cmd_describe,
    "install-cli": cmd_install_cli,
}


def build_parser():
    parser = argparse.ArgumentParser(
        prog="agentik harness",
        description="Declarative multi-host driver for Antigravity, Claude Code, and Auggie.",
    )
    parser.add_argument("--version", action="version", version="agentik-harness %s" % VERSION)
    subs = parser.add_subparsers(dest="verb", metavar="<verb>")

    p_sync = subs.add_parser("sync", help=VERB_SUMMARIES["sync"])
    p_sync.add_argument("--host", choices=("agy", "claude", "auggie", "all"), default="all")
    p_sync.add_argument("--plugin-dir", default=None, help="override Antigravity plugin destination")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--json", action="store_true")
    p_sync.add_argument("repos", nargs="*", metavar="REPO")

    p_band = subs.add_parser("band", help=VERB_SUMMARIES["band"])
    p_band.add_argument("--repo", default=None)
    p_band.add_argument("--refresh", action="store_true")
    p_band.add_argument("--json", action="store_true")

    p_vocab = subs.add_parser("vocabulary", help=VERB_SUMMARIES["vocabulary"])
    p_vocab.add_argument("action", nargs="?", choices=("check",), default="check")
    p_vocab.add_argument("files", nargs="*", metavar="FILE")
    p_vocab.add_argument("--repo", default=None)
    p_vocab.add_argument("--vocabulary", default=None, help="explicit vocabulary.yaml path")
    p_vocab.add_argument("--json", action="store_true")

    p_render = subs.add_parser("render", help=VERB_SUMMARIES["render"])
    p_render.add_argument("--repo", default=None)
    p_render.add_argument("--check", action="store_true")
    p_render.add_argument("--agents-md", action="store_true", default=True)

    p_ask = subs.add_parser("ask", help=VERB_SUMMARIES["ask"])
    p_ask.add_argument("numbers", nargs="*", type=int, metavar="N")
    p_ask.add_argument("--repo", default=None)
    p_ask.add_argument("--format", choices=("agy", "claude"), default="agy")

    p_spawn = subs.add_parser("spawn", help=VERB_SUMMARIES["spawn"])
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

    p_respawn = subs.add_parser("respawn", help=VERB_SUMMARIES["respawn"])
    p_respawn.add_argument("--charter", required=True)
    p_respawn.add_argument("--state", default=None)
    p_respawn.add_argument("--title", default=None)
    p_respawn.add_argument("--model", default="pro")
    p_respawn.add_argument("--project-id", default=None)
    p_respawn.add_argument("--environment-id", default=None)
    p_respawn.add_argument("--dry-run", action="store_true")
    p_respawn.add_argument("--json", action="store_true")

    p_status = subs.add_parser("status", help=VERB_SUMMARIES["status"])
    p_status.add_argument("--json", action="store_true")

    p_sline = subs.add_parser("statusline", help=VERB_SUMMARIES["statusline"])
    p_sline.add_argument("--no-color", action="store_true")

    p_hook = subs.add_parser("hook", help=VERB_SUMMARIES["hook"])
    p_hook.add_argument(
        "event",
        choices=("SessionStart", "PreInvocation", "PostInvocation", "PreToolUse", "PostToolUse", "Stop"),
    )

    p_doctor = subs.add_parser("doctor", help=VERB_SUMMARIES["doctor"])
    p_doctor.add_argument("--json", action="store_true")

    p_desc = subs.add_parser("describe", help=VERB_SUMMARIES["describe"])
    p_desc.add_argument("words", nargs="*")
    p_desc.add_argument("--json", action="store_true")

    p_inst = subs.add_parser("install-cli", help=VERB_SUMMARIES["install-cli"])
    p_inst.add_argument("--prefix", default=None)
    p_inst.add_argument("--force", action="store_true")

    return parser


def main(argv=None, out=None, err=None):
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    if argv is None:
        with contextlib.suppress(ImportError):
            import agentik_install
            agentik_install.restore_parent_env()
        argv = sys.argv[1:]
    argv = list(argv)

    if argv and not argv[0].startswith("-") and argv[0] not in VERBS:
        word = argv[0]
        err.write("agentik harness: no verb '%s'\n" % word)
        near = difflib.get_close_matches(word, list(VERBS), n=1, cutoff=0.6)
        err.write("next: agentik harness %s--help\n" % ("%s " % near[0] if near else ""))
        return 2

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

    if not args.verb:
        err.write("agentik harness: name a verb: %s\n" % ", ".join(VERBS))
        return 2
    return VERBS[args.verb](args, out, err)
