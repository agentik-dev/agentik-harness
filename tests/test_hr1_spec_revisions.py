"""hr1-spec-revisions: the spec tool's waiting revisions in `status` and `status --check`.

Each test runs the command in its own process, in a temp working folder, under a temp HOME with
no plugin registry and temp XDG folders; `agentik-spec` is a stub on a temp PATH, never the real
one. The stub answers from `spec.json` beside it and logs each argv it is started with.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB = str(REPO_ROOT / "plugin" / "lib")
SYSTEM_PATH = "/usr/bin:/bin"
RUN = ("import sys; sys.path.insert(0, sys.argv[1]); "
       "from agentik_harness.cli import main; sys.exit(main(sys.argv[2:]))")
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")  # every control character but a newline

STUB = r'''#!%s
import json, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "spec.json"), encoding="utf-8") as fh:
    cfg = json.load(fh)
with open(cfg["log"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1:2] == ["describe"]:
    sys.stdout.write(json.dumps(cfg["describe"]) + "\n")
    sys.exit(0)
if cfg.get("sleep"):
    child = subprocess.Popen(["sleep", str(cfg["sleep"])])
    with open(cfg["pids"], "w", encoding="utf-8") as fh:
        fh.write("%%d %%d\n" %% (os.getpid(), child.pid))
    time.sleep(cfg["sleep"])
sys.stdout.write(cfg["answer"])
sys.exit(cfg.get("exit", 0))
''' % sys.executable

READ = {"kind": "status", "name": "revisions", "argv": ["status", "--check", "--json"]}


def describe(reads=(READ,)):
    return {"schema": "agentik.describe/1", "ok": True, "tool": "spec", "version": "0.10.1",
            "summary": "Requirements files.", "repo": "agentik-dev/agentik-spec",
            "plugin": "spec@agentik", "needs": [], "verbs": [], "reads": list(reads)}


def answer(waiting=(), unreadable=()):
    return json.dumps({"schema": "agentik.spec.status-check/1", "ok": True, "tool": "spec",
                       "waiting": list(waiting), "unreadable": list(unreadable)}) + "\n"


def entry(key, revision, path, last=None):
    return {"key": key, "revision": revision, "last": last, "path": path}


class SpecRevisionsBase(unittest.TestCase):

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="hr1-spec-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.stubs = os.path.join(self.tmp, "stubs")
        self.work = os.path.join(self.tmp, "work")
        self.config = os.path.join(self.tmp, "config")
        for d in (self.home, self.stubs, self.work, self.config):
            os.makedirs(d)
        self.log = os.path.join(self.tmp, "argv.log")
        self.pids = os.path.join(self.tmp, "pids")

    def env(self):
        return {"HOME": self.home, "PATH": self.stubs + ":" + SYSTEM_PATH,
                "XDG_CACHE_HOME": os.path.join(self.tmp, "cache"),
                "XDG_STATE_HOME": os.path.join(self.tmp, "state"),
                "XDG_CONFIG_HOME": self.config, "NO_COLOR": "1"}

    def spec(self, answer_text="", code=0, sleep=None, reads=(READ,)):
        """The stub `agentik-spec` on the temp PATH, answering `answer_text` with `code`."""
        with open(os.path.join(self.stubs, "spec.json"), "w", encoding="utf-8") as fh:
            json.dump({"log": self.log, "pids": self.pids, "describe": describe(reads),
                       "answer": answer_text, "exit": code, "sleep": sleep}, fh)
        path = os.path.join(self.stubs, "agentik-spec")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(STUB)
        os.chmod(path, 0o755)

    def watcher(self, name="demo"):
        folder = os.path.join(self.config, "agentik", "suite")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "config.yaml"), "w", encoding="utf-8") as fh:
            fh.write("watchers:\n  %s:\n    match: %s-proc\n    start: %s-start\n" % (name, name, name))
        ps = os.path.join(self.tmp, "ps.txt")
        with open(ps, "w", encoding="utf-8") as fh:
            fh.write("  PID  PPID   UID ELAPSED COMMAND\n%5d     1 %5d   00:05 python3 status\n"
                     % (os.getpid(), os.getuid()))
        return ps

    def run_cmd(self, *args):
        proc = subprocess.run([sys.executable, "-c", RUN, LIB] + list(args), cwd=self.work,
                              env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=60)
        return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")

    def check(self, *extra):
        return self.run_cmd("status", "--check", *extra)

    def check_json(self, *extra):
        rc, out, err = self.run_cmd("status", "--check", "--json", *extra)
        return rc, json.loads(out), out

    def full(self):
        rc, out, err = self.run_cmd("status", "--json")
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    @staticmethod
    def source(obj, name):
        return next((s for s in obj["sources"] if s["name"] == name), None)


class FullReadTest(SpecRevisionsBase):

    def test_a2_two_waiting_one_unreadable(self):
        self.spec(answer([entry("auth", 3, "/w/req/auth.md", 2), entry("billing", 1, "/w/req/bill ing.md")],
                         ["/w/req/broken.md"]))
        obj = self.full()
        self.assertEqual(obj["owner"]["revisions"], 2)
        self.assertEqual(self.source(obj, "revisions")["state"], "ok")
        owner = [h for h in obj["hand"] if h["part"] == "owner"]
        self.assertEqual(owner, [
            {"part": "owner", "kind": "revision_waiting", "name": "auth",
             "remedy": "agentik spec intake /w/req/auth.md"},
            {"part": "owner", "kind": "revision_waiting", "name": "billing",
             "remedy": "agentik spec intake '/w/req/bill ing.md'"},
            {"part": "owner", "kind": "revision_unreadable", "name": "/w/req/broken.md",
             "remedy": "agentik spec status --check"},
        ])


class CheckFormTest(SpecRevisionsBase):

    def test_a6_one_waiting_no_watcher(self):
        self.spec(answer([entry("auth", 3, "/w/req/auth.md")]))
        rc, out, err = self.check()
        self.assertEqual(rc, 1, out + err)
        lines = out.splitlines()
        self.assertEqual(len(lines), 1, out)
        self.assertIn("auth", lines[0])
        self.assertIn("agentik spec intake /w/req/auth.md", lines[0])
        rc, obj, _ = self.check_json()
        self.assertEqual(rc, 1)
        self.assertEqual(obj["revisions"]["state"], "ok")
        self.assertEqual(obj["revisions"]["waiting"],
                         [{"key": "auth", "revision": 3, "path": "/w/req/auth.md"}])
        self.assertEqual(obj["revisions"]["unreadable"], [])


if __name__ == "__main__":
    unittest.main()
