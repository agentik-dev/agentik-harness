"""Antigravity `ConversationService` client, session spawn, charter respawn, and unified status."""

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

from .band import state_dir

__all__ = [
    "call_conversation_service",
    "cmd_respawn",
    "cmd_spawn",
    "cmd_status",
    "collect_agy_status",
    "create_respawn_conversation",
    "create_spawned_conversation",
    "infer_project_and_env",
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


def list_conversations(page_size=20, env=None, timeout=10):
    return call_conversation_service(
        "ListConversations",
        {"pageSize": int(page_size), "includeArchived": False},
        env=env,
        timeout=timeout,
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


def infer_project_and_env(env=None, project_id=None, environment_id=None, dry_run=False):
    """Resolve `(projectId, environmentId)` from args, env vars, or `GetConversation`."""
    env = os.environ if env is None else env
    pid = project_id or env.get("ANTIGRAVITY_PROJECT_ID") or None
    eid = environment_id or env.get("ANTIGRAVITY_ENVIRONMENT_ID") or None
    if not pid and not dry_run:
        cid = env.get("ANTIGRAVITY_CONVERSATION_ID")
        if cid:
            cur, err = call_conversation_service(
                "GetConversation", {"conversationId": cid}, env=env
            )
            if not err and isinstance(cur, dict):
                meta = cur.get("metadata") or {}
                pid = meta.get("projectId") or None
                if not eid:
                    eid = meta.get("environmentId") or None
    return pid, eid


def create_spawned_conversation(prompt_text=None, title=None, model="pro",
                                project_id=None, environment_id=None, tags=None,
                                dry_run=False, env=None):
    env = os.environ if env is None else env
    body = {
        "model": model or "pro",
        "tags": list(tags) if tags else ["agentik"],
    }
    if title:
        body["title"] = title
    if prompt_text:
        body["prompt"] = [{"text": prompt_text}]
    pid, eid = infer_project_and_env(
        env=env, project_id=project_id, environment_id=environment_id, dry_run=dry_run
    )
    if pid:
        body["projectId"] = pid
        if eid:
            body["environmentId"] = eid
    if dry_run:
        return {"dry_run": True, "request": body}, None
    return call_conversation_service("CreateConversation", body, env=env)


def create_respawn_conversation(charter_path, state_path=None, title=None, model="pro",
                                project_id=None, environment_id=None, dry_run=False, env=None):
    env = os.environ if env is None else env
    prompt_text = build_respawn_prompt(charter_path, state_path=state_path)
    return create_spawned_conversation(
        prompt_text=prompt_text,
        title=title or ("Sitting respawn: %s" % os.path.basename(charter_path)),
        model=model or "pro",
        project_id=project_id,
        environment_id=environment_id,
        tags=["agentik", "respawn"],
        dry_run=dry_run,
        env=env,
    )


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


def collect_agy_status(env=None, procs=None, uid=None):
    """Return Antigravity metered sessions, live agy process PIDs, and ConversationService list."""
    env = os.environ if env is None else env
    agy_meters = _local_agy_sessions(env)
    live_convs, conv_err = list_conversations(page_size=20, env=env, timeout=0.5)
    live_pids = []
    if procs is not None:
        uid = os.getuid() if uid is None else uid
        for pid, p_uid, words in procs:
            if p_uid != uid or not words:
                continue
            for w in words[:4]:
                base = os.path.basename(w)
                if base == "agy":
                    live_pids.append(pid)
                    break
    return {
        "metered_sessions": agy_meters,
        "live_pids": live_pids,
        "live_conversations": (live_convs or {}).get("conversations", []) if live_convs else [],
        "live_note": conv_err,
    }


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


def cmd_spawn(args, out, err):
    sources = [
        bool(args.prompt is not None),
        bool(args.prompt_file is not None),
        bool(args.prompt_words),
    ]
    if sum(sources) > 1:
        err.write("spawn: pass at most one of PROMPT, --prompt, or --prompt-file\n")
        return 2
    prompt_text = None
    if args.prompt is not None:
        prompt_text = args.prompt
    elif args.prompt_file is not None:
        if args.prompt_file == "-":
            prompt_text = sys.stdin.read()
        else:
            if not os.path.isfile(args.prompt_file):
                err.write("spawn: prompt file %s does not exist\n" % args.prompt_file)
                return 2
            with open(args.prompt_file, encoding="utf-8") as fh:
                prompt_text = fh.read()
    elif args.prompt_words:
        prompt_text = " ".join(args.prompt_words)

    res, failure = create_spawned_conversation(
        prompt_text=prompt_text,
        title=args.title,
        model=args.model,
        project_id=args.project_id,
        environment_id=args.environment_id,
        tags=args.tags,
        dry_run=args.dry_run,
    )
    if failure:
        err.write("spawn: %s\n" % failure)
        return 2
    if args.json or args.dry_run:
        out.write(json.dumps(res, indent=2) + "\n")
    else:
        conv = (res or {}).get("conversation") or {}
        cid = conv.get("id", "unknown")
        ctitle = (conv.get("annotations") or {}).get("title") or args.title or ""
        out.write("spawn: started conversation %s (%s)\n" % (cid, ctitle))
        out.write("attach: agy -r %s\n" % cid)
        out.write("link: conversation://%s\n" % cid)
    return 0


def cmd_respawn(args, out, err):
    if not os.path.isfile(args.charter):
        err.write("respawn: charter %s does not exist\n" % args.charter)
        return 2
    res, failure = create_respawn_conversation(
        args.charter,
        state_path=args.state,
        title=args.title,
        model=args.model,
        project_id=getattr(args, "project_id", None),
        environment_id=getattr(args, "environment_id", None),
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
