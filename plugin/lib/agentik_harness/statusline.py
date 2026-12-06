"""Dynamic TUI status bar renderer for Antigravity CLI (`/statusline` and `settings.json`).

Reads Antigravity's statusLine JSON state from `stdin` in <5 ms (zero subprocess calls),
updates `~/.local/state/agentik-harness/sessions/<cid>/meter.json` with exact live token,
quota, workspace, and subagent telemetry for `agentik-observer`, and prints a compact
ANSI status bar showing repo, state, model, 350K context ceiling bar, quota pacing band,
active helpers, and open owner decisions.
"""

import json
import os
import sys
import time

from .band import (
    _count_open_questions,
    classify_band,
    read_agy_usage,
    state_dir,
)
from .yaml_lite import find_git_top, load_merged_preferences

__all__ = ["cmd_statusline", "render_statusline"]

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
CYAN = "\033[36m"


def _pick_workspace(payload):
    ws = payload.get("workspace") if isinstance(payload.get("workspace"), dict) else {}
    candidates = [
        ws.get("project_dir"),
        ws.get("current_dir"),
        payload.get("cwd"),
    ]
    for c in candidates:
        if c and isinstance(c, str):
            top = find_git_top(c)
            if top:
                return top
    for c in candidates:
        if c and isinstance(c, str):
            return os.path.abspath(c)
    return os.getcwd()


def _quota_map_to_usage_doc(quota_map):
    if not isinstance(quota_map, dict) or not quota_map:
        return None
    buckets = []
    for bid, info in quota_map.items():
        if not isinstance(info, dict):
            continue
        entry = {"id": str(bid)}
        if "remaining_fraction" in info and info["remaining_fraction"] is not None:
            entry["remaining_fraction"] = info["remaining_fraction"]
        if info.get("reset_time"):
            entry["reset_time"] = info["reset_time"]
        buckets.append(entry)
    if not buckets:
        return None
    return {"command": {"data": {"groups": [{"name": "Antigravity", "buckets": buckets}]}}}


def _cache_usage_doc(usage_doc, env=None):
    if not usage_doc:
        return
    sdir = state_dir(env)
    cache_path = os.path.join(sdir, "agy-usage.json")
    try:
        os.makedirs(sdir, exist_ok=True)
        tmp = cache_path + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(usage_doc, fh)
        os.replace(tmp, cache_path)
    except OSError:
        pass


def _extract_exact_tokens(payload):
    cw = payload.get("context_window")
    if not isinstance(cw, dict):
        return None
    cur = cw.get("current_usage")
    if isinstance(cur, dict):
        total = (
            int(cur.get("input_tokens") or 0)
            + int(cur.get("cache_read_input_tokens") or 0)
            + int(cur.get("cache_creation_input_tokens") or 0)
            + int(cur.get("output_tokens") or 0)
        )
        if total > 0:
            return total
    used_pct = cw.get("used_percentage")
    win_size = cw.get("context_window_size")
    if used_pct is not None and win_size:
        est = int(round((float(used_pct) / 100.0) * float(win_size)))
        if est > 0:
            return est
    return None


def _bar(ratio, width=8):
    clamped = max(0.0, min(1.0, float(ratio)))
    filled = int(round(clamped * width))
    return ("\u2588" * filled) + ("\u2591" * (width - filled))


def _persist_live_telemetry(cid, payload, workspace, model_label, tokens, ceiling, mark, band_info, env=None):
    if not cid:
        return
    sdir = state_dir(env)
    cdir = os.path.join(sdir, "sessions", cid)
    mpath = os.path.join(cdir, "meter.json")
    prev = {}
    if os.path.isfile(mpath):
        try:
            with open(mpath, encoding="utf-8") as fh:
                prev = json.load(fh)
        except (OSError, ValueError):
            prev = {}

    subagents = payload.get("subagents") if isinstance(payload.get("subagents"), list) else []
    running_subs = [s for s in subagents if isinstance(s, dict) and s.get("status") == "running"]

    doc = {
        "conversation_id": cid,
        "conversation_title": payload.get("conversation_title") or prev.get("conversation_title", ""),
        "workspace": workspace,
        "model": model_label,
        "agent_state": payload.get("agent_state") or "idle",
        "tool_confirmation_pending": bool(payload.get("tool_confirmation_pending", False)),
        "running_subagents": len(running_subs),
        "task_count": int(payload.get("task_count") or 0),
        "estimated_tokens": int(tokens),
        "ceiling_tokens": int(ceiling),
        "ratio": round(tokens / float(ceiling), 4) if ceiling > 0 else 0.0,
        "mark": mark,
        "last_notified_mark": prev.get("last_notified_mark", "OK"),
        "last_notified_band": prev.get("last_notified_band", "steady"),
        "band": band_info.get("band", "steady"),
        "quota_bucket": band_info.get("bucket", "gemini"),
        "used_5h": band_info.get("used_5h"),
        "used_7d": band_info.get("used_7d"),
        "reset_5h": band_info.get("reset_5h"),
        "updated_at_epoch": round(time.time(), 3),
    }
    try:
        os.makedirs(cdir, exist_ok=True)
        tmp = mpath + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
        os.replace(tmp, mpath)
    except OSError:
        pass


def _observer_line(env=None, now=None):
    env = os.environ if env is None else env
    now = time.time() if now is None else float(now)
    xdg = env.get("XDG_STATE_HOME")
    if xdg:
        base = os.path.abspath(os.path.expanduser(xdg))
    else:
        home = env.get("HOME") or os.path.expanduser("~")
        base = os.path.join(os.path.abspath(home), ".local", "state")
    hpath = os.path.join(base, "agentik-observer", "headline.json")
    if not os.path.isfile(hpath):
        return None
    try:
        age = now - os.path.getmtime(hpath)
        if age > 86400:
            return None
        with open(hpath, encoding="utf-8") as fh:
            doc = json.load(fh)
        headline = str(doc.get("headline") or doc.get("line") or "").strip()
        if not headline:
            return None
        fresh_s = int(doc.get("fresh_s") or 300)
        if age > fresh_s:
            mins = int(age // 60)
            return "Observer (%dm ago): stale; is watch running?" % mins
        return headline if headline.startswith("Observer") else ("Observer: %s" % headline)
    except (OSError, ValueError):
        return None


def render_statusline(payload, color=True, env=None, now=None):
    env = os.environ if env is None else env
    now = time.time() if now is None else float(now)
    if env.get("NO_COLOR"):
        color = False

    workspace = _pick_workspace(payload)
    repo_label = os.path.basename(workspace.rstrip(os.sep)) or workspace
    prefs, _ = load_merged_preferences(cwd=workspace, env=env)
    ctx_cfg = prefs.get("context") or {}
    ceiling = int(ctx_cfg.get("ceiling_tokens", 350000))
    cp_pct = float(ctx_cfg.get("checkpoint_pct", 0.80))
    rs_pct = float(ctx_cfg.get("respawn_pct", 0.90))

    tokens = _extract_exact_tokens(payload)
    if tokens is None:
        from .band import _estimate_transcript_tokens
        tokens = _estimate_transcript_tokens(payload.get("transcript_path"))
    ratio = (tokens / float(ceiling)) if ceiling > 0 else 0.0
    if ratio >= rs_pct:
        mark = "RESPAWN"
    elif ratio >= cp_pct:
        mark = "CHECKPOINT"
    else:
        mark = "OK"

    raw_usage = _quota_map_to_usage_doc(payload.get("quota"))
    if raw_usage is not None:
        _cache_usage_doc(raw_usage, env=env)
    else:
        raw_usage, _ = read_agy_usage(refresh=False, ttl_seconds=600, env=env, now=now)

    model_obj = payload.get("model") if isinstance(payload.get("model"), dict) else {}
    model_id = str(model_obj.get("id") or "")
    model_display = str(model_obj.get("display_name") or "")
    raw_model_str = str(payload.get("model")) if isinstance(payload.get("model"), str) else ""
    model_label = model_display or model_id or raw_model_str or "auto"
    band_info = classify_band(
        raw_usage, prefs=prefs, now=now, model=(model_id or model_label)
    )
    cid = str(payload.get("conversation_id") or payload.get("session_id") or "")
    _persist_live_telemetry(cid, payload, workspace, model_label, tokens, ceiling, mark, band_info, env=env)

    raw_state = str(payload.get("agent_state") or "idle")
    if payload.get("tool_confirmation_pending"):
        state_lbl, state_col = "APPROVE?", YELLOW
    elif raw_state in ("working", "tool_use", "reviewing", "initializing"):
        state_lbl, state_col = "BUSY", CYAN
    elif raw_state == "error":
        state_lbl, state_col = "ERROR", RED
    else:
        state_lbl, state_col = "READY", GREEN

    mark_col = RED if mark == "RESPAWN" else (YELLOW if mark == "CHECKPOINT" else GREEN)
    bname = band_info["band"]
    band_col = RED if bname == "reserve" else (YELLOW if bname in ("conserve", "paced") else GREEN)

    ctx_k = int(round(tokens / 1000.0))
    ceil_k = int(round(ceiling / 1000.0))
    pct_i = int(round(ratio * 100))
    bar_str = _bar(ratio, width=8)

    width = int(payload.get("terminal_width") or 0)
    buckets = band_info.get("buckets") or {}
    if band_info.get("source_available"):
        u5 = int(round((band_info.get("used_5h") or 0.0) * 100))
        uw = int(round((band_info.get("used_7d") or 0.0) * 100))
        rst = band_info.get("reset_5h_in") or ""
        rst_part = (", %s" % rst) if rst else ""
        if "gemini" in buckets and "claude" in buckets:
            act = band_info.get("bucket") if band_info.get("bucket") in ("claude", "gemini") else "gemini"
            other = "gemini" if act == "claude" else "claude"
            other_uw = int(round((buckets[other].get("used_7d") or 0.0) * 100))
            if width == 0 or width >= 135:
                quota_txt = "%s (%s 5h %d%% · wk %d%% · %s wk %d%%%s)" % (
                    bname, act, u5, uw, other, other_uw, rst_part
                )
            else:
                quota_txt = "%s (%s 5h %d%% · wk %d%%%s)" % (
                    bname, act, u5, uw, rst_part
                )
        else:
            quota_txt = "%s (5h %d%% · wk %d%%%s)" % (bname, u5, uw, rst_part)
    else:
        quota_txt = bname

    subagents = payload.get("subagents") if isinstance(payload.get("subagents"), list) else []
    running_subs = sum(1 for s in subagents if isinstance(s, dict) and s.get("status") == "running")
    tasks = int(payload.get("task_count") or 0)
    open_q = _count_open_questions(workspace)

    if color:
        parts = [
            "%sAgentik%s" % (BOLD, RESET),
            "%s%s%s" % (CYAN, repo_label, RESET),
            "%s%s%s" % (state_col, state_lbl, RESET),
            model_label,
            "ctx %s%s %dk/%dk (%d%% %s)%s" % (mark_col, bar_str, ctx_k, ceil_k, pct_i, mark, RESET),
            "band %s%s%s" % (band_col, quota_txt, RESET),
        ]
    else:
        parts = [
            "Agentik",
            repo_label,
            state_lbl,
            model_label,
            "ctx %s %dk/%dk (%d%% %s)" % (bar_str, ctx_k, ceil_k, pct_i, mark),
            "band %s" % quota_txt,
        ]

    if running_subs or tasks:
        parts.append("helpers %d/%d" % (running_subs, tasks))
    if open_q:
        parts.append("decisions %d open" % open_q)

    if 0 < width < 110 and len(parts) > 5:
        # Drop model name first on narrow terminals so ctx + quota always fit.
        parts.pop(3)

    sep = (" %s·%s " % (DIM, RESET)) if color else " · "
    lines = [sep.join(parts)]
    obs = _observer_line(env=env, now=now)
    if obs:
        lines.append(("%s%s%s" % (DIM, obs, RESET)) if color else obs)
    return "\n".join(lines)


def cmd_statusline(args, out, err):
    _ = err
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    line = render_statusline(payload, color=(not args.no_color))
    out.write(line + "\n")
    return 0
