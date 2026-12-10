"""Row cw1b-suite-in-harness: the shared wish-list rows built in `plugin/lib/agentik_suite/`."""

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from agentik_suite import init as suite_init
from agentik_suite.cli import main as suite_main

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB = str(REPO_ROOT / "plugin" / "lib")
SYSTEM_PATH = "/usr/bin:/bin"
RUN_SUITE = "import sys; from agentik_suite.cli import main; sys.exit(main(sys.argv[1:]))"


class Base(unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="cw1b-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.stubs = os.path.join(self.tmp, "stubs")
        self.work = os.path.join(self.tmp, "work")
        for d in (self.home, self.stubs, self.work):
            os.makedirs(d)

    def env(self, path=None):
        return {
            "HOME": self.home,
            "PATH": path or ":".join([self.stubs, SYSTEM_PATH]),
            "XDG_CACHE_HOME": os.path.join(self.tmp, "cache"),
            "XDG_STATE_HOME": os.path.join(self.tmp, "state"),
            "XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
            "AGENTIK_SKIP_SOURCE_PULL": "1",
        }

    def stub(self, name, body, folder=None):
        path = os.path.join(folder or self.stubs, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        os.chmod(path, 0o755)
        return path

    def inproc(self, *args, env=None):
        out, err = io.StringIO(), io.StringIO()
        old = os.getcwd()
        os.chdir(self.work)
        try:
            rc = suite_main(list(args), env=env or self.env(), out=out, err=err)
        finally:
            os.chdir(old)
        return rc, out.getvalue(), err.getvalue()


class InitInterruptedTest(Base):
    """n212: a SIGTERM while `git init` runs, or a KeyboardInterrupt in the move, leaves DIR as
    it was and no stage beside it (held since ci1-init-undo)."""

    def test_sigterm_during_git_init_leaves_nothing(self):
        mark = os.path.join(self.tmp, "git-started")
        self.stub("git", "#!/bin/sh\n: > %s\nexec sleep 30\n" % mark)
        env = dict(self.env(), PYTHONPATH=LIB)
        dest = os.path.join(self.work, "hq")
        p = subprocess.Popen([sys.executable, "-B", "-c", RUN_SUITE, "init", "--kind", "hq", dest, "--yes"],
                             cwd=self.work, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 30
            while not os.path.exists(mark) and time.monotonic() < deadline and p.poll() is None:
                time.sleep(0.05)
            self.assertTrue(os.path.exists(mark), "git never started")
            p.send_signal(signal.SIGTERM)
            p.communicate(timeout=30)
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate()
        self.assertEqual(p.returncode, 143)
        self.assertEqual(os.listdir(self.work), [])

    def test_keyboard_interrupt_in_the_move_undoes_the_scaffold(self):
        dest = os.path.join(self.work, "hq")
        os.makedirs(dest)
        real, calls = os.rename, []

        def rename(a, b):
            calls.append(b)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return real(a, b)

        with mock.patch.object(suite_init.os, "rename", side_effect=rename):
            with self.assertRaises(KeyboardInterrupt):
                self.inproc("init", "--kind", "hq", dest, "--yes")
        self.assertEqual(len(calls), 2)
        self.assertEqual(os.listdir(dest), [])
        self.assertEqual(os.listdir(self.work), ["hq"])


class ConfigMendTest(Base):
    """n154: a mended `config` line is offered only where config would take its first name."""

    def remedy(self, *args):
        rc, out, err = self.inproc(*(args + ("--json",)))
        self.assertEqual(rc, 2, err)
        return json.loads(out)["error"]["remedy"]

    def test_no_tool_name_is_not_mended_into_config(self):
        self.assertTrue(self.remedy("confg", "x").endswith(" help config"))
        self.assertTrue(self.remedy("confg", "x.kind").endswith(" help config"))

    def test_a_tool_name_is_still_mended(self):
        self.assertTrue(self.remedy("confg", "harness").endswith(" config harness"))
        self.assertTrue(self.remedy("confg", "suite").endswith(" config suite"))
        self.assertTrue(self.remedy("confg").endswith(" config"))


if __name__ == "__main__":
    unittest.main()
