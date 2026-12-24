"""Exercise the installed launchers in PTYs, without paid agents or a Rex server."""

import base64
import hashlib
import json
import os
import pty
import re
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
#include <sqlite3.h>
#include <sys/wait.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    if (open(getenv("FIXTURE"), O_RDONLY) < 0) return 2;
    for (int i=1;i<argc;i++) puts(argv[i]);
    // The agent must never inherit an unreaped monitor or lose it to Ctrl-C.
    if (waitpid(-1, NULL, WNOHANG) != -1 || errno != ECHILD) return 3;
    signal(SIGINT, SIG_IGN);
    kill(0, SIGINT);
    if (argc==3) {
        sqlite3 *db;
        if (sqlite3_open("fixture.db", &db)) return 4;
        char *sql=sqlite3_mprintf(
          "CREATE TABLE session_v2(id,directory,parent_id,time_archived,time_created,time_viewed,time_updated);"
          "INSERT INTO session_v2 VALUES(%Q,%Q,NULL,NULL,9999999999999,NULL,NULL);",argv[2],getenv("HOME"));
        if (sqlite3_exec(db,sql,NULL,NULL,NULL)) return 5;
        sqlite3_free(sql);
        sqlite3_close(db);
    }
    sleep(5);
    return 0;
}
""")
        subprocess.run(
            ["/usr/bin/cc", str(source), "-lsqlite3", "-o", str(self.home / "stub")],
            check=True,
        )
        os.environ.update(
            PATH=f"{bindir}:{self.home}:/usr/bin:/bin",
            REX_BLOCK="block:fixture",
            OSC7577_TOKEN="fixture",
            OPENCODE_DB=str(self.home / "fixture.db"),
        )
        children = []
        for app in ["codex", "agy", "opencode"]:
            (self.home / app).symlink_to(self.home / "stub")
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
                args = [app]
                if app == "codex":
                    args.extend(
                        ["-c", 'shell_environment_policy.set.REX_BLOCK="block:fixture"']
                    )
                os.execv(str(bindir / app), args)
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
                if app == "codex":
                    self.assertEqual(
                        data.splitlines()[:3],
                        [
                            b"--no-daemon",
                            b"-c",
                            b'shell_environment_policy.set.REX_BLOCK="block:fixture"',
                        ],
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

    def test_non_session_leader_exit_releases_terminal(self):
        # A shell normally owns the terminal. No SIGHUP should be needed to
        # release the monitor's copy of the slave descriptor.
        import select

        self.configure()
        sid = str(uuid.uuid4())
        lock = self.home / ".gemini/antigravity-cli/presence" / (sid + ".lock")
        lock.parent.mkdir(parents=True)
        lock.touch()
        stub = self.home / "agy"
        stub.write_text('#!/bin/sh\nexec 8<"$LOCK"\nread answer\n')
        stub.chmod(0o700)
        env = dict(
            os.environ,
            PATH=f"{self.root}/bin:{self.home}:/bin:/usr/bin",
            REX_BLOCK="block:test",
            OSC7577_TOKEN="fixture",
            LOCK=str(lock),
        )
        master, slave = pty.openpty()
        try:
            with subprocess.Popen(
                ["agy"], stdin=slave, stdout=slave, stderr=subprocess.DEVNULL, env=env
            ) as child:
                os.close(slave)
                slave = None
                try:
                    self.assertTrue(select.select([master], [], [], 7)[0])
                    self.assertIn(b"7577;", os.read(master, 4096))
                finally:
                    os.write(master, b"done\n")
                    child.wait(timeout=3)
                # Drop the echoed line and wait for EOF, rather than sleeping 12s.
                for _ in range(3):
                    self.assertTrue(select.select([master], [], [], 1)[0])
                    try:
                        if not os.read(master, 4096):
                            break
                    except OSError as exc:
                        import errno

                        self.assertEqual(exc.errno, errno.EIO)
                        break
                else:
                    self.fail("terminal still open")
        finally:
            if slave is not None:
                os.close(slave)
            os.close(master)
