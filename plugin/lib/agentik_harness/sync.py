"""`sync`: compile declarative Agentik preferences into Antigravity, Claude Code, and Auggie targets."""

import json
import os

from .agy_assets import auggie_rules_markdown, render_agy_plugin_files
from .decisions_bridge import sync_agents_md
from .yaml_lite import find_git_top, load_merged_preferences

__all__ = ["cmd_sync", "default_agy_plugin_dir", "sync_targets"]


def default_agy_plugin_dir(env=None):
    env = os.environ if env is None else env
    override = env.get("AGENTIK_AGY_PLUGIN_DIR")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    home = env.get("HOME") or os.path.expanduser("~")
    return os.path.join(os.path.abspath(home), ".gemini", "config", "plugins", "agentik-agy")


def _write_if_changed(path, content, dry_run=False):
    old = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            old = fh.read()
    if old == content:
        return "fresh"
    if dry_run:
        return "would_write"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(content)
    os.replace(tmp, path)
    return "wrote"


def sync_targets(host="all", repos=None, plugin_dir=None, dry_run=False, env=None):
    env = os.environ if env is None else env
    repos = [os.path.abspath(r) for r in (repos or [os.getcwd()])]
    primary_cwd = repos[0] if repos else os.getcwd()
    prefs, layers = load_merged_preferences(cwd=primary_cwd, env=env)
    hosts = ("agy", "claude", "auggie") if host == "all" else (host,)
    actions = []

    if "agy" in hosts:
        pdir = os.path.abspath(os.path.expanduser(plugin_dir)) if plugin_dir else default_agy_plugin_dir(env)
        rendered = render_agy_plugin_files(prefs)
        for rel, content in sorted(rendered.items()):
            dst = os.path.join(pdir, rel)
            st = _write_if_changed(dst, content, dry_run=dry_run)
            actions.append({"host": "agy", "target": dst, "status": st})
        for r in repos:
            top = find_git_top(r) or r
            if os.path.isfile(os.path.join(top, "DECISIONS.md")):
                res = sync_agents_md(top, dry_run=dry_run)
                actions.append({
                    "host": "agy",
                    "target": res.get("path", os.path.join(top, "AGENTS.md")),
                    "status": res.get("status", "skipped"),
                })

    if "auggie" in hosts:
        rule_text = auggie_rules_markdown(prefs)
        for r in repos:
            top = find_git_top(r) or r
            dst = os.path.join(top, ".augment", "rules", "agentik.md")
            st = _write_if_changed(dst, rule_text, dry_run=dry_run)
            actions.append({"host": "auggie", "target": dst, "status": st})
            if os.path.isfile(os.path.join(top, "DECISIONS.md")):
                res = sync_agents_md(top, dry_run=dry_run)
                actions.append({
                    "host": "auggie",
                    "target": res.get("path", os.path.join(top, "AGENTS.md")),
                    "status": res.get("status", "skipped"),
                })

    if "claude" in hosts:
        home = env.get("HOME") or os.path.expanduser("~")
        inst_path = os.path.join(home, ".claude", "plugins", "installed_plugins.json")
        actions.append({
            "host": "claude",
            "target": inst_path,
            "status": "preserved" if os.path.isfile(inst_path) else "absent",
        })

    return {
        "ok": True,
        "host": host,
        "dry_run": bool(dry_run),
        "layers": [ly["path"] for ly in layers if ly["present"] and ly["path"]],
        "actions": actions,
    }


def cmd_sync(args, out, err):
    _ = err
    res = sync_targets(
        host=args.host,
        repos=args.repos,
        plugin_dir=args.plugin_dir,
        dry_run=args.dry_run,
    )
    if args.json:
        out.write(json.dumps(res, indent=2) + "\n")
        return 0
    for act in res["actions"]:
        out.write("sync [%s]: %s (%s)\n" % (act["host"], act["target"], act["status"]))
    return 0
