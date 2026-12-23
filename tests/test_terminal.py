"""Exercise the installed launchers in PTYs, without paid agents or a Rex server."""

import base64
import hashlib
import json
import os
import pty
import re
import shutil
import subprocess
import sys
import unittest
import uuid

from test_resume import Sandbox


@unittest.skipUnless(sys.platform == "darwin", "macOS command names and lsof")
class Terminal(Sandbox):
    def test_redirected_invocations_keep_arguments(self):
        self.configure()
        for app in ("agy", "opencode", "codex"):
            fake = self.home / app
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            fake.chmod(0o700)
            args = ["a quoted prompt", "$(echo hello)", "--"]
            env = dict(
                os.environ,
                PATH=f"{self.root}/bin:{self.home}:/usr/bin:/bin",
                REX_BLOCK="block:test",
                OSC7577_TOKEN="fixture",
            )
            output = subprocess.check_output([app, *args], env=env, text=True)
            self.assertEqual(output.splitlines(), args)

    def test_three_agents_share_one_directory(self):
        self.configure()
        os.environ["TMPDIR"] = str(self.home)
        bindir = self.root / "bin"
        source = self.home / "stub.c"
        source.write_text("""
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    if (open(getenv("FIXTURE"), O_RDONLY) < 0) return 2;
    for (int i=1;i<argc;i++) puts(argv[i]);
    sleep(6);
    return 0;
}
""")
        subprocess.run(
            ["/usr/bin/cc", str(source), "-o", str(self.home / "stub")], check=True
        )
        os.environ.update(
            PATH=f"{bindir}:{self.home}:/usr/bin:/bin",
            REX_BLOCK="block:fixture",
            OSC7577_TOKEN="fixture",
        )
        children = []
        for app in ["codex", "agy", "opencode"]:
            shutil.copy(self.home / "stub", self.home / app)
            sid = str(uuid.uuid4())
            file = (
                self.home / ".codex/sessions" / f"rollout-{sid}.jsonl"
                if app == "codex"
                else self.home / ".gemini/antigravity-cli/presence" / (sid + ".lock")
            )
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(
                json.dumps(
                    {"type": "session_meta", "payload": {"id": sid, "source": "cli"}}
                )
            )
            os.environ["FIXTURE"] = str(file)
            pid, fd = pty.fork()
            if not pid:
                os.chdir(self.home)
                os.execv(str(bindir / app), [app])
            children.append((app, pid, fd, sid))
        for app, pid, fd, sid in children:
            with self.subTest(app=app):
                data = b""
                try:
                    while True:
                        buf = os.read(fd, 4096)
                        if not buf:
                            break
                        data += buf
                except OSError:
                    pass
                finally:
                    os.close(fd)
                    _, code = os.waitpid(pid, 0)
                self.assertEqual(code, 0)
                match = re.search(rb"\x1b\]7577;(.+?):mac=([0-9a-f]{64})\x1b\\", data)
                self.assertIsNotNone(match, data)
                body, mac = match.groups()
                self.assertTrue(body.startswith(f"pid={pid}:".encode()))
                self.assertEqual(
                    hashlib.sha256(body + b":fixture").hexdigest().encode(), mac
                )
                if app == "opencode":
                    sid = data.splitlines()[1].decode()
                    self.assertRegex(sid, r"^ses_[A-Za-z0-9]{26}$")
                flags = {
                    "codex": "resume",
                    "agy": "--conversation",
                    "opencode": "--session",
                }
                args = [
                    base64.b64decode(x).decode()
                    for x in body.split(b"argv=")[1].split(b",")
                ]
                self.assertEqual(args, [app, flags[app], sid])
