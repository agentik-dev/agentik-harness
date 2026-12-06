"""`agentik harness session`: run `agy` on the terminal and re-attach the same pane to its successor.

Mode 3A (default on a TTY): `agy` runs with the supervisor's stdin, stdout, and stderr
(no PTY copy loop). When it exits 0 and its conversation's `meter.json` names a
`successor_cid`, the supervisor restores the saved `termios` attributes, prints one
transition line, and starts `agy -r <successor_cid>` with the saved pass-through flags.

Mode 3B (`--auto-rotate`, and `--headless` print loops): the supervisor polls the
meter once per second (local `stat` only) and, after the handover completes and the
session sits idle with no pending approval for `--quiet-seconds`, sends SIGTERM to
`agy` (SIGHUP after 3 s, SIGKILL after 3 more), restores the terminal, and hops.

Binding: the child gets `AGENTIK_LAUNCH_ID` and `AGENTIK_SUPERVISOR_PID`; the hooks and
the statusline write `$XDG_STATE_HOME/agentik-harness/launches/<launch_id>.json` with the
conversation id, so a fresh `agy` (no `-r`) is still tied to its `meter.json`.

Bounds: automatic hops need `min_rotation_floor_seconds` (600) of runtime on the
current conversation; every hop counts toward `max_rotations_24h` (12) per launch.
"""

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid

from .band import read_meter, state_dir, valid_conversation_id
from .yaml_lite import load_merged_preferences

try:
    import termios
except ImportError:  # pragma: no cover - non-POSIX hosts
    termios = None

__all__ = [
    "SessionSupervisor",
    "bind_launch",
    "cmd_session",
    "launch_path",
    "strip_pinning_flags",
]

# Flags that pin a conversation or a first prompt; dropped on every hop.
PIN_WITH_VALUE = frozenset({
    "-r", "--resume", "--conversation", "-i", "--prompt-interactive", "-p", "--print", "--prompt",
})
PIN_BARE = frozenset({"-c", "--continue"})
TERM_RESET = "\033[?1000l\033[?1002l\033[?1003l\033[?1006l\033[?2004l\033[?25h\033[?1049l"
HEADLESS_HOP_PROMPT = (
    "Report in three lines what you have done since the handover and what `Next act` is now; "
    "start no new work in this turn (the handover prompt already queued it)."
)
MIN_USER_TURNS = 3
LAUNCH_KEEP_SECONDS = 7 * 86400
_LAUNCH_RE = re.compile(r"\A[A-Za-z0-9-]{8,64}\Z")


def launch_path(launch_id, env=None):
    if not launch_id or not _LAUNCH_RE.match(str(launch_id)):
        return None
    return os.path.join(state_dir(env), "launches", "%s.json" % launch_id)


def bind_launch(conversation_id, workspace=None, env=None, agy_pid=None):
    """Record `launches/<AGENTIK_LAUNCH_ID>.json` for a hook or statusline running under `session`.

    Returns the path written, or `None` outside a supervisor or for unsafe ids.
    """
    env = os.environ if env is None else env
    path = launch_path(env.get("AGENTIK_LAUNCH_ID"), env)
    if not path or not valid_conversation_id(conversation_id) or conversation_id == "local":
        return None
    doc = {}
    try:
        with open(path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            doc = loaded
    except (OSError, ValueError):
        doc = {}
    if doc.get("conversation_id") == conversation_id and doc.get("agy_pid") == (agy_pid or os.getppid()):
        return path
    doc.update({
        "conversation_id": conversation_id,
        "workspace": workspace or doc.get("workspace") or os.getcwd(),
        "agy_pid": agy_pid or os.getppid(),
        "supervisor_pid": int(env.get("AGENTIK_SUPERVISOR_PID") or 0) or None,
        "bound_at": round(time.time(), 3),
    })
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        tmp = path + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
        os.replace(tmp, path)
    except OSError:
        return None
    return path


def strip_pinning_flags(args):
    """Drop `-r/--resume/--conversation`, `-c/--continue`, `-i`, and `-p` (with values)."""
    out = []
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg in PIN_BARE:
            continue
        if arg in PIN_WITH_VALUE:
            skip = True
            continue
        if any(arg.startswith(flag + "=") for flag in PIN_WITH_VALUE if flag.startswith("--")):
            continue
        out.append(arg)
    return out


def _pinned_conversation(args):
    for i, arg in enumerate(args):
        if arg in ("-r", "--resume", "--conversation") and i + 1 < len(args):
            return args[i + 1]
        for flag in ("--resume=", "--conversation="):
            if arg.startswith(flag):
                return arg[len(flag):]
    return None


class SessionSupervisor(object):
    """One launch chain: spawn `agy`, wait or poll, hop to the successor, repeat."""

    def __init__(self, agy_args, agy_bin="agy", env=None, auto_rotate=False, headless=False,
                 quiet_seconds=30, floor_seconds=600, max_rotations=12, tty_fd=None,
                 out=None, err=None, poll_interval=1.0, kill_grace=3.0, clock=None):
        self.env = dict(os.environ if env is None else env)
        self.args = list(agy_args)
        self.agy_bin = agy_bin
        self.auto_rotate = bool(auto_rotate or headless)
        self.headless = bool(headless)
        self.quiet_seconds = float(quiet_seconds)
        self.floor_seconds = float(floor_seconds)
        self.max_rotations = int(max_rotations)
        self.tty_fd = tty_fd
        self.out = out or sys.stdout
        self.err = err or sys.stderr
        self.poll_interval = float(poll_interval)
        self.kill_grace = float(kill_grace)
        self.clock = clock or time.time
        self.launch_id = str(uuid.uuid4())
        self.rotations = []
        self.saved_tty = None
        self.child = None
        self.hop_started = None
        self.tty_restored = False
        self.stop_signal = None

    # terminal state

    def save_tty(self):
        if termios is None or self.tty_fd is None:
            return
        try:
            if os.isatty(self.tty_fd):
                self.saved_tty = termios.tcgetattr(self.tty_fd)
        except (OSError, termios.error):
            self.saved_tty = None

    def restore_tty(self):
        if termios is None or self.tty_fd is None or self.saved_tty is None or self.tty_restored:
            return
        self.tty_restored = True
        try:
            termios.tcsetattr(self.tty_fd, termios.TCSADRAIN, self.saved_tty)
            os.write(self.tty_fd, TERM_RESET.encode("ascii"))
        except (OSError, termios.error):
            pass

    # binding and meter

    def child_env(self):
        env = dict(self.env)
        env["AGENTIK_LAUNCH_ID"] = self.launch_id
        env["AGENTIK_SUPERVISOR_PID"] = str(os.getpid())
        if self.headless:
            env["AGENTIK_SESSION_MODE"] = "unattended"
        return env

    def bound_conversation(self):
        path = launch_path(self.launch_id, self.env)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            cid = doc.get("conversation_id") if isinstance(doc, dict) else None
        except (OSError, ValueError, TypeError):
            cid = None
        if cid and valid_conversation_id(cid):
            return cid
        pinned = _pinned_conversation(self.args)
        return pinned if pinned and valid_conversation_id(pinned) else None

    def successor(self):
        cid = self.bound_conversation()
        meter = read_meter(cid, self.env) if cid else None
        succ = str((meter or {}).get("successor_cid") or "")
        if succ and succ != cid and valid_conversation_id(succ):
            return cid, succ, meter
        return cid, None, meter

    def _record_launch(self, extra):
        path = launch_path(self.launch_id, self.env)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError, TypeError):
            doc = {}
        doc.update(extra)
        try:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=2)
            os.replace(path + ".tmp", path)
        except OSError:
            pass

    # rotation bounds

    def rotations_24h(self):
        cutoff = self.clock() - 86400
        self.rotations = [t for t in self.rotations if t >= cutoff]
        return len(self.rotations)

    def may_rotate(self, automatic, meter=None):
        """Every hop counts toward the 24 h cap. The floor guards fault loops only: it
        applies to an automatic hop out of a successor this supervisor hopped into,
        unless that successor already saw `MIN_USER_TURNS` owner turns."""
        if self.rotations_24h() >= self.max_rotations:
            return False, "the launch reached %d rotations in 24 h" % self.max_rotations
        if (
            automatic
            and self.rotations
            and self.hop_started is not None
            and (self.clock() - self.hop_started) < self.floor_seconds
            and int((meter or {}).get("user_turns") or 0) < MIN_USER_TURNS
        ):
            return False, "the successor hit its handover inside the %d s floor" % self.floor_seconds
        return True, None

    # child lifecycle

    def spawn(self):
        self.hop_started = self.clock()
        self.tty_restored = False
        self.child = subprocess.Popen([self.agy_bin] + self.args, env=self.child_env())
        return self.child

    def terminate_child(self):
        child = self.child
        if child is None or child.poll() is not None:
            return
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGKILL):
            try:
                child.send_signal(sig)
            except OSError:
                return
            deadline = time.time() + self.kill_grace
            while time.time() < deadline:
                if child.poll() is not None:
                    return
                time.sleep(0.05)

    def wait_child(self):
        """Wait for `agy`; under auto-rotate, end it once a completed handover sits quiet."""
        child = self.child
        if not self.auto_rotate or self.headless:
            return child.wait(), False
        quiet_since = None
        auto_blocked = False
        while True:
            try:
                return child.wait(timeout=self.poll_interval), False
            except subprocess.TimeoutExpired:
                pass
            if auto_blocked:
                continue
            _cid, succ, meter = self.successor()
            meter = meter or {}
            settled = (
                succ
                and str(meter.get("handover_state")) == "completed"
                and str(meter.get("agent_state") or "idle") == "idle"
                and not meter.get("tool_confirmation_pending")
            )
            if not settled:
                quiet_since = None
                continue
            now = self.clock()
            quiet_since = quiet_since if quiet_since is not None else now
            if now - quiet_since < self.quiet_seconds:
                continue
            ok, why = self.may_rotate(automatic=True, meter=meter)
            if not ok:
                auto_blocked = True
                self.err.write("agentik session: auto-rotate stopped: %s; type /exit to switch.\n" % why)
                continue
            self.terminate_child()
            return child.wait(), True

    def prune_launches(self):
        """Drop `launches/*.json` older than 7 days so bindings never pile up."""
        ldir = os.path.join(state_dir(self.env), "launches")
        cutoff = time.time() - LAUNCH_KEEP_SECONDS
        try:
            names = os.listdir(ldir)
        except OSError:
            return
        for name in names:
            path = os.path.join(ldir, name)
            try:
                if name.endswith(".json") and os.path.getmtime(path) < cutoff:
                    os.unlink(path)
            except OSError:
                continue

    def run(self):
        self.prune_launches()
        self.save_tty()
        previous = {}

        def on_signal(signum, _frame):
            # Forward and let the loop's wait reap the child; never wait inside the handler
            # (the interrupted wait holds Popen's lock).
            self.stop_signal = signum
            child = self.child
            if child is None or child.returncode is not None:
                self.restore_tty()
                raise SystemExit(128 + signum)
            try:
                os.kill(child.pid, signum)
            except OSError:
                return

            def escalate():
                for sig in (signal.SIGHUP, signal.SIGKILL):
                    time.sleep(self.kill_grace)
                    if child.returncode is not None:
                        return
                    try:
                        os.kill(child.pid, sig)
                    except OSError:
                        return

            threading.Thread(target=escalate, daemon=True).start()

        for sig in (signal.SIGTERM, signal.SIGHUP):
            previous[sig] = signal.signal(sig, on_signal)
        previous[signal.SIGINT] = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            return self._loop()
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            self.restore_tty()

    def _loop(self):
        while True:
            try:
                self.spawn()
            except OSError as exc:
                self.err.write("agentik session: cannot start %s: %s\n" % (self.agy_bin, exc))
                return 127
            rc, by_signal = self.wait_child()
            self.restore_tty()
            if self.stop_signal:
                raise SystemExit(128 + self.stop_signal)
            cid, succ, meter = self.successor()
            if not succ or not (rc == 0 or by_signal):
                return rc if rc >= 0 else 128 - rc
            ok, why = self.may_rotate(automatic=self.headless, meter=meter)
            if not ok:
                self.err.write("agentik session: not switching to %s: %s; resume it with:\n" % (succ, why))
                self.err.write("    %s\n" % self._attach_line(meter, succ))
                return rc if rc >= 0 else 0
            self.rotations.append(self.clock())
            handover = (meter or {}).get("handover_path") or "its handover"
            self.out.write("Agentik: attached to successor %s from %s\n" % (succ, handover))
            self.out.flush()
            hop_args = strip_pinning_flags(self.args) + ["-r", succ]
            if self.headless:
                hop_args += ["-p", HEADLESS_HOP_PROMPT]
            self._record_launch({"predecessor_cid": cid, "conversation_id": succ,
                                 "rotations": list(self.rotations)})
            self.args = hop_args

    @staticmethod
    def _attach_line(meter, succ):
        ws = (meter or {}).get("workspace") or os.getcwd()
        return "cd %s && agy -r %s" % (shlex.quote(ws), succ)


def cmd_session(args, out, err):
    env = getattr(args, "_env", None)
    env = os.environ if env is None else env
    agy_args = list(args.agy_args or [])
    if agy_args and agy_args[0] == "--":
        agy_args = agy_args[1:]
    agy_bin = args.agy or env.get("AGY_BIN") or shutil.which("agy", path=env.get("PATH")) or "agy"
    prefs, _ = load_merged_preferences(cwd=os.getcwd(), env=env)
    ctx = prefs.get("context") or {}
    auto = bool(args.auto_rotate or ctx.get("auto_rotate_tui", False))
    tty_fd = sys.stdin.fileno() if hasattr(sys.stdin, "fileno") else None
    try:
        if tty_fd is not None and not os.isatty(tty_fd):
            tty_fd = None
    except (OSError, ValueError):
        tty_fd = None
    if args.headless and tty_fd is not None and not agy_args:
        err.write("agentik session: --headless needs agy print-mode flags, for example:\n")
        err.write("    agentik harness session --headless -- -p 'Run Next act'\n")
        return 2
    sup = SessionSupervisor(
        agy_args,
        agy_bin=agy_bin,
        env=env,
        auto_rotate=auto,
        headless=args.headless,
        quiet_seconds=args.quiet_seconds if args.quiet_seconds is not None
        else ctx.get("auto_rotate_quiet_seconds", 30),
        floor_seconds=ctx.get("min_rotation_floor_seconds", 600),
        max_rotations=args.max_rotations if args.max_rotations is not None
        else ctx.get("max_rotations_24h", 12),
        tty_fd=tty_fd,
        out=out,
        err=err,
    )
    return sup.run()
