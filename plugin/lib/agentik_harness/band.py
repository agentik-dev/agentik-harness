"""Usage-window pacing (`steady`, `paced`, `conserve`, `reserve`) and context metering."""

import contextlib
import datetime
import json
import os
import re
import shutil
import subprocess
import threading
import time

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX hosts run without the meter lock
    fcntl = None

from .yaml_lite import find_git_top, is_ignored_workspace_path, load_merged_preferences

__all__ = [
    "COMPACTION_DROP_CEILING",
    "COMPACTION_PREV_FLOOR",
    "bucket_for_model",
    "classify_band",
    "cmd_band",
    "collect_band_snapshot",
    "extract_agy_pid",
    "extract_launch_id",
    "extract_parent_cid",
    "format_band_markdown",
    "is_interactive_wrapper",
    "modify_meter",
    "parse_iso_epoch",
    "patch_meter",
    "read_agy_usage",
    "read_meter",
    "session_dir",
    "state_dir",
    "transcript_parent_cid",
    "update_meter",
    "valid_conversation_id",
]

SEVEN_DAYS_SECONDS = 7 * 86400
COMPACTION_PREV_FLOOR = 350000
COMPACTION_DROP_CEILING = 60000
_O_SERIES_RE = re.compile(r"\bo[134](?:-|\b)", re.I)
_LAUNCH_ID_RE = re.compile(r"\A[A-Za-z0-9-]{8,64}\Z")
_CHILD_SENDER_RE = re.compile(
    r"sender=([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})"
)


def extract_launch_id(env=None):
    env = os.environ if env is None else env
    raw = str(env.get("AGENTIK_LAUNCH_ID") or "").strip()
    return raw if raw and _LAUNCH_ID_RE.match(raw) else None


def extract_parent_cid(payload):
    if not isinstance(payload, dict):
        return None
    for key in ("parentConversationId", "parent_conversation_id", "parentCid", "parent_cid"):
        val = payload.get(key)
        if val and valid_conversation_id(val):
            return str(val)
    return None


def transcript_parent_cid(conversation_id=None, transcript_path=None, env=None):
    """Return parent UUID from line 1 of a child subagent `transcript.jsonl`, or `None`."""
    candidates = []
    if transcript_path:
        candidates.append(str(transcript_path))
    if conversation_id and valid_conversation_id(conversation_id) and str(conversation_id) != "local":
        env_map = os.environ if env is None else env
        home = env_map.get("HOME") or os.path.expanduser("~")
        candidates.append(
            os.path.join(
                os.path.abspath(home),
                ".gemini",
                "antigravity-cli",
                "brain",
                str(conversation_id),
                ".system_generated",
                "logs",
                "transcript.jsonl",
            )
        )
    path = next((p for p in candidates if p and os.path.isfile(p)), None)
    if not path:
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            raw = fh.readline(32768)
    except OSError:
        return None
    s = raw.strip()
    if not s.startswith("{"):
        return None
    try:
        rec = json.loads(s)
    except ValueError:
        return None
    if not isinstance(rec, dict):
        return None
    step_index = rec.get("step_index")
    if step_index != 0 or isinstance(step_index, bool):
        return None
    if rec.get("source") != "SYSTEM" or rec.get("type") != "SYSTEM_MESSAGE":
        return None
    match = _CHILD_SENDER_RE.search(str(rec.get("content") or ""))
    if not match:
        return None
    pcid = match.group(1)
    if pcid and valid_conversation_id(pcid) and pcid != str(conversation_id or ""):
        return pcid
    return None


def extract_agy_pid(payload=None):
    if isinstance(payload, dict):
        for key in ("agyPid", "agy_pid", "clientPid", "client_pid"):
            val = payload.get(key)
            if val is not None:
                try:
                    pid = int(val)
                    if pid > 0:
                        return pid
                except (TypeError, ValueError):
                    pass
    ppid = os.getppid()
    return ppid if ppid and ppid > 1 else None


def is_interactive_wrapper(env=None):
    env = os.environ if env is None else env
    return bool(
        str(env.get("AGENTIK_INTERACTIVE_WRAPPER") or "") == "1"
        or extract_launch_id(env)
        or env.get("AGENTIK_SUPERVISOR_PID")
    )


def bucket_for_model(model):
    """Map an Antigravity model id or display name to `'claude'` (`3p-*`) or `'gemini'`."""
    if isinstance(model, dict):
        raw = "%s %s" % (model.get("id") or "", model.get("display_name") or "")
    else:
        raw = str(model or "")
    low = raw.strip().lower()
    if not low:
        return "gemini"
    for token in ("claude", "opus", "sonnet", "haiku", "gpt", "3p"):
        if token in low:
            return "claude"
    if _O_SERIES_RE.search(low):
        return "claude"
    return "gemini"


def state_dir(env=None):
    env = os.environ if env is None else env
    xdg = env.get("XDG_STATE_HOME")
    if xdg:
        base = os.path.abspath(os.path.expanduser(xdg))
    else:
        home = env.get("HOME") or os.path.expanduser("~")
        base = os.path.join(os.path.abspath(home), ".local", "state")
    return os.path.join(base, "agentik-harness")


_SAFE_CID_RE = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z")


def valid_conversation_id(conversation_id):
    """True for ids safe as one path segment: `[A-Za-z0-9_.-]`, no leading dot, no `..`."""
    cid = str(conversation_id or "")
    return bool(_SAFE_CID_RE.match(cid)) and ".." not in cid


def session_dir(conversation_id, env=None):
    """Return `$XDG_STATE_HOME/agentik-harness/sessions/<cid>` (never created here).

    Raises `ValueError` for an id that could leave the sessions folder.
    """
    if not valid_conversation_id(conversation_id):
        raise ValueError("unsafe conversation id %r" % (conversation_id,))
    return os.path.join(state_dir(env), "sessions", str(conversation_id))


@contextlib.contextmanager
def _locked(sdir):
    """Hold an exclusive `flock` on `<sdir>/meter.json.lock` (creating `sdir` 0700)."""
    fd = None
    try:
        os.makedirs(sdir, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(sdir, "meter.json.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
    except OSError:
        if fd is not None:
            os.close(fd)
        fd = None
    try:
        yield
    finally:
        if fd is not None:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)


def modify_meter(conversation_id, fn, env=None, create=True):
    """Read, transform with `fn(prev_doc) -> new_doc`, and replace `meter.json` under one lock.

    Every meter writer (statusline, hooks, respawn) goes through here so a refresh
    can never write back a doc that predates another writer's fields. Returns the new
    doc, or `None` for an unsafe id, a missing meter with `create` false, or a failed write.
    """
    if not valid_conversation_id(conversation_id):
        return None
    sdir = session_dir(conversation_id, env)
    mpath = os.path.join(sdir, "meter.json")
    if not create and not os.path.isfile(mpath):
        return None
    with _locked(sdir):
        prev = {}
        if os.path.isfile(mpath):
            try:
                with open(mpath, encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    prev = loaded
            except (OSError, ValueError):
                prev = {}
        elif not create:
            return None
        doc = fn(dict(prev))
        if not isinstance(doc, dict):
            return None
        try:
            os.makedirs(sdir, mode=0o700, exist_ok=True)
            tmp = mpath + ".tmp.%d.%d" % (os.getpid(), threading.get_ident())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=2)
            os.replace(tmp, mpath)
        except OSError:
            return None
    return doc


def patch_meter(conversation_id, updates, env=None, create=True):
    """Merge `updates` into `sessions/<cid>/meter.json` atomically and return the new doc.

    Keys mapped to `None` are removed. Returns `None` for an unsafe id, when the
    meter is absent and `create` is false, or when the write fails.
    """
    if not conversation_id:
        return None

    def apply(doc):
        doc.setdefault("conversation_id", str(conversation_id))
        for key, val in (updates or {}).items():
            if val is None:
                doc.pop(key, None)
            else:
                doc[key] = val
        return doc

    return modify_meter(conversation_id, apply, env=env, create=create)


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


def _eval_quota_pair(b5, bw, pacing, models, alignment, now):
    rem_5h = float(b5.get("remaining_fraction", 1.0)) if b5 else 1.0
    rem_7d = float(bw.get("remaining_fraction", 1.0)) if bw else 1.0
    rem_5h = round(max(0.0, min(1.0, rem_5h)), 4)
    rem_7d = round(max(0.0, min(1.0, rem_7d)), 4)
    used_5h = round(max(0.0, min(1.0, 1.0 - rem_5h)), 4)
    used_7d = round(max(0.0, min(1.0, 1.0 - rem_7d)), 4)

    reset_5h = b5.get("reset_time") if b5 else None
    reset_7d = bw.get("reset_time") if bw else None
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
    _ = con_5h

    base = {
        "used_5h": used_5h,
        "used_7d": used_7d,
        "remaining_5h": rem_5h,
        "remaining_7d": rem_7d,
        "pace_delta_7d": pace_delta,
        "reset_5h": reset_5h,
        "reset_7d": reset_7d,
        "reset_5h_in": _fmt_duration((ep_5h - now) if ep_5h else None),
    }

    if used_5h >= res_5h or used_7d >= res_7d:
        target_ep = ep_5h if (used_5h >= res_5h and ep_5h) else (ep_7d or ep_5h)
        sleep_s = max(buf, int((target_ep - now) + buf)) if target_ep else 900
        base.update({
            "band": "reserve",
            "sleep_seconds": sleep_s,
            "max_workers": 0,
            "cooldown_seconds": sleep_s,
            "design_model": models.get("workhorse_fast", "flash_lite"),
            "build_model": models.get("workhorse_fast", "flash_lite"),
            "routine_only": True,
            "action": "finish atomic commit, update sitting charter, and schedule wakeup in %ds" % sleep_s,
        })
        return base

    if used_5h >= pac_5h or used_7d >= con_7d or pace_delta >= float(pacing.get("paced_max_pace_delta", 0.15)):
        base.update({
            "band": "conserve",
            "sleep_seconds": 0,
            "max_workers": 1,
            "cooldown_seconds": int(pacing.get("paced_cooldown_seconds", 90)) * 2,
            "design_model": models.get("workhorse", "flash"),
            "build_model": models.get("workhorse_fast", "flash_lite"),
            "routine_only": bool(pacing.get("routine_pivot_in_conserve", True)),
            "action": "step down model tier and pivot to well-scoped implementation and NICE_TO_HAVE.md items",
        })
        return base

    if used_5h >= steady_5h or pace_delta >= steady_delta:
        cd = int(pacing.get("paced_cooldown_seconds", 90))
        base.update({
            "band": "paced",
            "sleep_seconds": 0,
            "max_workers": 1,
            "cooldown_seconds": cd,
            "design_model": models.get("frontier", "pro"),
            "build_model": models.get("workhorse_fast", "flash_lite"),
            "routine_only": False,
            "action": "1 serial worker, fast workhorse builds, %ds cooldown between packets" % cd,
        })
        return base

    base.update({
        "band": "steady",
        "sleep_seconds": 0,
        "max_workers": int(alignment.get("max_parallel_workers", 1)),
        "cooldown_seconds": 0,
        "design_model": models.get("frontier", "pro"),
        "build_model": models.get("workhorse", "flash"),
        "routine_only": False,
        "action": "continue",
    })
    return base


def classify_band(raw_usage, prefs=None, now=None, model=None):
    """Compute band (`steady`, `paced`, `conserve`, `reserve`), model routing, and sleep timer."""
    now = time.time() if now is None else float(now)
    prefs = prefs or {}
    pacing = prefs.get("pacing") or {}
    models = (prefs.get("models") or {}).get("agy") or {}
    alignment = prefs.get("alignment") or {}
    wanted = bucket_for_model(model)

    groups = _extract_groups(raw_usage)
    buckets = {}
    if groups.get("gemini-5h") or groups.get("gemini-weekly"):
        buckets["gemini"] = _eval_quota_pair(
            groups.get("gemini-5h"), groups.get("gemini-weekly"), pacing, models, alignment, now
        )
    if groups.get("3p-5h") or groups.get("3p-weekly"):
        buckets["claude"] = _eval_quota_pair(
            groups.get("3p-5h"), groups.get("3p-weekly"), pacing, models, alignment, now
        )

    if not buckets:
        return {
            "band": "steady",
            "bucket": wanted,
            "buckets": {},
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

    active_key = wanted if wanted in buckets else ("gemini" if "gemini" in buckets else "claude")
    chosen = buckets[active_key]
    summary_buckets = {
        k: {
            "band": v["band"],
            "used_5h": v["used_5h"],
            "used_7d": v["used_7d"],
            "remaining_5h": v["remaining_5h"],
            "remaining_7d": v["remaining_7d"],
            "pace_delta_7d": v["pace_delta_7d"],
            "reset_5h": v["reset_5h"],
            "reset_7d": v["reset_7d"],
            "reset_5h_in": v["reset_5h_in"],
        }
        for k, v in buckets.items()
    }
    return {
        "band": chosen["band"],
        "bucket": active_key,
        "buckets": summary_buckets,
        "source_available": True,
        "used_5h": chosen["used_5h"],
        "used_7d": chosen["used_7d"],
        "pace_delta_7d": chosen["pace_delta_7d"],
        "reset_5h": chosen["reset_5h"],
        "reset_7d": chosen["reset_7d"],
        "reset_5h_in": chosen["reset_5h_in"],
        "sleep_seconds": chosen["sleep_seconds"],
        "max_workers": chosen["max_workers"],
        "cooldown_seconds": chosen["cooldown_seconds"],
        "design_model": chosen["design_model"],
        "build_model": chosen["build_model"],
        "routine_only": chosen["routine_only"],
        "action": chosen["action"],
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
                 prefs=None, env=None, band_name=None, band_info=None,
                 agy_pid=None, launch_id=None, parent_cid=None):
    prefs = prefs or {}
    ctx_cfg = prefs.get("context") or {}
    ceiling = int(ctx_cfg.get("ceiling_tokens", 350000))
    cp_pct = float(ctx_cfg.get("checkpoint_pct", 0.80))
    rs_pct = float(ctx_cfg.get("respawn_pct", 0.90))

    has_transcript = bool(
        transcript_path and os.path.isfile(transcript_path) and os.path.getsize(transcript_path) > 0
    )
    tokens = _estimate_transcript_tokens(transcript_path)
    ratio = round(tokens / float(ceiling), 4) if ceiling > 0 else 0.0
    if ratio >= rs_pct:
        mark = "RESPAWN"
    elif ratio >= cp_pct:
        mark = "CHECKPOINT"
    else:
        mark = "OK"

    cid = conversation_id or (env or os.environ).get("ANTIGRAVITY_CONVERSATION_ID") or "local"
    now_ep = round(time.time(), 3)
    fields = {
        "conversation_id": cid,
        "model": model_name,
        "estimated_tokens": tokens,
        "ceiling_tokens": ceiling,
        "ratio": ratio,
        "mark": mark,
        "band": band_name or (band_info or {}).get("band"),
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "updated_at_epoch": now_ep,
    }

    def merge(prev):
        doc = dict(prev)
        prev_tokens = int(prev.get("estimated_tokens") or 0)
        compacted = int(prev.get("compacted_count") or 0)
        doc.update(fields)
        if not has_transcript and prev_tokens > 0 and tokens == 0:
            doc["estimated_tokens"] = prev_tokens
            doc["ratio"] = round(prev_tokens / float(ceiling), 4) if ceiling > 0 else 0.0
        if (
            has_transcript
            and prev_tokens >= COMPACTION_PREV_FLOOR
            and 0 < tokens < COMPACTION_DROP_CEILING
            and not prev.get("successor_cid")
        ):
            compacted += 1
            doc["compacted_count"] = compacted
            doc["pre_compaction_tokens"] = prev_tokens
            doc["last_compacted_at_epoch"] = now_ep
        elif compacted > 0:
            doc["compacted_count"] = compacted
        if compacted > 0:
            doc["mark"] = "RESPAWN"

        prev_ws = prev.get("workspace") or ""
        if prev_ws and is_ignored_workspace_path(prev_ws, env):
            prev_ws = ""
        cand_ws = workspace if (workspace and not is_ignored_workspace_path(workspace, env)) else ""
        try:
            cwd_now = os.getcwd()
        except OSError:
            cwd_now = ""
        fallback_ws = "" if (not cwd_now or is_ignored_workspace_path(cwd_now, env)) else cwd_now
        doc["workspace"] = cand_ws or prev_ws or fallback_ws
        doc["model"] = model_name or prev.get("model") or "auto"
        doc["last_notified_mark"] = prev.get("last_notified_mark", "OK")
        doc["last_notified_band"] = prev.get("last_notified_band", "steady")
        doc["band"] = fields["band"] or prev.get("band", "steady")
        doc.setdefault("started_at_epoch", now_ep)
        if agy_pid is not None:
            doc["agy_pid"] = int(agy_pid)
        if launch_id:
            doc["launch_id"] = str(launch_id)
        if parent_cid and valid_conversation_id(parent_cid):
            doc["parent_cid"] = str(parent_cid)
        if band_info:
            doc["quota_bucket"] = band_info.get("bucket") or prev.get("quota_bucket", "gemini")
            if band_info.get("source_available"):
                doc["used_5h"] = band_info.get("used_5h")
                doc["used_7d"] = band_info.get("used_7d")
                doc["reset_5h"] = band_info.get("reset_5h")
        return doc

    if valid_conversation_id(cid):
        meter_path = os.path.join(session_dir(cid, env), "meter.json")
        doc = modify_meter(cid, merge, env=env)
        if doc is None:
            doc = merge({})
    else:
        meter_path = None
        doc = merge({})
    return doc, meter_path


def read_meter(conversation_id=None, env=None):
    env = os.environ if env is None else env
    cid = conversation_id or env.get("ANTIGRAVITY_CONVERSATION_ID")
    if not cid or not valid_conversation_id(cid):
        return None
    meter_path = os.path.join(session_dir(cid, env), "meter.json")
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
                          env=None, model=None, agy_pid=None, launch_id=None, parent_cid=None):
    env = os.environ if env is None else env
    try:
        raw_cwd = os.getcwd()
    except OSError:
        raw_cwd = "."
    pref_cwd = os.path.abspath(cwd) if cwd else raw_cwd
    raw_ws = cwd if cwd is not None else raw_cwd
    clean_ws = "" if (not raw_ws or is_ignored_workspace_path(raw_ws, env)) else os.path.abspath(raw_ws)
    prefs, _layers = load_merged_preferences(cwd=pref_cwd, env=env)
    ttl = int((prefs.get("pacing") or {}).get("cache_ttl_seconds", 180))
    raw_usage, source = read_agy_usage(refresh=refresh, ttl_seconds=ttl, env=env)
    meter = read_meter(conversation_id=conversation_id, env=env)
    eff_parent = (
        parent_cid
        or (meter or {}).get("parent_cid")
        or transcript_parent_cid(conversation_id, transcript_path, env=env)
    )
    active_model = model or (meter or {}).get("model") or env.get("ANTIGRAVITY_MODEL")
    band_info = classify_band(raw_usage, prefs=prefs, model=active_model)
    if transcript_path or (conversation_id and meter is None):
        meter, _ = update_meter(
            conversation_id=conversation_id,
            transcript_path=transcript_path,
            workspace=clean_ws,
            model_name=model,
            prefs=prefs,
            env=env,
            band_name=band_info["band"],
            band_info=band_info,
            agy_pid=agy_pid,
            launch_id=launch_id,
            parent_cid=eff_parent,
        )
    elif conversation_id and valid_conversation_id(conversation_id) and conversation_id != "local" and meter is not None:
        live_patch = {}
        if agy_pid is not None and meter.get("agy_pid") != int(agy_pid):
            live_patch["agy_pid"] = int(agy_pid)
        if launch_id and meter.get("launch_id") != str(launch_id):
            live_patch["launch_id"] = str(launch_id)
        if eff_parent and valid_conversation_id(eff_parent) and meter.get("parent_cid") != str(eff_parent):
            live_patch["parent_cid"] = str(eff_parent)
        prev_ws = meter.get("workspace") or ""
        if prev_ws and is_ignored_workspace_path(prev_ws, env):
            live_patch["workspace"] = clean_ws
        elif not prev_ws and clean_ws:
            live_patch["workspace"] = clean_ws
        if live_patch:
            meter = patch_meter(conversation_id, live_patch, env=env, create=False) or meter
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
        "open_questions": _count_open_questions(clean_ws) if clean_ws else 0,
    }


def format_band_markdown(snap):
    b = snap["band"]
    c = snap["context"]
    buckets = b.get("buckets") or {}
    if b.get("source_available") and b.get("used_5h") is not None:
        if "gemini" in buckets and "claude" in buckets:
            act = b.get("bucket") if b.get("bucket") in ("claude", "gemini") else "gemini"
            other = "gemini" if act == "claude" else "claude"
            ba, bo = buckets[act], buckets[other]
            quota_part = "%s 5h %d%% wk %d%% · %s 5h %d%% wk %d%%, reset %s" % (
                act,
                int(round((ba.get("used_5h") or 0.0) * 100)),
                int(round((ba.get("used_7d") or 0.0) * 100)),
                other,
                int(round((bo.get("used_5h") or 0.0) * 100)),
                int(round((bo.get("used_7d") or 0.0) * 100)),
                b.get("reset_5h_in") or "n/a",
            )
        else:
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
    snap = collect_band_snapshot(
        cwd=args.repo, refresh=args.refresh, model=getattr(args, "model", None)
    )
    if args.json:
        out.write(json.dumps(snap, indent=2) + "\n")
    else:
        out.write(format_band_markdown(snap) + "\n")
        if snap["band"]["action"] != "continue":
            out.write("pacing: %s\n" % snap["band"]["action"])
    return 0
