"""Lifecycle hook handlers for Antigravity (`agy`) and Augment Code (`auggie`).

Antigravity (`--host agy`, camelCase `hooks.md` contract):
- Always reads JSON from `stdin` and writes JSON to `stdout` with exit 0.
- `PreToolUse` denies unsafe or gated calls via `{"decision": "deny", "reason": "..."}`.
- `SessionStart` and `PreInvocation` render a zero-token inline status banner via
  `injectSteps[].systemMessage.metadata.user_markdown`, adding a model `systemMessage`
  only when the pacing band or context mark transitions into action.

Auggie (`--host auggie`, `settings.json` hook contract):
- `SessionStart`, `UserPromptSubmit`, and `Stop` render the unified single-line status
  bar into top-level `systemMessage` (shown directly to the user in zero model tokens),
  appending `hookSpecificOutput.additionalContext` only at `CHECKPOINT` or `RESPAWN`.
- `PreToolUse` blocks edit-gated paths (`DECISIONS.md`, `CLAUDE.md`, `AGENTS.md`) and
  configured `command_guards`.
"""

import json
import os
import re
import sys

from .band import collect_band_snapshot, format_band_markdown, state_dir
from .decisions_bridge import is_gated_path
from .statusline import render_statusline
from .vocabulary import check_files, check_text, discover_vocabulary, load_vocabulary_spec
from .yaml_lite import find_git_top, load_merged_preferences

__all__ = ["cmd_hook", "handle_auggie_hook_event", "handle_hook_event"]

OWNER_DOC_NAMES = frozenset({"OPEN-QUESTIONS.md", "HANDOFF.md", "NICE_TO_HAVE.md", "README.md"})
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _save_meter_notifications(conversation_id, band_name, mark_name, env=None):
    if not conversation_id:
        return
    mpath = os.path.join(state_dir(env), "sessions", conversation_id, "meter.json")
    if not os.path.isfile(mpath):
        return
    try:
        with open(mpath, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["last_notified_band"] = band_name
        doc["last_notified_mark"] = mark_name
        tmp = mpath + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
        os.replace(tmp, mpath)
    except (OSError, ValueError):
        pass


def _resolve_hook_workspace(payload):
    cands = [
        payload.get("cwd"),
        payload.get("workspace_root"),
        payload.get("workspaceRoot"),
    ] + list(payload.get("workspacePaths") or [])
    for c in cands:
        if c and isinstance(c, str):
            top = find_git_top(c)
            if top:
                return top
    for c in cands:
        if c and isinstance(c, str):
            return c
    return os.getcwd()


def _extract_payload_model(payload):
    m = payload.get("model")
    if isinstance(m, dict):
        return m.get("id") or m.get("display_name") or None
    if isinstance(m, str) and m.strip():
        return m.strip()
    for k in ("modelId", "modelName", "model_id"):
        if isinstance(payload.get(k), str) and payload[k].strip():
            return payload[k].strip()
    return None


def _handle_session_or_pre_invocation(event, payload, env=None):
    cwd = _resolve_hook_workspace(payload)
    cid = payload.get("conversationId") or "local"
    tpath = payload.get("transcriptPath")
    snap = collect_band_snapshot(
        cwd=cwd,
        refresh=(event == "SessionStart"),
        conversation_id=cid,
        transcript_path=tpath,
        env=env,
        model=_extract_payload_model(payload),
    )
    banner = format_band_markdown(snap)
    band_info = snap["band"]
    ctx_info = snap["context"]
    band_name = band_info["band"]
    mark_name = ctx_info.get("mark", "OK")

    notices = []
    prev_band = ctx_info.get("last_notified_band", "steady")
    prev_mark = ctx_info.get("last_notified_mark", "OK")

    if band_name != "steady" and (event == "SessionStart" or band_name != prev_band):
        notices.append(
            "Agentik pacing band is `%s`: %s (build model `%s`, max workers %d)."
            % (band_name, band_info["action"], band_info["build_model"], band_info["max_workers"])
        )
    if mark_name == "RESPAWN":
        notices.append(
            "Agentik context meter reached RESPAWN (%dk/%dk tokens). Do not compact: "
            "update the sitting charter (`Done-ness`, `Handover`, `Next act`), commit by "
            "explicit path, and run `agentik harness respawn --charter <charter.md>`."
            % (
                int(round(ctx_info.get("estimated_tokens", 0) / 1000.0)),
                int(round(ctx_info.get("ceiling_tokens", 350000) / 1000.0)),
            )
        )
    elif mark_name == "CHECKPOINT" and (event == "SessionStart" or prev_mark == "OK"):
        notices.append(
            "Agentik context meter reached CHECKPOINT (%dk/%dk tokens). Finish the current "
            "unit of work cleanly and prepare the sitting charter for handover before 315k."
            % (
                int(round(ctx_info.get("estimated_tokens", 0) / 1000.0)),
                int(round(ctx_info.get("ceiling_tokens", 350000) / 1000.0)),
            )
        )

    _save_meter_notifications(cid, band_name, mark_name, env=env)
    sys_text = " ".join(notices)
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": sys_text,
                    "metadata": {"user_markdown": banner},
                }
            }
        ]
    }


def _check_ask_question_args(args, cwd):
    prefs, _ = load_merged_preferences(cwd=cwd)
    ban_em_dash = bool((prefs.get("narrative") or {}).get("ban_em_dash", True))
    vpath = discover_vocabulary(cwd)
    spec = load_vocabulary_spec(vpath) if vpath else None

    questions = args.get("questions") or []
    for idx, q in enumerate(questions, 1):
        if not isinstance(q, dict):
            continue
        texts = [str(q.get("question") or "")] + [str(o) for o in (q.get("options") or [])]
        joined = "\n".join(texts)
        if ban_em_dash and "\u2014" in joined:
            return (
                "Question %d contains an em-dash; restate options and prose with plain punctuation "
                "(colon, comma, or period) before calling ask_question." % idx
            )
        if spec is not None:
            hits = [
                h for h in check_text(joined, spec, rel_path="OPEN-QUESTIONS.md", owner_facing=True)
                if h["severity"] == "error"
            ]
            if hits:
                h0 = hits[0]
                return (
                    "Question %d violates project vocabulary on %r (%s); rephrase in project "
                    "terms before asking the owner." % (idx, h0["match"], h0["fix"])
                )
    return None


def _check_command_guards(cmd_line, cwd, env=None):
    if not cmd_line:
        return None
    prefs, _ = load_merged_preferences(cwd=cwd, env=env)
    for guard in prefs.get("command_guards") or []:
        if not isinstance(guard, dict):
            continue
        pat = guard.get("deny_pattern")
        if not pat:
            continue
        allow_pat = guard.get("allow_pattern")
        if re.search(str(pat), cmd_line):
            if allow_pat and re.search(str(allow_pat), cmd_line):
                continue
            reason = str(guard.get("reason") or "Command blocked by .agentik/config.yaml guard.")
            return reason
    return None


def _handle_pre_tool_use(payload, env=None):
    env = os.environ if env is None else env
    cwd = payload.get("cwd") or os.getcwd()
    tool = payload.get("toolCall") or {}
    name = str(tool.get("name") or "")
    args = tool.get("args") or {}

    if name in ("write_file", "edit_file", "replace_file_content", "multi_replace_file_content"):
        target = args.get("Path") or args.get("TargetFile") or args.get("file_path")
        if target and env.get("AGENTIK_ALLOW_GATED_EDIT") != "1":
            gated, gfile = is_gated_path(target, cwd=cwd)
            if gated:
                return {
                    "decision": "deny",
                    "reason": (
                        "%s is protected by %s; update DECISIONS.md through `agentik decisions` "
                        "and regenerate via `agentik harness render` rather than editing directly."
                        % (os.path.basename(target), gfile)
                    ),
                }

    if name == "ask_question":
        why = _check_ask_question_args(args, cwd)
        if why:
            return {"decision": "deny", "reason": why}

    if name == "run_command":
        cmd_line = str(args.get("CommandLine") or "")
        why = _check_command_guards(cmd_line, cwd, env=env)
        if why:
            return {"decision": "deny", "reason": why}

    return {"decision": "allow"}


def _handle_post_tool_use(payload):
    # PostToolUse only supports {} or {"overwriteResult": ...}; never clobber write_file output.
    _ = payload
    return {}


def _handle_post_invocation(payload):
    cwd = payload.get("cwd") or os.getcwd()
    _ = cwd
    return {}


def _handle_stop(payload, env=None):
    if payload.get("continuationActive"):
        return {"decision": "stop"}
    cwd = payload.get("cwd") or os.getcwd()
    cid = payload.get("conversationId")
    tpath = payload.get("transcriptPath")
    if cid and tpath:
        collect_band_snapshot(
            cwd=cwd,
            refresh=False,
            conversation_id=cid,
            transcript_path=tpath,
            env=env,
            model=_extract_payload_model(payload),
        )
    return {"decision": "stop"}


def handle_auggie_hook_event(event, payload, env=None):
    """Handle Auggie (`settings.json`) lifecycle events and emit the single-line status bar."""
    env = os.environ if env is None else env
    payload = dict(payload or {})
    cwd = _resolve_hook_workspace(payload)

    if event == "PreToolUse":
        tool = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        tname = str(payload.get("tool_name") or tool.get("name") or "").lower()
        tinput = (
            payload.get("tool_input")
            if isinstance(payload.get("tool_input"), dict)
            else (tool.get("args") if isinstance(tool.get("args"), dict) else {})
        )
        if any(k in tname for k in ("write", "edit", "save", "str-replace", "create")):
            target = (
                tinput.get("path")
                or tinput.get("file_path")
                or tinput.get("Path")
                or tinput.get("TargetFile")
            )
            if target and env.get("AGENTIK_ALLOW_GATED_EDIT") != "1":
                gated, gfile = is_gated_path(target, cwd=cwd)
                if gated:
                    why = (
                        "%s is protected by %s; update DECISIONS.md through `agentik decisions` "
                        "and regenerate via `agentik harness render` rather than editing directly."
                        % (os.path.basename(str(target)), gfile)
                    )
                    return {
                        "continue": False,
                        "stopReason": why,
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": why,
                        },
                    }
        if tname in ("bash", "launch-process", "run_command", "shell"):
            cmd_line = str(
                tinput.get("command") or tinput.get("CommandLine") or ""
            )
            why = _check_command_guards(cmd_line, cwd, env=env)
            if why:
                return {
                    "continue": False,
                    "stopReason": why,
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": why,
                    },
                }
        return {"continue": True}

    if event in ("SessionStart", "UserPromptSubmit", "PreInvocation", "Stop"):
        payload.setdefault("hook_event_name", event)
        line = render_statusline(payload, color=True, host="auggie", env=env)
        sid = str(
            payload.get("session_id")
            or payload.get("conversation_id")
            or payload.get("conversationId")
            or env.get("AUGMENT_SESSION_ID")
            or os.path.basename(cwd.rstrip(os.sep))
            or "default"
        )
        safe_sid = _SAFE_ID_RE.sub("_", sid)[:96] or "default"
        cpath = os.path.join(state_dir(env), "statusline", "auggie-%s.json" % safe_sid)
        notice = ""
        if os.path.isfile(cpath):
            try:
                with open(cpath, encoding="utf-8") as fh:
                    cdoc = json.load(fh)
                mark = cdoc.get("mark", "OK")
                tok_k = int(round((cdoc.get("estimated_tokens") or 0) / 1000.0))
                ceil_k = int(round((cdoc.get("ceiling_tokens") or 140000) / 1000.0))
                if mark == "RESPAWN":
                    notice = (
                        "Agentik context meter reached RESPAWN (%dk/%dk tokens). "
                        "Write a concise sitting handover in history/sittings/ and start a fresh session rather than compacting."
                        % (tok_k, ceil_k)
                    )
                elif mark == "CHECKPOINT" and event in ("SessionStart", "UserPromptSubmit"):
                    notice = (
                        "Agentik context meter reached CHECKPOINT (%dk/%dk tokens). "
                        "Finish the current unit cleanly and prepare handover before %dk."
                        % (tok_k, ceil_k, int(round(ceil_k * 0.9)))
                    )
            except (OSError, ValueError):
                pass
        resp = {"systemMessage": line, "continue": True}
        if notice and event in ("SessionStart", "UserPromptSubmit"):
            resp["hookSpecificOutput"] = {
                "hookEventName": event,
                "additionalContext": notice,
            }
        return resp

    return {"continue": True}


def handle_hook_event(event, payload, env=None, host="auto"):
    resolved = host
    if resolved == "auto":
        if event == "UserPromptSubmit" or (
            isinstance(payload, dict)
            and ("tool_input" in payload or "hook_event_name" in payload)
            and "conversationId" not in payload
        ):
            resolved = "auggie"
        else:
            resolved = "agy"

    if resolved == "auggie":
        return handle_auggie_hook_event(event, payload, env=env)

    if event in ("SessionStart", "PreInvocation"):
        return _handle_session_or_pre_invocation(event, payload, env=env)
    if event == "PreToolUse":
        return _handle_pre_tool_use(payload, env=env)
    if event == "PostToolUse":
        return _handle_post_tool_use(payload)
    if event == "PostInvocation":
        return _handle_post_invocation(payload)
    if event == "Stop":
        return _handle_stop(payload, env=env)
    _ = check_files
    return {}


def cmd_hook(args, out, err):
    _ = err
    env = getattr(args, "_env", None)
    host = getattr(args, "host", "auto") or "auto"
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    resp = handle_hook_event(args.event, payload, env=env, host=host)
    out.write(json.dumps(resp) + "\n")
    return 0
