"""Usage-window pacing (`steady`, `paced`, `conserve`, `reserve`) and context metering."""

import datetime
import json
import os
import shutil
import subprocess
import time

from .yaml_lite import find_git_top, load_merged_preferences

__all__ = [
    "classify_band",
    "cmd_band",
    "collect_band_snapshot",
    "format_band_markdown",
    "parse_iso_epoch",
    "read_agy_usage",
    "read_meter",
    "state_dir",
    "update_meter",
]

SEVEN_DAYS_SECONDS = 7 * 86400


def state_dir(env=None):
    env = os.environ if env is None else env
    xdg = env.get("XDG_STATE_HOME")
    if xdg:
        base = os.path.abspath(os.path.expanduser(xdg))
    else:
        home = env.get("HOME") or os.path.expanduser("~")
        base = os.path.join(os.path.abspath(home), ".local", "state")
    return os.path.join(base, "agentik-harness")


def parse_iso_epoch(ts):
    if not ts or not isinstance(ts, str):
        return None
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _fmt_duration(seconds):
    if seconds is None or seconds <= 0:
        return "now"
    sec = int(seconds)
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return "%dd%dh" % (days, hours)
    if hours > 0:
        return "%dh%02dm" % (hours, mins)
    return "%dm" % max(1, mins)


def read_agy_usage(refresh=False, ttl_seconds=180, env=None, now=None):
    """Return parsed `agy usage --json` snapshot, cached under state_dir for `ttl_seconds`."""
    env = os.environ if env is None else env
    now = time.time() if now is None else float(now)

    override = env.get("AGENTIK_AGY_USAGE_JSON")
    if override:
        if os.path.isfile(override):
            with open(override, encoding="utf-8") as fh:
                return json.load(fh), "override"
        return json.loads(override), "override"

    sdir = state_dir(env)
    cache_path = os.path.join(sdir, "agy-usage.json")
    if not refresh and os.path.isfile(cache_path):
        try:
            age = now - os.path.getmtime(cache_path)
            if age <= ttl_seconds:
                with open(cache_path, encoding="utf-8") as fh:
                    return json.load(fh), "cache"
        except (OSError, ValueError):
            pass

    search_path = env.get("PATH", "")
    home_bin = os.path.join(env.get("HOME") or os.path.expanduser("~"), ".local", "bin")
    full_path = "%s:%s" % (search_path, home_bin) if search_path else home_bin
    agy_bin = env.get("AGY_BIN") or shutil.which("agy", path=full_path)
    if not agy_bin:
        return None, "unavailable"

    try:
        proc = subprocess.run(
            [agy_bin, "usage", "--json"],
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=8,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            try:
                os.makedirs(sdir, exist_ok=True)
                tmp = cache_path + ".tmp.%d" % os.getpid()
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                os.replace(tmp, cache_path)
            except OSError:
                pass
            return data, "live"
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass

    if os.path.isfile(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as fh:
                return json.load(fh), "stale-cache"
        except (OSError, ValueError):
            pass
    return None, "unavailable"


def _extract_groups(raw):
    if not isinstance(raw, dict):
        return {}
    cmd = raw.get("command")
    data = cmd.get("data") if isinstance(cmd, dict) else raw.get("data", raw)
    groups = data.get("groups") if isinstance(data, dict) else []
    by_id = {}
    for g in groups or []:
        if not isinstance(g, dict):
            continue
        if g.get("id"):
            by_id[str(g["id"])] = g
        for b in g.get("buckets") or []:
            if isinstance(b, dict) and b.get("id"):
                by_id[str(b["id"])] = b
    return by_id


def classify_band(raw_usage, prefs=None, now=None):
    """Compute band (`steady`, `paced`, `conserve`, `reserve`), model routing, and sleep timer."""
    now = time.time() if now is None else float(now)
    prefs = prefs or {}
    pacing = prefs.get("pacing") or {}
    models = (prefs.get("models") or {}).get("agy") or {}
    alignment = prefs.get("alignment") or {}

    groups = _extract_groups(raw_usage)
    g5 = groups.get("gemini-5h")
    gw = groups.get("gemini-weekly")

    if not g5 and not gw:
        return {
            "band": "steady",
            "source_available": False,
            "used_5h": None,
            "used_7d": None,
            "pace_delta_7d": None,
            "reset_5h": None,
            "reset_7d": None,
            "reset_5h_in": None,
            "sleep_seconds": 0,
            "max_workers": int(alignment.get("max_parallel_workers", 1)),
            "cooldown_seconds": 0,
            "design_model": models.get("frontier", "pro"),
            "build_model": models.get("workhorse", "flash"),
            "routine_only": False,
            "action": "continue",
        }

    rem_5h = float(g5.get("remaining_fraction", 1.0)) if g5 else 1.0
    rem_7d = float(gw.get("remaining_fraction", 1.0)) if gw else 1.0
    used_5h = round(max(0.0, min(1.0, 1.0 - rem_5h)), 4)
    used_7d = round(max(0.0, min(1.0, 1.0 - rem_7d)), 4)

    reset_5h = g5.get("reset_time") if g5 else None
    reset_7d = gw.get("reset_time") if gw else None
    ep_5h = parse_iso_epoch(reset_5h)
    ep_7d = parse_iso_epoch(reset_7d)

    pace_delta = 0.0
    if ep_7d is not None:
        rem_sec = max(0.0, min(float(SEVEN_DAYS_SECONDS), ep_7d - now))
        elapsed_frac = 1.0 - (rem_sec / float(SEVEN_DAYS_SECONDS))
        pace_delta = round(used_7d - elapsed_frac, 4)

    res_5h = float(pacing.get("reserve_5h", 0.92))
    res_7d = float(pacing.get("reserve_7d", 0.95))
    con_5h = float(pacing.get("conserve_max_5h", 0.92))
    con_7d = float(pacing.get("conserve_max_7d", 0.85))
    pac_5h = float(pacing.get("paced_max_5h", 0.82))
    steady_5h = float(pacing.get("steady_max_5h", 0.65))
    steady_delta = float(pacing.get("steady_max_pace_delta", 0.08))
    buf = int(pacing.get("reset_buffer_seconds", 60))

    if used_5h >= res_5h or used_7d >= res_7d:
        band = "reserve"
        target_ep = ep_5h if (used_5h >= res_5h and ep_5h) else (ep_7d or ep_5h)
        sleep_s = max(buf, int((target_ep - now) + buf)) if target_ep else 900
        return {
            "band": band,
            "source_available": True,
            "used_5h": used_5h,
            "used_7d": used_7d,
            "pace_delta_7d": pace_delta,
            "reset_5h": reset_5h,
            "reset_7d": reset_7d,
            "reset_5h_in": _fmt_duration((ep_5h - now) if ep_5h else None),
            "sleep_seconds": sleep_s,
            "max_workers": 0,
            "cooldown_seconds": sleep_s,
            "design_model": models.get("workhorse_fast", "flash_lite"),
            "build_model": models.get("workhorse_fast", "flash_lite"),
            "routine_only": True,
            "action": "finish atomic commit, update sitting charter, and schedule wakeup in %ds" % sleep_s,
        }

    if used_5h >= pac_5h or used_7d >= con_7d or pace_delta >= float(pacing.get("paced_max_pace_delta", 0.15)):
        band = "conserve"
        return {
            "band": band,
            "source_available": True,
            "used_5h": used_5h,
            "used_7d": used_7d,
            "pace_delta_7d": pace_delta,
            "reset_5h": reset_5h,
            "reset_7d": reset_7d,
            "reset_5h_in": _fmt_duration((ep_5h - now) if ep_5h else None),
            "sleep_seconds": 0,
            "max_workers": 1,
            "cooldown_seconds": int(pacing.get("paced_cooldown_seconds", 90)) * 2,
            "design_model": models.get("workhorse", "flash"),
            "build_model": models.get("workhorse_fast", "flash_lite"),
            "routine_only": bool(pacing.get("routine_pivot_in_conserve", True)),
            "action": "step down model tier and pivot to well-scoped implementation and NICE_TO_HAVE.md items",
        }

    if used_5h >= steady_5h or pace_delta >= steady_delta:
        band = "paced"
        cd = int(pacing.get("paced_cooldown_seconds", 90))
        return {
            "band": band,
            "source_available": True,
            "used_5h": used_5h,
            "used_7d": used_7d,
            "pace_delta_7d": pace_delta,
            "reset_5h": reset_5h,
            "reset_7d": reset_7d,
            "reset_5h_in": _fmt_duration((ep_5h - now) if ep_5h else None),
            "sleep_seconds": 0,
            "max_workers": 1,
            "cooldown_seconds": cd,
            "design_model": models.get("frontier", "pro"),
            "build_model": models.get("workhorse_fast", "flash_lite"),
            "routine_only": False,
            "action": "1 serial worker, fast workhorse builds, %ds cooldown between packets" % cd,
        }

    _ = con_5h
    return {
        "band": "steady",
        "source_available": True,
        "used_5h": used_5h,
        "used_7d": used_7d,
        "pace_delta_7d": pace_delta,
        "reset_5h": reset_5h,
        "reset_7d": reset_7d,
        "reset_5h_in": _fmt_duration((ep_5h - now) if ep_5h else None),
        "sleep_seconds": 0,
        "max_workers": int(alignment.get("max_parallel_workers", 1)),
        "cooldown_seconds": 0,
        "design_model": models.get("frontier", "pro"),
        "build_model": models.get("workhorse", "flash"),
        "routine_only": False,
        "action": "continue",
    }


def _estimate_transcript_tokens(transcript_path):
    """Read exact `PLANNER_RESPONSE` token counts from `transcript.jsonl`, or estimate from size."""
    if not transcript_path or not os.path.isfile(transcript_path):
        return 0
    try:
        size = os.path.getsize(transcript_path)
        with open(transcript_path, "rb") as fh:
            if size > 131072:
                fh.seek(size - 131072)
            tail = fh.read().decode("utf-8", errors="replace")
        for line in reversed(tail.splitlines()):
            s = line.strip()
            if not s or '"PLANNER_RESPONSE"' not in s:
                continue
            try:
                rec = json.loads(s)
            except ValueError:
                continue
            if rec.get("type") == "PLANNER_RESPONSE" and "input_tokens" in rec:
                exact = (
                    int(rec.get("input_tokens") or 0)
                    + int(rec.get("cache_read_tokens") or 0)
                    + int(rec.get("output_tokens") or 0)
                )
                if exact > 0:
                    return exact
    except OSError:
        pass

    full_cand = os.path.join(os.path.dirname(transcript_path), "transcript_full.jsonl")
    target = full_cand if os.path.isfile(full_cand) else transcript_path
    try:
        size_bytes = os.path.getsize(target)
    except OSError:
        return 0
    # Empirical JSONL ratio (~4.2 bytes per token across tool outputs + messages).
    return int(size_bytes / 4.2)


def update_meter(conversation_id, transcript_path=None, workspace=None, model_name=None,
                 prefs=None, env=None, band_name=None):
    prefs = prefs or {}
    ctx_cfg = prefs.get("context") or {}
    ceiling = int(ctx_cfg.get("ceiling_tokens", 350000))
    cp_pct = float(ctx_cfg.get("checkpoint_pct", 0.80))
    rs_pct = float(ctx_cfg.get("respawn_pct", 0.90))

    tokens = _estimate_transcript_tokens(transcript_path)
    ratio = round(tokens / float(ceiling), 4) if ceiling > 0 else 0.0
    if ratio >= rs_pct:
        mark = "RESPAWN"
    elif ratio >= cp_pct:
        mark = "CHECKPOINT"
    else:
        mark = "OK"

    cid = conversation_id or (env or os.environ).get("ANTIGRAVITY_CONVERSATION_ID") or "local"
    sess_dir = os.path.join(state_dir(env), "sessions", cid)
    meter_path = os.path.join(sess_dir, "meter.json")
    prev = {}
    if os.path.isfile(meter_path):
        try:
            with open(meter_path, encoding="utf-8") as fh:
                prev = json.load(fh)
        except (OSError, ValueError):
            prev = {}

    doc = {
        "conversation_id": cid,
        "workspace": workspace or prev.get("workspace") or os.getcwd(),
        "model": model_name or prev.get("model") or "auto",
        "estimated_tokens": tokens,
        "ceiling_tokens": ceiling,
        "ratio": ratio,
        "mark": mark,
        "last_notified_mark": prev.get("last_notified_mark", "OK"),
        "last_notified_band": prev.get("last_notified_band", "steady"),
        "band": band_name or prev.get("band", "steady"),
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    try:
        os.makedirs(sess_dir, exist_ok=True)
        tmp = meter_path + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
        os.replace(tmp, meter_path)
    except OSError:
        pass
    return doc, meter_path


def read_meter(conversation_id=None, env=None):
    env = os.environ if env is None else env
    cid = conversation_id or env.get("ANTIGRAVITY_CONVERSATION_ID")
    if not cid:
        return None
    meter_path = os.path.join(state_dir(env), "sessions", cid, "meter.json")
    if not os.path.isfile(meter_path):
        return None
    try:
        with open(meter_path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _count_open_questions(cwd):
    top = find_git_top(cwd) or cwd
    qpath = os.path.join(top, "OPEN-QUESTIONS.md")
    if not os.path.isfile(qpath):
        return 0
    count = 0
    try:
        with open(qpath, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("## ") and line[3:4].isdigit():
                    count += 1
                elif line.startswith("## Decided") or line.startswith("## Answered"):
                    break
    except OSError:
        return 0
    return count


def _count_open_gates(env=None):
    env = os.environ if env is None else env
    home = env.get("HOME") or os.path.expanduser("~")
    xdg = env.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state")
    for folder in ("agentik-session", "claude-code-session"):
        gdir = os.path.join(xdg, folder, "gate")
        if not os.path.isdir(gdir):
            continue
        open_count = 0
        try:
            for entry in os.listdir(gdir):
                jdir = os.path.join(gdir, entry)
                if not os.path.isdir(jdir):
                    continue
                if os.path.isfile(os.path.join(jdir, "job.json")) and not os.path.isfile(
                    os.path.join(jdir, "result.json")
                ):
                    open_count += 1
        except OSError:
            pass
        return open_count
    return 0


def collect_band_snapshot(cwd=None, refresh=False, conversation_id=None, transcript_path=None,
                          env=None):
    cwd = os.getcwd() if cwd is None else os.path.abspath(cwd)
    env = os.environ if env is None else env
    prefs, _layers = load_merged_preferences(cwd=cwd, env=env)
    ttl = int((prefs.get("pacing") or {}).get("cache_ttl_seconds", 180))
    raw_usage, source = read_agy_usage(refresh=refresh, ttl_seconds=ttl, env=env)
    band_info = classify_band(raw_usage, prefs=prefs)
    meter = read_meter(conversation_id=conversation_id, env=env)
    if transcript_path or (conversation_id and meter is None):
        meter, _ = update_meter(
            conversation_id=conversation_id,
            transcript_path=transcript_path,
            workspace=cwd,
            prefs=prefs,
            env=env,
            band_name=band_info["band"],
        )
    if meter is None:
        ceiling = int((prefs.get("context") or {}).get("ceiling_tokens", 350000))
        meter = {
            "estimated_tokens": 0,
            "ceiling_tokens": ceiling,
            "ratio": 0.0,
            "mark": "OK",
        }
    return {
        "schema": "agentik.harness.band/1",
        "ok": True,
        "usage_source": source,
        "band": band_info,
        "context": meter,
        "open_gates": _count_open_gates(env=env),
        "open_questions": _count_open_questions(cwd),
    }


def format_band_markdown(snap):
    b = snap["band"]
    c = snap["context"]
    if b.get("source_available") and b.get("used_5h") is not None:
        quota_part = "5h %d%% · wk %d%%, reset %s" % (
            int(round(b["used_5h"] * 100)),
            int(round((b["used_7d"] or 0.0) * 100)),
            b.get("reset_5h_in") or "n/a",
        )
    else:
        quota_part = "usage unprobed"
    ctx_k = int(round(c.get("estimated_tokens", 0) / 1000.0))
    ceil_k = int(round(c.get("ceiling_tokens", 350000) / 1000.0))
    pct = int(round(c.get("ratio", 0.0) * 100))
    mark = c.get("mark", "OK")
    mark_str = "" if mark == "OK" else " [%s]" % mark
    return (
        "**Agentik** · band `%s` (%s) · ctx `%dk/%dk` (%d%%%s) · gate `%d open` · decisions `%d open`"
        % (
            b["band"],
            quota_part,
            ctx_k,
            ceil_k,
            pct,
            mark_str,
            snap.get("open_gates", 0),
            snap.get("open_questions", 0),
        )
    )


def cmd_band(args, out, err):
    _ = err
    snap = collect_band_snapshot(cwd=args.repo, refresh=args.refresh)
    if args.json:
        out.write(json.dumps(snap, indent=2) + "\n")
    else:
        out.write(format_band_markdown(snap) + "\n")
        if snap["band"]["action"] != "continue":
            out.write("pacing: %s\n" % snap["band"]["action"])
    return 0
