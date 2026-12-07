"""Hermetic multi-host suite control-plane tests for `agentik-harness` (`design/45`)."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentik_harness import VERSION
from agentik_harness.cli import main as cli_main
from agentik_suite.plan import resolve_hosts

REPO_ROOT = Path(__file__).resolve().parents[1]
SETUP_SH = REPO_ROOT / "setup"
LAUNCHER_SH = REPO_ROOT / "plugin" / "bin" / "agentik-harness"
DOOR_SH = REPO_ROOT / "plugin" / "bin" / "agentik"
SYSTEM_PATH = "/usr/bin:/bin"

CLAUDE_STUB = r'''#!/usr/bin/python3
import json, os, sys
home = os.environ["HOME"]
args = sys.argv[1:]
with open(os.path.join(home, "claude_calls.log"), "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\n")
pdir = os.path.join(home, ".claude", "plugins")
os.makedirs(pdir, exist_ok=True)
mk_path = os.path.join(pdir, "known_marketplaces.json")
ip_path = os.path.join(pdir, "installed_plugins.json")

if args[:3] == ["plugin", "marketplace", "add"] and len(args) == 4:
    mk = json.load(open(mk_path, encoding="utf-8")) if os.path.isfile(mk_path) else {}
    loc = os.path.join(pdir, "marketplaces", "agentik")
    os.makedirs(os.path.join(loc, ".claude-plugin"), exist_ok=True)
    with open(os.path.join(loc, ".claude-plugin", "marketplace.json"), "w", encoding="utf-8") as mf:
        json.dump({
            "name": "agentik",
            "plugins": [
                {"name": "session", "description": "Session budget and gate."},
                {"name": "decisions", "description": "Decision ledger."},
                {"name": "agents", "description": "Subagent router."},
                {"name": "suite", "description": "Compatibility suite plugin."},
            ],
        }, mf)
    mk["agentik"] = {"source": {"source": "github", "repo": args[3]}, "installLocation": loc}
    with open(mk_path, "w", encoding="utf-8") as fh:
        json.dump(mk, fh)
    sys.exit(0)

if args[:3] == ["plugin", "marketplace", "update"] and len(args) == 4:
    sys.exit(0)

if args[:3] == ["plugin", "marketplace", "remove"] and len(args) == 4:
    if os.path.isfile(mk_path):
        mk = json.load(open(mk_path, encoding="utf-8"))
        mk.pop(args[3], None)
        json.dump(mk, open(mk_path, "w", encoding="utf-8"))
    loc = os.path.join(pdir, "marketplaces", args[3])
    if os.path.isdir(loc):
        import shutil
        shutil.rmtree(loc)
    sys.exit(0)

if args[:2] in (["plugin", "install"], ["plugin", "update"]) and len(args) == 3:
    pid = args[2]
    name, _, market = pid.partition("@")
    ver_map = {}
    vfile = os.path.join(home, "versions.json")
    if os.path.isfile(vfile):
        ver_map = json.load(open(vfile, encoding="utf-8"))
    ver = ver_map.get(pid, "1.0.0")
    root = os.path.join(pdir, "cache", market, name, ver)
    os.makedirs(os.path.join(root, ".claude-plugin"), exist_ok=True)
    os.makedirs(os.path.join(root, "bin"), exist_ok=True)
    with open(os.path.join(root, ".claude-plugin", "plugin.json"), "w", encoding="utf-8") as pf:
        json.dump({"name": name, "version": ver}, pf)
    exe = os.path.join(root, "bin", "agentik-" + name)
    with open(exe, "w", encoding="utf-8") as ef:
        ef.write(
            "#!/usr/bin/python3\n"
            "import os, shlex, sys\n"
            "home = os.environ['HOME']\n"
            "name, ver = %r, %r\n"
            "if sys.argv[1:2] == ['install-cli']:\n"
            "    bdir = os.path.join(home, '.local', 'bin')\n"
            "    sdir = os.path.join(home, '.local', 'share', 'agentik-' + name, 'a' * 40)\n"
            "    os.makedirs(bdir, exist_ok=True)\n"
            "    os.makedirs(sdir, exist_ok=True)\n"
            "    open(os.path.join(sdir, 'agentik-' + name), 'w').write('# runner\\n')\n"
            "    body = (\n"
            "        '#!/bin/sh\\n'\n"
            "        '# agentik-' + name + ' launcher, written by `agentik-' + name + ' install-cli` (hq design/04 §2, §3).\\n'\n"
            "        'VERSION=' + shlex.quote(ver) + '\\n'\n"
            "        'TREE=' + shlex.quote(sdir) + '\\n'\n"
            "        '[ -f \"$TREE/agentik-' + name + '\" ] || exit 3\\n'\n"
            "        'if [ \"$1\" = describe ]; then\\n'\n"
            "        '  printf \\x27{\"schema\":\"agentik.describe/1\",\"ok\":true,\"tool\":\"' + name + '\",'\n"
            "        '\"version\":\"' + ver + '\",\"summary\":\"Stub tool.\",\"repo\":\"agentik-dev/agentik-' + name + '\",'\n"
            "        '\"plugin\":\"' + name + '@agentik\",\"needs\":[],\"verbs\":[{\"name\":\"doctor\",\"summary\":\"Check.\",\"top\":false}],'\n"
            "        '\"reads\":[{\"kind\":\"doctor\",\"name\":\"doctor\",\"argv\":[\"doctor\",\"--json\"]}]}\\\\n\\x27\\n'\n"
            "        '  exit 0\\n'\n"
            "        'fi\\n'\n"
            "        'if [ \"$1\" = doctor ]; then\\n'\n"
            "        '  printf \\x27{\"schema\":\"agentik.doctor/1\",\"ok\":true,\"tool\":\"' + name + '\",'\n"
            "        '\"failed\":0,\"warned\":0,\"checks\":[{\"name\":\"stub\",\"status\":\"ok\",\"detail\":\"ready\",\"remedy\":null}]}\\\\n\\x27\\n'\n"
            "        '  exit 0\\n'\n"
            "        'fi\\n'\n"
            "        'exit 0\\n'\n"
            "    )\n"
            "    dst = os.path.join(bdir, 'agentik-' + name)\n"
            "    open(dst, 'w').write(body)\n"
            "    os.chmod(dst, 0o755)\n"
            "    sys.exit(0)\n"
            "sys.exit(0)\n" % (name, ver)
        )
    os.chmod(exe, 0o755)
    ip = json.load(open(ip_path, encoding="utf-8")) if os.path.isfile(ip_path) else {"version": 2, "plugins": {}}
    ip.setdefault("plugins", {})[pid] = [{"scope": "user", "version": ver, "installPath": root}]
    with open(ip_path, "w", encoding="utf-8") as fh:
        json.dump(ip, fh)
    sys.exit(0)

if args[:2] == ["plugin", "uninstall"] and len(args) >= 3:
    pid = args[2]
    if os.path.isfile(ip_path):
        ip = json.load(open(ip_path, encoding="utf-8"))
        ip.get("plugins", {}).pop(pid, None)
        json.dump(ip, open(ip_path, "w", encoding="utf-8"))
    sys.exit(0)

sys.exit(2)
'''


class SuitePlaneBase(unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="hs1-plane-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.stubs = os.path.join(self.tmp, "stubs")
        self.cache = os.path.join(self.tmp, "cache")
        self.state = os.path.join(self.tmp, "state")
        self.config = os.path.join(self.tmp, "config")
        self.work = os.path.join(self.tmp, "work")
        for d in (self.home, self.stubs, self.cache, self.state, self.config, self.work):
            os.makedirs(d, exist_ok=True)
        git_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-C", self.work, "init", "-q"], env=git_env, check=True)

    @property
    def bindir(self):
        return os.path.join(self.home, ".local", "bin")

    def make_stub(self, name, body="#!/bin/sh\nexit 0\n", folder=None):
        target = os.path.join(folder or self.stubs, name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(body)
        os.chmod(target, 0o755)
        return target

    def make_env(self, include_bindir=True, **extra):
        parts = ([self.bindir] if include_bindir else []) + [self.stubs, SYSTEM_PATH]
        env = {
            "HOME": self.home,
            "PATH": ":".join(parts),
            "XDG_CACHE_HOME": self.cache,
            "XDG_STATE_HOME": self.state,
            "XDG_CONFIG_HOME": self.config,
        }
        env.update(extra)
        return env

    def run_exec(self, exe, *args, cwd=None, **env_extra):
        proc = subprocess.run(
            [str(exe), *args],
            cwd=cwd or self.work,
            env=self.make_env(**env_extra),
            capture_output=True,
            text=True,
            timeout=60,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def run_inproc(self, *args, **env_extra):
        out, err = io.StringIO(), io.StringIO()
        rc = cli_main(list(args), out=out, err=err, env=self.make_env(**env_extra))
        return rc, out.getvalue(), err.getvalue()


class HostDetectionAndSetupTest(SuitePlaneBase):

    def test_resolve_hosts_auto_detection_and_explicit_flags(self):
        # Empty PATH defaults to ('claude',) for setup, () for doctor
        bare = self.make_env(include_bindir=False)
        self.assertEqual(resolve_hosts(None, bare, for_doctor=False), ("claude",))
        self.assertEqual(resolve_hosts(None, bare, for_doctor=True), ())

        # Antigravity-only PATH auto-detects ('agy',) without claude
        self.make_stub("agy")
        self.assertEqual(resolve_hosts(None, bare), ("agy",))

        # Dual claude + agy PATH auto-detects ('claude', 'agy')
        self.make_stub("claude")
        self.assertEqual(resolve_hosts(None, bare), ("claude", "agy"))

        # Explicit --host overrides PATH
        self.assertEqual(resolve_hosts("auggie", bare), ("auggie",))
        self.assertEqual(resolve_hosts("all", bare), ("claude", "agy", "auggie"))

    def test_setup_dry_run_and_apply_on_agy_only_machine_without_claude(self):
        self.make_stub("agy")
        # 1. ./setup --dry-run preserves ./setup in printed command and requires no claude
        rc, out, err = self.run_exec("./setup", "--dry-run", cwd=str(REPO_ROOT), include_bindir=False)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("Setup for hosts agy (dry run)", out)
        self.assertIn("./setup", err)
        self.assertNotIn("claude", out.lower().replace(str(REPO_ROOT).lower(), ""))

        # 2. ./setup --dry-run --json reports hosts=['agy'] and zero blocked steps
        rc_j, out_j, err_j = self.run_exec(SETUP_SH, "--dry-run", "--json")
        self.assertEqual(rc_j, 0, err_j)
        plan_obj = json.loads(out_j)
        self.assertEqual(plan_obj["schema"], "agentik.setup/1")
        self.assertEqual(plan_obj["hosts"], ["agy"])
        self.assertFalse(any(s["state"] == "blocked" for s in plan_obj["steps"]))

        # 3. ./setup --yes bootstraps frozen CLI + agentik door + agentik-agy plugin
        rc_a, out_a, err_a = self.run_exec(SETUP_SH, "--yes", "--json")
        self.assertEqual(rc_a, 0, out_a + err_a)
        applied = json.loads(out_a)
        self.assertTrue(applied["ok"])
        self.assertFalse(applied["nothing"])
        self.assertTrue(os.path.isfile(os.path.join(self.bindir, "agentik-harness")))
        self.assertTrue(os.path.isfile(os.path.join(self.bindir, "agentik")))
        pdir = os.path.join(self.home, ".gemini", "config", "plugins", "agentik-agy")
        self.assertTrue(os.path.isfile(os.path.join(pdir, "plugin.json")))
        self.assertTrue(os.path.isfile(os.path.join(pdir, "hooks.json")))

        # 4. Re-running ./setup --yes is a clean no-op
        rc_a2, out_a2, err_a2 = self.run_exec(SETUP_SH, "--yes", "--json")
        self.assertEqual(rc_a2, 0, err_a2)
        self.assertTrue(json.loads(out_a2)["nothing"])

        # 5. Installed ~/.local/bin/agentik-harness runs from frozen share tree
        frozen_exe = os.path.join(self.bindir, "agentik-harness")
        rc_v, out_v, err_v = self.run_exec(frozen_exe, "--version")
        self.assertEqual(rc_v, 0, err_v)
        self.assertIn(VERSION, out_v)

        rc_d, out_d, err_d = self.run_exec(frozen_exe, "doctor", "--json")
        self.assertEqual(rc_d, 0, out_d + err_d)
        doc = json.loads(out_d)
        self.assertEqual(doc["failed"], 0)
        self.assertEqual(doc["hosts"], ["agy"])

    def test_setup_host_auggie_without_claude_writes_augment_rules(self):
        rc, out, err = self.run_exec(SETUP_SH, "--host", "auggie", "--yes", "--json", cwd=self.work)
        self.assertEqual(rc, 0, out + err)
        res = json.loads(out)
        self.assertTrue(res["ok"])
        self.assertTrue(os.path.isfile(os.path.join(self.work, ".augment", "rules", "agentik.md")))
        self.assertTrue(os.path.isfile(os.path.join(self.bindir, "agentik-harness")))

    def test_setup_update_and_remove_host_claude_preserves_marketplace_flow(self):
        self.make_stub("claude", CLAUDE_STUB)
        self.make_stub(
            "ps",
            "#!/bin/sh\necho \"1 /sbin/launchd\"\n"
            "echo \"2 /bin/sh AGENTIK_PRUNE_PROBE=$AGENTIK_PRUNE_PROBE\"\n",
        )
        rc, out, err = self.run_exec(SETUP_SH, "--host", "claude", "--yes", "--json")
        self.assertEqual(rc, 0, out + err)
        res = json.loads(out)
        self.assertTrue(res["ok"])
        self.assertEqual(res["plugins"], ["session", "decisions", "agents"])
        for tool in ("session", "decisions", "agents", "harness"):
            self.assertTrue(
                os.path.isfile(os.path.join(self.bindir, "agentik-" + tool)),
                "missing launcher for %s" % tool,
            )

        # Bump stub plugin version and run `update --host claude --yes --json`
        with open(os.path.join(self.home, "versions.json"), "w", encoding="utf-8") as vf:
            json.dump({"session@agentik": "1.1.0", "decisions@agentik": "1.0.0", "agents@agentik": "1.0.0"}, vf)
        rc_u, out_u, err_u = self.run_exec(LAUNCHER_SH, "update", "--host", "claude", "--yes", "--json")
        self.assertEqual(rc_u, 0, out_u + err_u)
        upd = json.loads(out_u)
        self.assertTrue(upd["ok"])
        sess_row = [t for t in upd["tools"] if t["name"] == "session"][0]
        self.assertEqual((sess_row["from"], sess_row["to"], sess_row["launcher"]), ("1.0.0", "1.1.0", "1.1.0"))

        # `suite@agentik` compatibility remains accepted through 2026-12-31
        rc_s, out_s, err_s = self.run_exec(LAUNCHER_SH, "setup", "suite", "--host", "claude", "--dry-run", "--json")
        self.assertEqual(rc_s, 0, err_s)
        self.assertEqual(json.loads(out_s)["plugins"], ["suite"])

        # `remove --all --host claude --yes --json` cleans up plugins, marketplace, and launchers
        rc_r, out_r, err_r = self.run_exec(LAUNCHER_SH, "remove", "--all", "--host", "claude", "--yes", "--json")
        self.assertEqual(rc_r, 0, out_r + err_r)
        self.assertTrue(json.loads(out_r)["ok"])
        self.assertFalse(os.path.exists(os.path.join(self.bindir, "agentik-session")))
        self.assertFalse(os.path.exists(os.path.join(self.bindir, "agentik-harness")))

    def test_invalid_host_flag_refused_cleanly(self):
        rc, out, err = self.run_inproc("setup", "--host", "bogus", "--dry-run")
        self.assertEqual(rc, 2)
        self.assertIn("bogus", err)


class StatusConfigDoctorInboxAndVerbsTest(SuitePlaneBase):

    def test_unified_status_joins_sibling_reads_and_antigravity_sessions(self):
        # Seed a metered Antigravity session
        sdir = os.path.join(self.state, "agentik-harness", "sessions", "conv-agy-42")
        os.makedirs(sdir, exist_ok=True)
        with open(os.path.join(sdir, "meter.json"), "w", encoding="utf-8") as mf:
            json.dump({
                "conversation_id": "conv-agy-42",
                "band": "steady",
                "estimated_tokens": 92000,
                "ceiling_tokens": 350000,
                "mark": "OK",
                "workspace": self.work,
            }, mf)

        # Seed a fake `ps` file showing a live `agy` process and current PID
        ps_file = os.path.join(self.tmp, "ps.txt")
        uid = os.getuid()
        with open(ps_file, "w", encoding="utf-8") as pf:
            pf.write("  PID  PPID   UID ELAPSED COMMAND\n")
            pf.write("%5d     1 %5d   00:05 python3 status\n" % (os.getpid(), uid))
            pf.write(" 4242     1 %5d   01:10 /opt/bin/agy -r conv-agy-42\n" % uid)

        # Seed a stub `agentik-decisions` providing a `backlog` status read
        self.make_stub(
            "agentik-decisions",
            "#!/bin/sh\n"
            "if [ \"$1\" = describe ]; then\n"
            "  printf '{\"schema\":\"agentik.describe/1\",\"ok\":true,\"tool\":\"decisions\","
            "\"version\":\"0.25.0\",\"summary\":\"Decision ledger.\",\"repo\":\"agentik-dev/agentik-decisions\","
            "\"plugin\":\"decisions@agentik\",\"needs\":[],\"verbs\":[],"
            "\"reads\":[{\"kind\":\"status\",\"name\":\"backlog\",\"argv\":[\"backlog\",\"--json\"]}]}\\n'\n"
            "  exit 0\n"
            "fi\n"
            "if [ \"$1\" = backlog ]; then\n"
            "  printf '{\"schema\":\"agentik.decisions.backlog/1\",\"ok\":true,\"repos\":[{\"handoff\":\"HANDOFF.md\","
            "\"steps\":[{\"n\":176,\"line\":5,\"title\":\"Split harness entry point\",\"done\":false,\"state\":{\"word\":\"open\"}}],"
            "\"items\":[]}],\"skipped\":[]}\\n'\n"
            "  exit 0\n"
            "fi\n"
            "exit 0\n",
        )

        rc_j, out_j, err_j = self.run_inproc("status", "--ps", ps_file, "--json")
        self.assertEqual(rc_j, 0, err_j)
        st = json.loads(out_j)
        self.assertEqual(st["schema"], "agentik.status/1")
        self.assertEqual(st["backlog"]["open"], 1)
        self.assertEqual(len(st["antigravity"]["metered_sessions"]), 1)
        self.assertEqual(st["antigravity"]["metered_sessions"][0]["conversation_id"], "conv-agy-42")
        self.assertIn(4242, st["antigravity"]["live_pids"])

        # Text screen draws both backlog and antigravity parts
        rc_t, out_t, err_t = self.run_inproc("status", "--ps", ps_file)
        self.assertEqual(rc_t, 0, err_t)
        self.assertIn("backlog", out_t)
        self.assertIn("antigravity", out_t)
        self.assertIn("conv-agy-42", out_t)

    def test_config_and_plug_contracts(self):
        # Write a user preference override
        pref_path = os.path.join(self.config, "agentik", "preferences.yaml")
        os.makedirs(os.path.dirname(pref_path), exist_ok=True)
        with open(pref_path, "w", encoding="utf-8") as pf:
            pf.write("context:\n  ceiling_tokens: 320000\n")

        # Top-level `config --json` lists harness with changed count = 1
        rc, out, err = self.run_inproc("config", "--json")
        self.assertEqual(rc, 0, err)
        cfg_list = json.loads(out)
        self.assertEqual(cfg_list["schema"], "agentik.config/1")
        h_row = [t for t in cfg_list["tools"] if t["name"] == "harness"][0]
        self.assertEqual(h_row["differ"], 1)

        # `config harness.context.ceiling_tokens` renders card
        rc_k, out_k, err_k = self.run_inproc("config", "harness.context.ceiling_tokens")
        self.assertEqual(rc_k, 0, err_k)
        self.assertIn("320000", out_k)

        # `describe config --json` and keyed / unknown-key reads follow GUIDE section 11.4
        rc_dc, out_dc, err_dc = self.run_inproc("describe", "config", "--json", "context.ceiling_tokens")
        self.assertEqual(rc_dc, 0, err_dc)
        dc_obj = json.loads(out_dc)
        self.assertEqual(len(dc_obj["settings"]), 1)
        self.assertEqual(dc_obj["settings"][0]["value"], 320000)

        rc_unk, out_unk, err_unk = self.run_inproc("describe", "config", "--json", "no.such.key")
        self.assertEqual(rc_unk, 0, err_unk)
        self.assertEqual(json.loads(out_unk)["settings"], [])

    def test_inbox_init_records_scrub_and_completion(self):
        # 1. `inbox --json` reads open questions from a stub `questions` provider
        q_payload = json.dumps({
            "schema": "agentik.questions/1",
            "ok": True,
            "repos": [{
                "repo": self.work,
                "file": "OPEN-QUESTIONS.md",
                "answered": 0,
                "decided": {"count": 1, "newest": "2026-12-05"},
                "questions": [{
                    "n": 3,
                    "title": "Pick host",
                    "line": 4,
                    "state": "open",
                    "why": "Needed",
                    "proposed": "2026-12-05",
                    "recommended": "agy",
                    "text": "## 3. Pick host",
                }],
            }],
            "skipped": [],
        })
        self.make_stub(
            "agentik-decisions",
            "#!/usr/bin/python3\nimport sys\n"
            "if sys.argv[1:2] == ['describe']:\n"
            "    print(%r)\n"
            "elif sys.argv[1:2] == ['questions']:\n"
            "    print(%r)\n"
            % (
                json.dumps({
                    "schema": "agentik.describe/1",
                    "ok": True,
                    "tool": "decisions",
                    "version": "0.25.0",
                    "summary": "Ledger.",
                    "repo": "agentik-dev/agentik-decisions",
                    "plugin": "decisions@agentik",
                    "needs": [],
                    "verbs": [{"name": "reply", "summary": "Reply.", "top": False}],
                    "reads": [{"kind": "status", "name": "questions", "argv": ["questions", "--json"]}],
                }),
                q_payload,
            ),
        )
        rc_in, out_in, err_in = self.run_inproc("inbox", self.work, "--json")
        self.assertEqual(rc_in, 0, err_in)
        in_obj = json.loads(out_in)
        self.assertEqual(in_obj["schema"], "agentik.inbox/1")
        self.assertEqual(len(in_obj["checkouts"][0]["questions"]), 1)
        self.assertEqual(in_obj["checkouts"][0]["questions"][0]["title"], "Pick host")

        # 2. `init --kind hq <dir>` scaffolds a fresh coordinating repo
        hq_dir = os.path.join(self.tmp, "fresh-hq")
        rc_init, out_init, err_init = self.run_inproc("init", "--kind", "hq", hq_dir, "--yes", "--json")
        self.assertEqual(rc_init, 0, err_init)
        self.assertTrue(os.path.isfile(os.path.join(hq_dir, "DECISIONS.md")))
        self.assertTrue(os.path.isfile(os.path.join(hq_dir, "HANDOFF.md")))

        # 3. `records --json` resolves state='own'
        rc_rec, out_rec, err_rec = self.run_inproc("records", hq_dir, "--json")
        self.assertEqual(rc_rec, 0, err_rec)
        self.assertEqual(json.loads(out_rec)["state"], "own")

        # 4. `scrub` redacts private email and home path and `--check` exits 1 when dirty
        dirty_file = os.path.join(self.tmp, "note.txt")
        fake_addr = "owner" + "@" + "example.org"
        with open(dirty_file, "w", encoding="utf-8") as df:
            df.write("Contact %s regarding %s/secret.yaml\n" % (fake_addr, self.home))
        rc_sc_chk, _, _ = self.run_inproc("scrub", dirty_file, "--check")
        self.assertEqual(rc_sc_chk, 1)
        rc_sc, out_sc, err_sc = self.run_inproc("scrub", dirty_file)
        self.assertEqual(rc_sc, 0, err_sc)
        self.assertNotIn(fake_addr, out_sc)
        self.assertNotIn(self.home, out_sc)
        self.assertIn("<email-1>", out_sc)

        # 5. `completion zsh`, `completion bash`, and `completion words`
        rc_cz, out_cz, err_cz = self.run_inproc("completion", "zsh")
        self.assertEqual(rc_cz, 0, err_cz)
        self.assertIn("agentik-harness", out_cz)
        rc_cw, out_cw, err_cw = self.run_inproc("completion", "words", "--", "harness", "")
        self.assertEqual(rc_cw, 0, err_cw)
        offered = {line.split("\t")[0] for line in out_cw.splitlines() if line}
        self.assertIn("sync", offered)
        self.assertIn("setup", offered)
        self.assertIn("status", offered)

        # 6. Zero-arg overview and `help sync`
        rc_zero, out_zero, err_zero = self.run_inproc()
        self.assertEqual(rc_zero, 0, err_zero)
        self.assertIn("setup", out_zero)
        self.assertIn("status", out_zero)

        rc_hs, out_hs, err_hs = self.run_inproc("help", "sync")
        self.assertEqual(rc_hs, 0, err_hs)
        self.assertIn("--host", out_hs)

    def test_both_top_level_and_harness_prefixed_invocations_work(self):
        # Bootstrap frozen `agentik` + `agentik-harness` on a clean agy-only PATH
        self.make_stub("agy")
        rc, out, err = self.run_exec(SETUP_SH, "--yes", "--json")
        self.assertEqual(rc, 0, out + err)
        door = os.path.join(self.bindir, "agentik")
        # Both top-level `agentik <verb>` (routed via `plane()`) and `agentik harness <verb>` work
        for args in (
            ("status", "--json"),
            ("doctor", "--json"),
            ("config", "--json"),
            ("setup", "--dry-run", "--json"),
            ("update", "--dry-run", "--json"),
            ("harness", "status", "--json"),
            ("harness", "doctor", "--json"),
            ("harness", "config", "--json"),
            ("harness", "setup", "--dry-run", "--json"),
            ("harness", "update", "--dry-run", "--json"),
            ("harness", "sync", "--host", "agy", "--dry-run", "--json"),
        ):
            rc_c, out_c, err_c = self.run_exec(door, *args)
            self.assertEqual(rc_c, 0, "%s: %s %s" % (args, out_c, err_c))
            self.assertTrue(json.loads(out_c)["ok"])

    def test_setup_update_and_doctor_emit_copy_safe_workflow_guidance(self):
        self.make_stub("agy")
        self.make_stub(
            "ps",
            "#!/bin/sh\necho \"1 /sbin/launchd\"\n"
            "echo \"2 /bin/sh AGENTIK_PRUNE_PROBE=$AGENTIK_PRUNE_PROBE\"\n",
        )
        rc_s, out_s, err_s = self.run_exec(SETUP_SH, "--host", "agy", "--yes")
        self.assertEqual(rc_s, 0, out_s + err_s)
        for expected in (
            "    agentik harness session",
            "    agentik harness session --host claude --profile orchestrator-opus --park",
            '    agentik harness exec --host claude --model opus -- "<prompt>"',
            "    agentik observer watch",
        ):
            self.assertIn(expected, out_s)
        self.assertIn("next: agentik harness session", err_s)

        door = os.path.join(self.bindir, "agentik")
        rc_d, out_d, err_d = self.run_exec(door, "doctor")
        self.assertEqual(rc_d, 0, out_d + err_d)
        self.assertIn("    agentik harness session --host claude --profile orchestrator-opus --park", out_d)
        self.assertIn("    agentik observer watch", out_d)

        rc_u, out_u, err_u = self.run_exec(door, "update", "--host", "agy", "--yes")
        self.assertEqual(rc_u, 0, out_u + err_u)
        self.assertIn("    agentik harness session", out_u)
        self.assertIn('    agentik harness exec --host claude --model opus -- "<prompt>"', out_u)
        self.assertIn("    agentik observer watch", out_u)


if __name__ == "__main__":
    unittest.main()
