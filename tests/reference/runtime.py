"""Frozen Python reference for benchmarks and cross-language parity tests only."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
import subprocess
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
