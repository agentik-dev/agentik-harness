"""`doctor`: verify Python floor, launcher on PATH, preferences, Antigravity plugin, and siblings."""

import json
import os
import shutil
import subprocess
import sys

from . import VERSION
from .sync import default_agy_plugin_dir
from .vocabulary import discover_vocabulary, load_vocabulary_spec
from .yaml_lite import load_merged_preferences

__all__ = ["cmd_doctor", "harness_checks", "run_doctor"]


def _check(name, status, detail, remedy=None):
    return {"name": name, "status": status, "detail": detail, "remedy": remedy}


def harness_checks(cwd=None, env=None, include_python=True):
    cwd = os.getcwd() if cwd is None else cwd
    env = os.environ if env is None else env
    checks = []

    if include_python:
        vi = sys.version_info
        py_ver = "%d.%d.%d" % (vi[0], vi[1], vi[2])
        if (vi[0], vi[1]) >= (3, 9):
            checks.append(_check("python", "ok", "%s (%s)" % (py_ver, sys.executable)))
        else:
            checks.append(_check("python", "fail", "%s is below 3.9" % py_ver, "install Python 3.9+"))

    try:
        prefs, layers = load_merged_preferences(cwd=cwd, env=env)
        present = [ly["name"] for ly in layers if ly["present"]]
        ceil = (prefs.get("context") or {}).get("ceiling_tokens", 350000)
        checks.append(
            _check("preferences", "ok", "layers [%s], ceiling %d tokens" % (", ".join(present), ceil))
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("preferences", "fail", "unreadable preferences: %s" % exc))

    pdir = default_agy_plugin_dir(env)
    manifest = os.path.join(pdir, "plugin.json")
    hooks_file = os.path.join(pdir, "hooks.json")
    if os.path.isfile(manifest) and os.path.isfile(hooks_file):
        checks.append(_check("agy-plugin", "ok", "%s (plugin.json + root hooks.json)" % pdir))
    else:
        checks.append(
            _check(
                "agy-plugin",
                "note",
                "not synced at %s yet; run `agentik harness sync --host agy`" % pdir,
            )
        )

    vpath = discover_vocabulary(cwd, env=env)
    if vpath:
        try:
            spec = load_vocabulary_spec(vpath)
            checks.append(
                _check(
                    "vocabulary",
                    "ok",
                    "%s (%d compiled rules)" % (vpath, len(spec.get("rules") or [])),
                )
            )
        except Exception as exc:  # noqa: BLE001
            checks.append(_check("vocabulary", "fail", "%s: %s" % (vpath, exc)))
    else:
        checks.append(_check("vocabulary", "note", "no .agentik/vocabulary.yaml in current directory"))

    return checks


def run_doctor(cwd=None, env=None):
    cwd = os.getcwd() if cwd is None else cwd
    env = os.environ if env is None else env
    checks = []

    # 1. Python floor (3.9+)
    vi = sys.version_info
    py_ver = "%d.%d.%d" % (vi[0], vi[1], vi[2])
    if (vi[0], vi[1]) >= (3, 9):
        checks.append(_check("python", "ok", "%s (%s)" % (py_ver, sys.executable)))
    else:
        checks.append(_check("python", "fail", "%s is below 3.9" % py_ver, "install Python 3.9+"))

    # 2. Launcher on PATH
    which_tool = shutil.which("agentik-harness", path=env.get("PATH"))
    if which_tool:
        try:
            proc = subprocess.run(
                [which_tool, "--version"], env=dict(env), capture_output=True, text=True, timeout=5
            )
            ver_line = proc.stdout.strip()
            if VERSION in ver_line:
                checks.append(_check("tool", "ok", "%s (%s)" % (ver_line, which_tool)))
            else:
                checks.append(
                    _check(
                        "tool",
                        "warn",
                        "%s on PATH reports %r, checkout is %s" % (which_tool, ver_line, VERSION),
                        "agentik-harness install-cli --force",
                    )
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            checks.append(_check("tool", "warn", "could not run %s: %s" % (which_tool, exc)))
    else:
        checks.append(
            _check(
                "tool",
                "warn",
                "agentik-harness is not on PATH yet",
                "plugin/bin/agentik-harness install-cli",
            )
        )

    # 3. Preferences layers
    try:
        prefs, layers = load_merged_preferences(cwd=cwd, env=env)
        present = [ly["name"] for ly in layers if ly["present"]]
        ceil = (prefs.get("context") or {}).get("ceiling_tokens", 350000)
        checks.append(
            _check("preferences", "ok", "layers [%s], ceiling %d tokens" % (", ".join(present), ceil))
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("preferences", "fail", "unreadable preferences: %s" % exc))

    # 4. Antigravity plugin
    pdir = default_agy_plugin_dir(env)
    manifest = os.path.join(pdir, "plugin.json")
    hooks_file = os.path.join(pdir, "hooks.json")
    if os.path.isfile(manifest) and os.path.isfile(hooks_file):
        checks.append(_check("agy-plugin", "ok", "%s (plugin.json + root hooks.json)" % pdir))
    else:
        checks.append(
            _check(
                "agy-plugin",
                "note",
                "not synced at %s yet; run `agentik harness sync --host agy`" % pdir,
            )
        )

    # 5. Vocabulary in current tree/repo
    vpath = discover_vocabulary(cwd, env=env)
    if vpath:
        try:
            spec = load_vocabulary_spec(vpath)
            checks.append(
                _check(
                    "vocabulary",
                    "ok",
                    "%s (%d compiled rules)" % (vpath, len(spec.get("rules") or [])),
                )
            )
        except Exception as exc:  # noqa: BLE001
            checks.append(_check("vocabulary", "fail", "%s: %s" % (vpath, exc)))
    else:
        checks.append(_check("vocabulary", "note", "no .agentik/vocabulary.yaml in current directory"))

    # 6. Sibling CLIs (optional)
    dec_bin = shutil.which("agentik-decisions", path=env.get("PATH"))
    checks.append(
        _check(
            "decisions",
            "ok" if dec_bin else "note",
            dec_bin if dec_bin else "agentik-decisions not on PATH (standalone bridge active)",
        )
    )

    failed = sum(1 for c in checks if c["status"] == "fail")
    warned = sum(1 for c in checks if c["status"] == "warn")
    return {
        "schema": "agentik.doctor/1",
        "ok": True,
        "tool": "harness",
        "failed": failed,
        "warned": warned,
        "checks": checks,
        "provider": "none",
    }


def cmd_doctor(args, out, err):
    _ = err
    doc = run_doctor()
    if args.json:
        out.write(json.dumps(doc, indent=2) + "\n")
    else:
        for c in doc["checks"]:
            tail = " (mend: %s)" % c["remedy"] if c.get("remedy") else ""
            out.write("%s %s: %s%s\n" % (c["status"], c["name"], c["detail"], tail))
        if not doc["failed"]:
            out.write(
                "\nNext commands:\n"
                "  Start an interactive project session:\n"
                "    agentik harness session\n"
                "    agentik harness session --host claude --profile orchestrator-opus --park\n"
                "  Run one non-interactive task:\n"
                '    agentik harness exec --host claude --model opus -- "<prompt>"\n'
                "  Open the live multi-project session and quota monitor:\n"
                "    agentik observer watch\n"
            )
    return 2 if doc["failed"] else 0
