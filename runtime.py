"""Rex launch shim. Executed with isolated Python, never sourced by a shell."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import string
import subprocess
import sys
import time

FLAGS = {"codex": "resume", "agy": "--conversation", "opencode": "--session"}
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
OC_ID = re.compile(r"ses_[a-zA-Z0-9_-]{1,128}")


def packet(app, pid, sid, token):
    """OSC 7577 signs the bytes before :mac= followed by ':' and the terminal token."""
    pattern = OC_ID if app == "opencode" else UUID
    if pid <= 1 or not token or not pattern.fullmatch(sid):
        raise ValueError("Invalid report")
    argv = ",".join(
        base64.b64encode(s.encode()).decode() for s in (app, FLAGS[app], sid)
    )
    body = f"pid={pid}:time={int(time.time())}:argv={argv}"
    mac = hashlib.sha256((body + ":" + token).encode()).hexdigest()
    return f"\x1b]7577;{body}:mac={mac}\x1b\\".encode()


def discover(app, paths):
    """Only accept a unique session owned by this foreground process."""
    ids = set()
    home = Path.home()
    sessions = Path(os.getenv("CODEX_HOME") or home / ".codex").resolve() / "sessions"
    presence = home / ".gemini/antigravity-cli/presence"
    for path in paths:
        if app == "agy":
            if (
                path.parent == presence
                and path.suffix == ".lock"
                and UUID.fullmatch(path.stem)
            ):
                ids.add(path.stem)
        elif (
            app == "codex"
            and sessions in path.parents
            and path.match("rollout-*.jsonl")
        ):
            sid = path.stem[-36:]
            if not UUID.fullmatch(sid):
                continue
            try:
                with path.open("rb") as stream:
                    row = json.loads(stream.readline(2_000_000))
                meta = row["payload"]
                if (
                    row["type"] == "session_meta"
                    and meta["source"] == "cli"
                    and meta["id"] == sid
                ):
                    ids.add(sid)
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return next(iter(ids)) if len(ids) == 1 else None


def current(app, pid):
    files = subprocess.check_output(
        ["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), "-c", app, "-Fn0"],
        timeout=4,
    )
    return discover(
        app,
        (Path(os.fsdecode(f[1:])) for f in files.split(b"\0") if f.startswith(b"n/")),
    )


def watch(app, pid, sid):
    # exec preserves the launcher's PID. Stop on reparenting, even if the PID is reused.
    last = None
    token = os.environ.pop("OSC7577_TOKEN")
    while os.getppid() == pid:
        time.sleep(0.8 if sid else (12 if last else 3))
        if os.getppid() != pid:
            return
        try:
            found = sid or current(app, pid)
        except subprocess.SubprocessError:
            continue
        if found and found != last and os.getppid() == pid:
            os.write(1, packet(app, pid, found, token))
            last = found
        if sid:
            return


def new_id():
    # OpenCode v2 uses a descending timestamp and a 14-character random suffix.
    stamp = ~((time.time_ns() // 1_000_000 << 12) | 1) & 0xFFFFFFFFFFFF
    suffix = "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(14)
    )
    return f"ses_{stamp:012x}{suffix}"


def plan(app, args):
    """Conservative allowlist. Pass unrecognized CLI forms through unchanged."""
    if app == "opencode":
        if not args:
            args = ["--session", new_id()]
        if (
            len(args) == 2
            and args[0] in ("-s", "--session")
            and OC_ID.fullmatch(args[1])
        ):
            return args, args[1]
        if (
            len(args) == 1
            and args[0].startswith("--session=")
            and OC_ID.fullmatch(args[0][10:])
        ):
            return args, args[0][10:]
    if app == "agy":
        if not args or args in (["-c"], ["--continue"]):
            return args, ""
        if len(args) == 2 and args[0] in (
            "-i",
            "--prompt-interactive",
            "-r",
            "--resume",
            "--conversation",
        ):
            return args, ""
    if app == "codex":
        if (
            not args
            or args[0] in ("resume", "fork", "--no-daemon")
            or (len(args) == 1 and " " in args[0] and not args[0].startswith("-"))
        ):
            if not any(
                s.split("=")[0] in ("--remote", "--cloud", "--help", "-h") for s in args
            ):
                return (args if "--no-daemon" in args else ["--no-daemon", *args]), ""
    return args, None


def launch(app, args):
    bindir = Path(__file__).resolve().parent / "bin"
    os.environ["PATH"] = os.pathsep.join(
        item for item in os.get_exec_path() if Path(item).resolve() != bindir
    )
    executable = shutil.which(app)
    if not executable:
        sys.exit(f"Cannot find {app} behind the Rex launcher")
    if (
        os.getenv("REX_BLOCK", "").startswith("block:")
        and os.getenv("OSC7577_TOKEN")
        and os.isatty(0)
        and os.isatty(1)
    ):
        adjusted, sid = plan(app, args)
        if sid is not None:
            try:
                subprocess.Popen(
                    [
                        sys.executable,
                        "-I",
                        __file__,
                        "watch",
                        app,
                        str(os.getpid()),
                        sid,
                    ],
                    stdin=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                args = adjusted
            except OSError:
                pass
    os.execv(executable, [executable, *args])


if __name__ == "__main__":
    if sys.argv[1] == "watch":
        watch(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    elif sys.argv[1] in FLAGS:
        launch(sys.argv[1], sys.argv[2:])
