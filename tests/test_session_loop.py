"""`cx3-session-wrapper`: same-pane supervisor with fake `agy` child scripts."""

import json
import os
import select
import signal
import sys
import termios
import threading
import time

from agentik_harness.cli import _insert_passthrough_separator
from agentik_harness.hooks import handle_hook_event
from agentik_harness.session_loop import (
    HEADLESS_HOP_PROMPT,
    SessionSupervisor,
    bind_launch,
    launch_path,
    strip_pinning_flags,
)
from agentik_harness.statusline import render_statusline
from tests.test_harness import SAMPLE_USAGE, HarnessBase

FAKE_AGY = r'''#!%(python)s
"""Fake agy: logs argv/env, binds its launch, applies the next plan step, exits."""
import json, os, sys, time
log = os.environ["FAKE_AGY_LOG"]
with open(os.environ["FAKE_AGY_PLAN"]) as fh:
    plan = json.load(fh)
n = 0
if os.path.exists(log):
    with open(log) as fh:
        n = sum(1 for _ in fh)
step = plan[min(n, len(plan) - 1)]
with open(log, "a") as fh:
    fh.write(json.dumps({"argv": sys.argv[1:], "launch": os.environ.get("AGENTIK_LAUNCH_ID"),
                         "sup": os.environ.get("AGENTIK_SUPERVISOR_PID"),
                         "mode": os.environ.get("AGENTIK_SESSION_MODE")}) + "\n")
base = os.path.join(os.environ["XDG_STATE_HOME"], "agentik-harness")
cid = step.get("cid")
if cid and step.get("bind", True):
    ldir = os.path.join(base, "launches")
    os.makedirs(ldir, exist_ok=True)
    lpath = os.path.join(ldir, os.environ["AGENTIK_LAUNCH_ID"] + ".json")
    doc = {}
    if os.path.exists(lpath):
        with open(lpath) as fh:
            doc = json.load(fh)
    doc.update({"conversation_id": cid, "agy_pid": os.getpid()})
    with open(lpath, "w") as fh:
        json.dump(doc, fh)
if cid:
    sdir = os.path.join(base, "sessions", cid)
    os.makedirs(sdir, exist_ok=True)
    meter = {"conversation_id": cid, "workspace": os.getcwd(), "agent_state": "idle"}
    if step.get("successor"):
        meter.update({"handover_state": "completed", "successor_cid": step["successor"],
                      "handover_path": "/x/handover.md"})
    meter.update(step.get("meter", {}))
    with open(os.path.join(sdir, "meter.json"), "w") as fh:
        json.dump(meter, fh)
time.sleep(float(step.get("sleep", 0)))
sys.exit(int(step.get("exit", 0)))
'''


class Collect(object):
    def __init__(self):
        self.parts = []

    def write(self, s):
        self.parts.append(s)

    def flush(self):
        pass

    def getvalue(self):
        return "".join(self.parts)


class SessionLoopTest(HarnessBase):

    def setUp(self):
        super().setUp()
        os.environ["AGENTIK_AGY_USAGE_JSON"] = json.dumps(SAMPLE_USAGE)
        self.agy = os.path.join(self.tmp, "fake-agy")
        self.write(self.agy, FAKE_AGY % {"python": sys.executable})
        os.chmod(self.agy, 0o755)
        self.log = os.path.join(self.tmp, "agy.log")
        self.plan = os.path.join(self.tmp, "plan.json")
        os.environ["FAKE_AGY_LOG"] = self.log
        os.environ["FAKE_AGY_PLAN"] = self.plan

    def set_plan(self, steps):
        self.write(self.plan, json.dumps(steps))

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            return [json.loads(line) for line in fh]

    def sup(self, args, **kw):
        self.out, self.err = Collect(), Collect()
        kw.setdefault("floor_seconds", 0)
        kw.setdefault("poll_interval", 0.05)
        kw.setdefault("kill_grace", 1.0)
        return SessionSupervisor(args, agy_bin=self.agy, out=self.out, err=self.err, **kw)

    def test_fresh_launch_binds_and_hops_with_flags_kept_and_pins_stripped(self):
        self.set_plan([
            {"cid": "conv-a", "successor": "conv-b", "exit": 0},
            {"cid": "conv-b", "exit": 0},
        ])
        s = self.sup(["--model", "pro", "--mode", "plan", "-i", "hello", "--add-dir", "/w"])
        self.assertEqual(s.run(), 0)
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["argv"], ["--model", "pro", "--mode", "plan", "-i", "hello", "--add-dir", "/w"])
        self.assertEqual(calls[1]["argv"], ["--model", "pro", "--mode", "plan", "--add-dir", "/w", "-r", "conv-b"])
        self.assertEqual(calls[0]["launch"], s.launch_id)
        self.assertEqual(calls[0]["sup"], str(os.getpid()))
        self.assertIsNone(calls[0]["mode"])
        self.assertIn("Agentik: attached to successor conv-b from /x/handover.md\n", self.out.getvalue())
        with open(launch_path(s.launch_id)) as fh:
            doc = json.load(fh)
        self.assertEqual(doc["conversation_id"], "conv-b")
        self.assertEqual(doc["predecessor_cid"], "conv-a")
        self.assertEqual(len(doc["rotations"]), 1)

    def test_clean_exit_without_successor_and_failed_exit_with_one(self):
        self.set_plan([{"cid": "conv-a", "exit": 0}])
        self.assertEqual(self.sup([]).run(), 0)
        self.assertEqual(len(self.calls()), 1)
        os.remove(self.log)
        self.set_plan([{"cid": "conv-c", "successor": "conv-d", "exit": 3}])
        self.assertEqual(self.sup([]).run(), 3)
        self.assertEqual(len(self.calls()), 1)

    def test_pinned_resume_is_used_when_no_binding_arrives(self):
        self.set_plan([{"cid": "conv-r", "successor": "conv-s", "bind": False, "exit": 0},
                       {"cid": "conv-s", "exit": 0}])
        self.assertEqual(self.sup(["-r", "conv-r"]).run(), 0)
        self.assertEqual(self.calls()[1]["argv"], ["-r", "conv-s"])

    def test_rotation_cap_refuses_and_prints_copy_safe_resume(self):
        self.set_plan([
            {"cid": "conv-a", "successor": "conv-b"},
            {"cid": "conv-b", "successor": "conv-c"},
            {"cid": "conv-c"},
        ])
        s = self.sup([], max_rotations=1)
        self.assertEqual(s.run(), 0)
        self.assertEqual(len(self.calls()), 2)
        err = self.err.getvalue()
        self.assertIn("not switching to conv-c: the launch reached 1 rotations in 24 h", err)
        self.assertIn("\n    cd %s && agy -r conv-c\n" % os.getcwd(), err)

    def test_rotations_older_than_24h_do_not_count(self):
        now = [1000000.0]
        s = self.sup([], max_rotations=1, clock=lambda: now[0])
        s.rotations = [now[0] - 90000]
        self.assertEqual(s.may_rotate(False), (True, None))
        s.rotations.append(now[0] - 10)
        self.assertFalse(s.may_rotate(False)[0])

    def test_auto_rotate_terminates_quiet_child_and_hops(self):
        self.set_plan([
            {"cid": "conv-a", "successor": "conv-b", "sleep": 30},
            {"cid": "conv-b"},
        ])
        s = self.sup(["--model", "pro"], auto_rotate=True, quiet_seconds=0.2)
        start = time.time()
        self.assertEqual(s.run(), 0)
        self.assertLess(time.time() - start, 15)
        self.assertEqual([c["argv"] for c in self.calls()], [["--model", "pro"], ["--model", "pro", "-r", "conv-b"]])

    def test_auto_rotate_waits_for_idle_and_no_pending_approval(self):
        self.set_plan([
            {"cid": "conv-a", "successor": "conv-b", "sleep": 1.0,
             "meter": {"agent_state": "working", "tool_confirmation_pending": True}},
            {"cid": "conv-b"},
        ])
        s = self.sup([], auto_rotate=True, quiet_seconds=0.1)
        start = time.time()
        self.assertEqual(s.run(), 0)
        # The busy child ran to its own exit (no SIGTERM), then hopped as a clean exit.
        self.assertGreaterEqual(time.time() - start, 0.9)
        self.assertEqual(len(self.calls()), 2)

    def test_auto_rotate_floor_parks_a_successor_until_manual_exit(self):
        self.set_plan([
            {"cid": "conv-a", "successor": "conv-b", "sleep": 30},
            {"cid": "conv-b", "successor": "conv-c", "sleep": 1.0},
            {"cid": "conv-c"},
        ])
        s = self.sup([], auto_rotate=True, quiet_seconds=0.05, floor_seconds=600)
        start = time.time()
        self.assertEqual(s.run(), 0)
        self.assertLess(time.time() - start, 15)
        # The first conversation rotates freely; its successor re-hit the handover
        # inside the floor, so it parked and only its own clean exit hopped on.
        self.assertIn("auto-rotate stopped: the successor hit its handover inside the 600 s floor",
                      self.err.getvalue())
        self.assertEqual(len(self.calls()), 3)

    def test_floor_lifts_after_three_owner_turns(self):
        self.set_plan([
            {"cid": "conv-a", "successor": "conv-b", "sleep": 30},
            {"cid": "conv-b", "successor": "conv-c", "sleep": 30, "meter": {"user_turns": 3}},
            {"cid": "conv-c"},
        ])
        s = self.sup([], auto_rotate=True, quiet_seconds=0.05, floor_seconds=600)
        start = time.time()
        self.assertEqual(s.run(), 0)
        self.assertLess(time.time() - start, 15)
        self.assertNotIn("floor", self.err.getvalue())
        self.assertEqual(len(self.calls()), 3)

    def test_headless_loop_hops_with_successor_prompt_and_unattended_env(self):
        self.set_plan([{"cid": "conv-a", "successor": "conv-b"}, {"cid": "conv-b"}])
        s = self.sup(["-p", "Run Next act", "--output-format", "json"], headless=True, floor_seconds=600)
        self.assertEqual(s.run(), 0)
        calls = self.calls()
        self.assertEqual(calls[1]["argv"], ["--output-format", "json", "-r", "conv-b", "-p", HEADLESS_HOP_PROMPT])
        self.assertEqual(calls[0]["mode"], "unattended")
        self.assertIn("start no new work", HEADLESS_HOP_PROMPT)
        os.remove(self.log)
        self.set_plan([{"cid": "conv-x", "successor": "conv-y"},
                       {"cid": "conv-y", "successor": "conv-z"}, {"cid": "conv-z"}])
        s2 = self.sup(["-p", "go"], headless=True, floor_seconds=600)
        self.assertEqual(s2.run(), 0)
        self.assertEqual(len(self.calls()), 2)
        self.assertIn("not switching to conv-z: the successor hit its handover inside the 600 s floor",
                      self.err.getvalue())

    def test_old_launch_bindings_are_pruned(self):
        ldir = os.path.join(self.state, "agentik-harness", "launches")
        old = os.path.join(ldir, "old-launch-0001.json")
        fresh = os.path.join(ldir, "new-launch-0001.json")
        self.write(old, "{}")
        self.write(fresh, "{}")
        os.utime(old, (time.time() - 8 * 86400,) * 2)
        self.set_plan([{"cid": "conv-a"}])
        self.sup([]).run()
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(fresh))

    def test_termios_restored_and_child_ended_on_sigterm(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        saved = termios.tcgetattr(slave)
        self.set_plan([{"cid": "conv-a", "sleep": 30}])
        s = self.sup([], tty_fd=slave)
        main_ident = threading.get_ident()

        def mess_then_kill():
            deadline = time.time() + 10
            while time.time() < deadline and not self.calls():
                time.sleep(0.02)
            attrs = termios.tcgetattr(slave)
            attrs[3] &= ~(termios.ECHO | termios.ICANON)
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
            # Target the main thread, as an outside SIGTERM to the single-threaded supervisor would.
            signal.pthread_kill(main_ident, signal.SIGTERM)

        t = threading.Thread(target=mess_then_kill)
        got = []
        done = threading.Event()

        def drain():
            # A terminal reads its pty; TCSADRAIN waits on that.
            while not done.is_set():
                ready, _, _ = select.select([master], [], [], 0.05)
                if ready:
                    got.append(os.read(master, 4096))

        reader = threading.Thread(target=drain)
        reader.start()
        t.start()
        with self.assertRaises(SystemExit) as ctx:
            s.run()
        t.join()
        time.sleep(0.2)
        done.set()
        reader.join()
        self.assertEqual(ctx.exception.code, 143)
        restored = termios.tcgetattr(slave)
        # The kernel may raise PENDIN when canonical mode comes back; it is not a setting.
        pendin = getattr(termios, "PENDIN", 0)
        restored[3] &= ~pendin
        saved[3] &= ~pendin
        self.assertEqual(restored, saved)
        self.assertIsNotNone(s.child.poll())
        self.assertIn(b"\033[?2004l", b"".join(got))
        self.assertIs(signal.getsignal(signal.SIGTERM), signal.SIG_DFL)

    def test_strip_pinning_flags(self):
        self.assertEqual(
            strip_pinning_flags(["-r", "x", "--resume=y", "--conversation", "z", "-c", "--continue",
                                 "-i", "hi", "--prompt-interactive", "yo", "-p", "q", "--print=w",
                                 "--model", "pro", "--mode", "plan", "--effort", "high", "--sandbox"]),
            ["--model", "pro", "--mode", "plan", "--effort", "high", "--sandbox"],
        )

    def test_cli_passthrough_separator(self):
        self.assertEqual(
            _insert_passthrough_separator(["session", "--auto-rotate", "--quiet-seconds", "5", "--model", "pro"]),
            ["session", "--auto-rotate", "--quiet-seconds", "5", "--", "--model", "pro"],
        )
        self.assertEqual(_insert_passthrough_separator(["session", "--", "-r", "x"]), ["session", "--", "-r", "x"])
        self.assertEqual(_insert_passthrough_separator(["session", "--headless"]), ["session", "--headless"])

    def test_cli_session_runs_fake_agy(self):
        self.set_plan([{"cid": "conv-a", "exit": 4}])
        rc, _, err = self.run_cli("session", "--agy", self.agy, "--model", "pro")
        self.assertEqual(rc, 4, err)
        self.assertEqual(self.calls()[0]["argv"], ["--model", "pro"])

    def test_hooks_and_statusline_bind_the_launch(self):
        os.environ["AGENTIK_LAUNCH_ID"] = "0f8e2d52-aaaa-4bbb-8ccc-123456789abc"
        os.environ["AGENTIK_SUPERVISOR_PID"] = "4242"
        handle_hook_event("PreInvocation", {"conversationId": "conv-hook", "cwd": self.repo}, host="agy")
        path = launch_path(os.environ["AGENTIK_LAUNCH_ID"])
        with open(path) as fh:
            doc = json.load(fh)
        self.assertEqual(doc["conversation_id"], "conv-hook")
        self.assertEqual(doc["supervisor_pid"], 4242)
        render_statusline({"cwd": self.repo, "conversation_id": "conv-line"}, color=False)
        with open(path) as fh:
            self.assertEqual(json.load(fh)["conversation_id"], "conv-line")
        os.environ["AGENTIK_LAUNCH_ID"] = "../../evil"
        self.assertIsNone(bind_launch("conv-x"))
        self.assertIsNone(launch_path("../../evil"))
