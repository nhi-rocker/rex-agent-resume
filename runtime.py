"""Rex launch shim. Executed with isolated Python, never sourced by a shell."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import sqlite3
from contextlib import closing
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
    sessions = (Path(os.getenv("CODEX_HOME") or home / ".codex") / "sessions").resolve()
    presence = (home / ".gemini/antigravity-cli/presence").resolve()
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
        ["/usr/sbin/lsof", "-nP", "-p", str(pid), "-Fn0"],
        timeout=4,
    )
    return discover(
        app,
        (Path(os.fsdecode(f[1:])) for f in files.split(b"\0") if f.startswith(b"n/")),
    )


def confirmed_opencode(sid, started):
    """Require the exact requested root session to be active in this project since launch."""
    data = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    db = Path(os.getenv("OPENCODE_DB") or data / "opencode/opencode.db")
    if not db.is_file():
        return False
    try:
        with closing(
            sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2)
        ) as conn:
            row = conn.execute(
                """SELECT directory FROM session_v2
                WHERE id=? AND parent_id IS NULL AND time_archived IS NULL
                AND (time_created>=? OR time_viewed>=?)""",
                (sid, started, started),
            ).fetchone()
        return bool(row and Path(row[0]).resolve() == Path.cwd())
    except (sqlite3.Error, OSError, RuntimeError, TypeError):
        return False


def watch(events, app, pid, sid, started):
    last = None
    token = os.environ.pop("OSC7577_TOKEN")
    while not events.control(None, 1, 12 if last else 2):
        try:
            if sid:
                if not confirmed_opencode(sid, started):
                    continue
                found = sid
            else:
                found = current(app, pid)
        except subprocess.SubprocessError:
            continue
        # Discovery can outlive the process. Never reuse its numeric PID after exit.
        if events.control(None, 1, 0):
            return
        if found and found != last:
            os.write(1, packet(app, pid, found, token))
            last = found
        if sid:
            return


def detach(app, pid, sid):
    # The launcher waits for the intermediate process, so its PID is stable
    # until the grandchild has installed the exit filter. No agent owns a helper.
    read_fd, write_fd = os.pipe()
    if os.fork():
        os.close(write_fd)
        ready = os.read(read_fd, 1)
        os.close(read_fd)
        return 0 if ready == b"1" else 1
    os.close(read_fd)
    with closing(select.kqueue()) as events:
        event = select.kevent(
            pid,
            filter=select.KQ_FILTER_PROC,
            flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
            fflags=select.KQ_NOTE_EXIT,
        )
        events.control([event], 0, 0)
        started = time.time_ns() // 1_000_000
        os.write(write_fd, b"1")
        os.close(write_fd)
        watch(events, app, pid, sid, started)
    return 0


def new_id():
    # OpenCode v2 uses a descending timestamp and a 14-character random suffix.
    stamp = ~((time.time_ns() // 1_000_000 << 12) | 1) & 0xFFFFFFFFFFFF
    suffix = "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(14)
    )
    return f"ses_{stamp:012x}{suffix}"


def codex_command(args):
    """Look past leading overrides for routing only. Never rebuild or save their values."""
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--no-daemon":
            i += 1
            continue
        if arg in ("-c", "--config"):
            i += 1
            if i == len(args):
                return None
            value = args[i]
        elif arg.startswith("--config="):
            value = arg[len("--config=") :]
        elif arg.startswith("-c"):
            value = arg[2:].removeprefix("=")
        else:
            break
        key, separator, _ = value.partition("=")
        if not separator or not key.strip() or key.startswith("-"):
            return None
        i += 1
    return args[i:]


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
        flags = ("-i", "--prompt-interactive", "-r", "--resume", "--conversation")
        if len(args) == 2 and args[0] in flags:
            return args, ""
        if len(args) == 1:
            flag, _, value = args[0].partition("=")
            if flag in flags and value:
                return args, ""
    if app == "codex":
        rest = codex_command(args)
        if rest is None:
            return args, None
        if (
            not rest
            or rest[0] in ("resume", "fork")
            or (len(rest) == 1 and " " in rest[0] and not rest[0].startswith("-"))
        ):
            if not any(
                s.split("=")[0] in ("--remote", "--cloud", "--help", "-h") for s in rest
            ):
                return (args if "--no-daemon" in args else ["--no-daemon", *args]), ""
    return args, None


def launch(app, args):
    bindir = Path(__file__).resolve().parent / "bin"
    os.environ["PATH"] = os.pathsep.join(
        item for item in os.get_exec_path() if os.path.realpath(item) != str(bindir)
    )
    executable = shutil.which(app)
    if not executable:
        sys.exit(f"Cannot find {app} behind the Rex launcher")
    if (
        os.getenv("REX_BLOCK", "").startswith("block:")
        and os.getenv("OSC7577_TOKEN")
        and not os.getenv("TMUX")
        and not os.getenv("STY")
        and os.isatty(0)
        and os.isatty(1)
    ):
        adjusted, sid = plan(app, args)
        if sid is not None:
            try:
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        __file__,
                        "watch",
                        app,
                        str(os.getpid()),
                        sid,
                    ],
                    start_new_session=True,
                    check=True,
                    timeout=5,
                    stdin=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                args = adjusted
            except (OSError, subprocess.SubprocessError):
                pass
    os.execv(executable, [executable, *args])


if __name__ == "__main__":
    if sys.argv[1] == "watch":
        sys.exit(detach(sys.argv[2], int(sys.argv[3]), sys.argv[4]))
    elif sys.argv[1] in FLAGS:
        launch(sys.argv[1], sys.argv[2:])
