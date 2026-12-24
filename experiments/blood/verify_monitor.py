"""Real PTYs and macOS FDs, fake agy. No Rex server or account required."""

import errno
import hashlib
import os
from pathlib import Path
import pty
import re
import secrets
import select
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests/reference"))
import runtime  # noqa: E402

STUB = """#!/bin/sh
cd "$HOME/.gemini/antigravity-cli/presence" || exit 1
echo "agent $$"
while read -r command id; do
    case "$command" in
        set) exec 8<"$id.lock" ;;
        second) exec 9<"$id.lock" ;;
        drop) exec 9<&- ;;
        exit) exit 0 ;;
        *) exit 1 ;;
    esac
done
"""


class Pane:
    def __init__(self, home, flags=()):
        self.token = secrets.token_hex(16)
        self.master, slave = pty.openpty()
        try:
            self.proc = subprocess.Popen(
                [HERE / "agy-blood", *flags],
                cwd=home,
                env={
                    "HOME": str(home),
                    "PATH": f"{home}:/usr/bin:/bin",
                    "REX_BLOCK": "block:" + str(uuid.uuid4()),
                    "OSC7577_TOKEN": self.token,
                },
                stdin=slave,
                stdout=slave,
                stderr=slave,
            )
        finally:
            os.close(slave)
        self.pending = b""

    def command(self, text):
        os.write(self.master, (text + "\n").encode())

    def read_until(self, delimiter, timeout=4):
        end = time.monotonic() + timeout
        while delimiter not in self.pending:
            if not select.select([self.master], [], [], max(0, end - time.monotonic()))[
                0
            ]:
                raise AssertionError("timed out waiting for the agent or report")
            piece = os.read(self.master, 4096)
            if not piece:
                raise AssertionError("unexpected EOF")
            self.pending += piece
        data, _, self.pending = self.pending.partition(delimiter)
        return data + delimiter

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=3)
        os.close(self.master)


class Monitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fake agent ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        locks = self.home / ".gemini/antigravity-cli/presence"
        locks.mkdir(parents=True)
        self.ids = [str(uuid.uuid4()) for _ in range(3)]
        for sid in self.ids:
            (locks / (sid + ".lock")).touch()
        stub = self.home / "agy"
        stub.write_text(STUB)
        stub.chmod(0o700)

    def pane(self, *flags):
        p = Pane(self.home, flags)
        self.addCleanup(p.close)
        self.assertEqual(p.read_until(b"\n").strip(), f"agent {p.proc.pid}".encode())
        return p

    def expect(self, p, sid):
        data = p.read_until(b"\033\\")
        start = data.index(b"\033]7577;")
        frame = data[start:]
        timestamp = int(re.search(rb":time=(\d+):", frame)[1])
        self.assertLess(abs(time.time() - timestamp), 5)
        if not sid:
            body = f"pid={p.proc.pid}:time={timestamp}:clear=1"
            digest = hashlib.sha256((body + ":" + p.token).encode()).hexdigest()
            self.assertEqual(frame, f"\033]7577;{body}:mac={digest}\033\\".encode())
            return
        with patch.object(runtime.time, "time", return_value=timestamp):
            self.assertEqual(frame, runtime.packet("agy", p.proc.pid, sid, p.token))

    def quiet(self, p, seconds=1.25):
        deadline = time.monotonic() + seconds
        while select.select([p.master], [], [], max(0, deadline - time.monotonic()))[0]:
            chunk = os.read(p.master, 4096)
            if not chunk:
                break
            p.pending += chunk
        self.assertNotIn(b"\033]7577;", p.pending)
        p.pending = b""

    def test_same_folder_distinct_panes_switch_and_exit(self):
        a, b, c = self.ids
        first = self.pane()
        second = self.pane("--conversation", b)
        first.command("set " + a)
        second.command("set " + b)
        self.expect(first, a)
        self.expect(second, b)
        self.quiet(first)
        first.command("second " + c)
        self.expect(first, None)
        first.command("drop")
        self.expect(first, a)
        first.command("set " + c)
        self.expect(first, c)
        self.quiet(second, 0.1)
        first.command("exit")
        self.assertEqual(first.proc.wait(timeout=2), 0)
        # An orphan holding stdout open would delay EOF on this non-leader PTY.
        while select.select([first.master], [], [], 0.7)[0]:
            try:
                if not os.read(first.master, 4096):
                    return
            except OSError as exc:
                self.assertEqual(exc.errno, errno.EIO)
                return
        self.fail("monitor kept the terminal open after agent exit")

    def test_headless_command_stays_quiet(self):
        p = self.pane("--print", "fixture")
        p.command("set " + self.ids[0])
        self.quiet(p)


if __name__ == "__main__":
    unittest.main()
