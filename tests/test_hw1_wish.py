"""Row hw1-harness-wish: the wish list's small rows n4, n5, n8, n10 and n14.

Each test runs under the temporary HOME of `HarnessBase`; nothing reads or writes the live home.
"""

import io
import json
import os
import subprocess
from unittest import mock

from agentik_harness import agy_assets
from agentik_harness import cli as harness_cli
from agentik_harness import exec_run
from tests.test_harness import HarnessBase


class SyncAgentsErrorTest(HarnessBase):
    """n5: an `AGENTS.md` action with status `error` fails `sync --check`."""

    def test_agents_error_fails_check(self):
        self.write(os.path.join(self.repo, "DECISIONS.md"), "# Decisions\n")
        self.write(os.path.join(self.repo, "CLAUDE.md"), "# A contract with no generated block\n")
        self.run_cli("sync", "--host", "auggie", self.repo)
        rc, out, _ = self.run_cli("sync", "--host", "auggie", "--check", "--json", self.repo)
        states = {os.path.basename(a["target"]): a["status"] for a in json.loads(out)["actions"]}
        self.assertEqual(states["AGENTS.md"], "error", out)
        self.assertEqual(rc, 1, out)


class AuggieCommandBodiesTest(HarnessBase):
    """n4 and n10: the auggie command files are host-neutral and read only three skills."""

    def test_no_antigravity_lines(self):
        files = agy_assets.auggie_command_files({})
        decisions = files["agentik-decisions.md"]
        self.assertNotIn("Antigravity", decisions)
        self.assertNotIn("ask_question", decisions)
        self.assertIn("\n3. **Recording answers", decisions)
        self.assertNotIn("agy -r", files["agentik-session.md"])

    def test_agy_skills_keep_their_text(self):
        rendered = agy_assets.render_agy_plugin_files({})
        self.assertIn("ask_question", rendered["skills/decisions/SKILL.md"])
        self.assertIn("agy -r <successor_cid>", rendered["skills/session/SKILL.md"])
        cli_ux = agy_assets.auggie_command_files({})["agentik-cli-ux.md"]
        self.assertTrue(rendered["skills/cli-ux/SKILL.md"].rstrip().endswith(cli_ux.split("---", 2)[2].strip()))

    def test_renders_no_plugin_set(self):
        with mock.patch.object(agy_assets, "render_agy_plugin_files", side_effect=AssertionError("rendered")):
            files = agy_assets.auggie_command_files({})
        self.assertEqual(sorted(files), ["agentik-cli-ux.md", "agentik-decisions.md", "agentik-session.md"])


class ExecFixNewlineTest(HarnessBase):
    """n8: a refusal's `fix` line keeps the prompt's newline."""

    def test_fix_line_escapes_newline(self):
        rc, _, err = self.run_cli("exec", "--host", "auggie", "--lane", "local", "--", "a\nb")
        self.assertEqual(rc, 2, err)
        self.assertIn("-- $'a\\nb'", err)

    def test_shell_word_round_trips(self):
        for prompt in ("a\nb", "it's\ta\\n", "plain words", "-x"):
            word = exec_run._shell_word(prompt)
            self.assertNotIn("\n", word)
            got = subprocess.run(["/bin/bash", "-c", "printf %s " + word],
                                 stdout=subprocess.PIPE, check=True).stdout.decode("utf-8")
            self.assertEqual(got, prompt)
        self.assertEqual(exec_run._shell_word("a b"), "'a b'")


class AliasRefusalQuoteTest(HarnessBase):
    """n14: the alias refusal's message quotes the words before the verb."""

    def test_before_is_quoted(self):
        out, err = io.StringIO(), io.StringIO()
        env = {"HOME": self.home, "NO_COLOR": "1", "PATH": "/usr/bin:/bin"}
        rc = harness_cli.main(["--repo=a b", "tasks", "x"], out=out, err=err, env=env)
        self.assertEqual(rc, 2)
        self.assertIn("'--repo=a b' goes after tasks", err.getvalue())
