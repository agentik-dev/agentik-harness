"""GUIDE section 11 plug (`agentik.describe/1` and `agentik.config/1`)."""

import json
import os

from . import VERSION
from .sync import default_agy_plugin_dir
from .vocabulary import discover_vocabulary
from .yaml_lite import load_merged_preferences

__all__ = ["cmd_describe", "config_object", "describe_object"]

TOOL = "harness"
REPO = "agentik-dev/agentik-harness"
PLUGIN = "harness@agentik"
SUMMARY = "Compiles Agentik preferences and project vocabulary across Antigravity, Claude Code, and Auggie."

NEEDS = [
    {
        "name": "git",
        "kind": "program",
        "why": "finds repo top levels and checks edit-gates",
        "optional": False,
    },
    {
        "name": "agy",
        "kind": "program",
        "why": "queries Antigravity usage windows and validates the native plugin",
        "optional": True,
    },
    {
        "name": "decisions@agentik",
        "kind": "plugin",
        "why": "maintains DECISIONS.md and OPEN-QUESTIONS.md",
        "optional": True,
    },
    {
        "name": "respeak@agentik",
        "kind": "plugin",
        "why": "renders narratives in ELI5, BLUF, and technical modes",
        "optional": True,
    },
]

READS = [
    {"kind": "config", "name": "settings", "argv": ["describe", "config", "--json"]},
    {"kind": "doctor", "name": "doctor", "argv": ["doctor", "--json"]},
    {"kind": "status", "name": "band", "argv": ["band", "--json"]},
    {"kind": "status", "name": "status", "argv": ["status", "--json"]},
]

SUMMARIES = {
    "context.ceiling_tokens": "The token ceiling on Antigravity 1M context windows before clean charter respawn.",
    "alignment.max_parallel_workers": "Default maximum active builder subagents per sitting.",
    "alignment.cutoff_severity": "Lowest severity built in active runs before deferring to NICE_TO_HAVE.md.",
    "pacing.steady_max_5h": "Five-hour usage fraction below which steady frontier pacing holds.",
    "pacing.reserve_5h": "Five-hour usage fraction at which reserve sleeps until window reset.",
    "agy.plugin_dir": "Where sync writes the native Antigravity agentik-agy plugin.",
    "vocabulary.path": "Active .agentik/vocabulary.yaml discovered for this directory.",
}


def _verbs_list():
    from .cli import VERB_SUMMARIES, VERBS
    return [
        {"name": name, "summary": VERB_SUMMARIES[name], "top": False}
        for name in VERBS
    ]


def describe_object():
    return {
        "schema": "agentik.describe/1",
        "ok": True,
        "tool": TOOL,
        "version": VERSION,
        "summary": SUMMARY,
        "repo": REPO,
        "plugin": PLUGIN,
        "needs": NEEDS,
        "verbs": _verbs_list(),
        "reads": READS,
    }


def _make_setting(key, value, default, stype, layer="default", path=None):
    return {
        "key": key,
        "value": value,
        "default": default,
        "type": stype,
        "choices": None,
        "summary": SUMMARIES[key],
        "source": {"layer": layer, "path": path, "line": None},
        "change": {
            "kind": "file",
            "command": "agentik harness sync",
            "path": path,
            "block": None,
            "note": "Edit preferences.yaml or .agentik/config.yaml, then run `agentik harness sync`.",
        },
        "live": True,
        "values": [] if value is None else [{"layer": layer, "value": value}],
    }


def config_object(key=None, cwd=None, env=None):
    cwd = os.getcwd() if cwd is None else cwd
    env = os.environ if env is None else env
    prefs, layers = load_merged_preferences(cwd=cwd, env=env)
    active_layer = "default"
    active_path = None
    for ly in layers:
        if ly["present"] and ly["path"]:
            active_layer = ly["name"]
            active_path = ly["path"]

    vpath = discover_vocabulary(cwd)
    pdir = default_agy_plugin_dir(env)
    rows = [
        _make_setting(
            "context.ceiling_tokens",
            int((prefs.get("context") or {}).get("ceiling_tokens", 350000)),
            350000,
            "integer",
            active_layer,
            active_path,
        ),
        _make_setting(
            "alignment.max_parallel_workers",
            int((prefs.get("alignment") or {}).get("max_parallel_workers", 1)),
            1,
            "integer",
            active_layer,
            active_path,
        ),
        _make_setting(
            "alignment.cutoff_severity",
            str((prefs.get("alignment") or {}).get("cutoff_severity", "S3")),
            "S3",
            "string",
            active_layer,
            active_path,
        ),
        _make_setting(
            "pacing.steady_max_5h",
            float((prefs.get("pacing") or {}).get("steady_max_5h", 0.65)),
            0.65,
            "number",
            active_layer,
            active_path,
        ),
        _make_setting(
            "pacing.reserve_5h",
            float((prefs.get("pacing") or {}).get("reserve_5h", 0.92)),
            0.92,
            "number",
            active_layer,
            active_path,
        ),
        _make_setting("agy.plugin_dir", pdir, pdir, "path", "default", None),
        _make_setting("vocabulary.path", vpath, None, "path", "repo" if vpath else "default", vpath),
    ]
    if key is not None:
        rows = [r for r in rows if r["key"] == key]
    return {
        "schema": "agentik.config/1",
        "ok": True,
        "tool": TOOL,
        "layers": layers,
        "settings": rows,
        "warnings": [],
    }


def cmd_describe(args, out, err):
    words = list(args.words or [])
    if not args.json or (words and words[0] != "config") or len(words) > 2:
        err.write("describe takes `describe --json` or `describe config --json [KEY]`\n")
        return 2
    if not words:
        out.write(json.dumps(describe_object(), indent=2) + "\n")
        return 0
    key = words[1] if len(words) == 2 else None
    out.write(json.dumps(config_object(key=key), indent=2) + "\n")
    return 0
