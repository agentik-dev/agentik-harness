"""Antigravity `ConversationService` client, clean charter respawn, and unified status."""

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request

from .band import state_dir

__all__ = [
    "call_conversation_service",
    "cmd_respawn",
    "cmd_status",
    "create_respawn_conversation",
    "list_conversations",
]


def call_conversation_service(method, payload, env=None, timeout=10):
    """POST `payload` to `http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/<method>`."""
    env = os.environ if env is None else env
    addr = env.get("ANTIGRAVITY_LS_ADDRESS")
    csrf = env.get("ANTIGRAVITY_CSRF_TOKEN")
    if not addr or not csrf:
        return None, "ANTIGRAVITY_LS_ADDRESS or ANTIGRAVITY_CSRF_TOKEN is unset"
    url = "http://%s/product.v1.ConversationService/%s" % (addr, method)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return (json.loads(raw) if raw.strip() else {}), None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        return None, "HTTP %d: %s" % (exc.code, body)
    except (OSError, ValueError) as exc:
        return None, str(exc)


def list_conversations(page_size=20, env=None):
    return call_conversation_service(
        "ListConversations",
        {"pageSize": int(page_size), "includeArchived": False},
        env=env,
    )


def build_respawn_prompt(charter_path, state_path=None):
    cpath = os.path.abspath(charter_path)
    parts = [
        "Resume the unattended Agentik sitting from its charter without compacting prior context.",
        "1. Read the sitting charter at `%s` (`Done-ness`, `Handover`, `Waits on the owner`, `Next act`)." % cpath,
    ]
    if state_path:
        parts.append("2. Read the structured handover state at `%s`." % os.path.abspath(state_path))
    parts.append(
        "3. Check `agentik harness band` and `DECISIONS.md` / `AGENTS.md`, then execute `Next act`."
    )
    return "\n".join(parts)


def create_respawn_conversation(charter_path, state_path=None, title=None, model="pro",
                                project_id=None, dry_run=False, env=None):
    env = os.environ if env is None else env
    prompt_text = build_respawn_prompt(charter_path, state_path=state_path)
    body = {
        "title": title or ("Sitting respawn: %s" % os.path.basename(charter_path)),
        "model": model or "pro",
        "tags": ["agentik", "respawn"],
        "prompt": [{"text": prompt_text}],
    }
    pid = project_id or env.get("ANTIGRAVITY_PROJECT_ID")
    if pid:
        body["projectId"] = pid
    if dry_run:
        return {"dry_run": True, "request": body}, None
    return call_conversation_service("CreateConversation", body, env=env)


def _local_agy_sessions(env=None):
    sdir = os.path.join(state_dir(env), "sessions")
    if not os.path.isdir(sdir):
        return []
    rows = []
    try:
        for cid in sorted(os.listdir(sdir)):
            mpath = os.path.join(sdir, cid, "meter.json")
            if not os.path.isfile(mpath):
                continue
            try:
                with open(mpath, encoding="utf-8") as fh:
                    rows.append(json.load(fh))
            except (OSError, ValueError):
                continue
    except OSError:
        return []
    return rows


def _claude_observer_status(env=None):
    env = os.environ if env is None else env
    obs_bin = shutil.which("agentik-observer", path=env.get("PATH"))
    if not obs_bin:
        return None
    try:
        proc = subprocess.run(
            [obs_bin, "status", "--json"],
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=6,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return None


def cmd_respawn(args, out, err):
    if not os.path.isfile(args.charter):
        err.write("respawn: charter %s does not exist\n" % args.charter)
        return 2
    res, failure = create_respawn_conversation(
        args.charter,
        state_path=args.state,
        title=args.title,
        model=args.model,
        dry_run=args.dry_run,
    )
    if failure:
        err.write("respawn: %s\n" % failure)
        return 2
    if args.json or args.dry_run:
        out.write(json.dumps(res, indent=2) + "\n")
    else:
        conv = (res or {}).get("conversation") or {}
        out.write("respawn: started conversation %s (%s)\n" % (
            conv.get("id", "unknown"), conv.get("annotations", {}).get("title", "")
        ))
    return 0


def cmd_status(args, out, err):
    _ = err
    agy_meters = _local_agy_sessions()
    live_convs, conv_err = list_conversations(page_size=20)
    observer = _claude_observer_status()
    doc = {
        "schema": "agentik.harness.status/1",
        "ok": True,
        "antigravity": {
            "metered_sessions": agy_meters,
            "live_conversations": (live_convs or {}).get("conversations", []) if live_convs else [],
            "live_note": conv_err,
        },
        "claude_observer": observer,
    }
    if args.json:
        out.write(json.dumps(doc, indent=2) + "\n")
        return 0
    out.write("antigravity metered sessions: %d\n" % len(agy_meters))
    for m in agy_meters[:10]:
        out.write(
            "  %s  band=%s  ctx=%dk/%dk [%s]  %s\n"
            % (
                str(m.get("conversation_id", ""))[:12],
                m.get("band", "steady"),
                int(round((m.get("estimated_tokens", 0)) / 1000.0)),
                int(round((m.get("ceiling_tokens", 350000)) / 1000.0)),
                m.get("mark", "OK"),
                m.get("workspace", ""),
            )
        )
    if live_convs and live_convs.get("conversations"):
        out.write("antigravity live conversations: %d\n" % len(live_convs["conversations"]))
    if observer and isinstance(observer.get("sessions"), list):
        out.write("claude observer sessions: %d\n" % len(observer["sessions"]))
    return 0
