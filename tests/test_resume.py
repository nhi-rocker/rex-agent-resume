import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uuid

from reference import manage
from reference import runtime


SOURCE = Path(__file__).resolve().parents[1]


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="rex test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "TMPDIR": str(self.home),
                "PATH": "/usr/bin:/bin:/usr/sbin",
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)
        self.root, self.login, self.config = manage.paths()

    def command(self, *args, check=True):
        result = subprocess.run(
            [SOURCE / "rex-agent-resume", *args],
            text=True,
            capture_output=True,
            timeout=15,
        )
        if check and result.returncode:
            raise ValueError(result.stdout + result.stderr)
        return result.returncode, result.stdout + result.stderr

    def plan(self, app, args):
        result = self.command("__plan", app, *args)[1].strip()
        if not result:
            return args, None
        if app == "opencode":
            return args or ["--session", result], result
        return (["--no-daemon", *args] if result == "no-daemon" else args), ""

    def configure(self, remove=False, apps=manage.APPS, dry=False):
        args = ["uninstall"] if remove else ["install", "--agents", *apps]
        if not remove and "codex" in apps:
            args.extend(["--codex-mode", "compat"])
        if dry:
            args.append("--dry-run")
        return self.command(*args)


class Install(Sandbox):
    def test_preview_makes_no_changes(self):
        self.configure(dry=True)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_preserves_user_configuration_across_repeated_install(self):
        self.login.write_bytes(b"# user config without newline")
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(b"-- existing\n")
        self.configure()
        self.configure()
        self.assertEqual(self.login.read_bytes().count(manage.SHELL.encode()), 1)
        with self.config.open("ab") as f:
            f.write(b"-- later edit\n")
        self.configure(remove=True)
        self.configure(remove=True)
        self.assertEqual(self.login.read_bytes(), b"# user config without newline")
        self.assertEqual(self.config.read_bytes(), b"-- existing\n-- later edit\n")
        self.assertFalse(self.root.exists())

    def test_collision_leaves_shell_untouched(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text(manage.RULE)
        with self.assertRaises(ValueError):
            self.configure()
        self.assertFalse(self.login.exists())
        self.assertFalse(self.root.exists())

    def test_custom_locations_and_modes(self):
        os.environ["ZDOTDIR"] = str(self.home / "zsh")
        os.environ["REX_CONFIG"] = str(self.home / "custom.lua")
        _, login, config = manage.paths()
        config.touch(mode=0o600)
        self.configure()
        self.assertIn(manage.SHELL, login.read_text())
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.configure(remove=True)
        self.assertFalse(login.exists())
        self.assertEqual(config.read_bytes(), b"")

    def test_do_not_install_on_top_of_existing_launchers(self):
        self.login.write_text('path=("$HOME/.config/rex/bin" $path)')
        with self.assertRaises(ValueError):
            self.configure()
        self.assertFalse(self.root.exists())

    def test_refuse_symlink(self):
        self.login.symlink_to(self.home / "missing")
        with self.assertRaises(ValueError):
            self.configure()

    def test_refuse_local_edits(self):
        self.configure()
        (self.root / "bin/agy").write_text("user changes")
        with self.assertRaises(ValueError):
            self.configure(remove=True)
        self.assertTrue(self.login.exists())

    def test_rollback_on_write_error(self):
        # The target itself fits NAME_MAX, but its adjacent atomic temp file cannot.
        os.environ["REX_CONFIG"] = str(self.home / ("x" * 254))
        with self.assertRaises(ValueError):
            self.configure()
        del os.environ["REX_CONFIG"]
        self.assertFalse(self.login.exists())
        self.assertFalse((self.root / "bin/agy").exists())
        self.assertFalse(self.root.exists())
        self.configure()
        self.assertTrue((self.root / "bin/agy").exists())

    def test_status_does_not_print_argument_values(self):
        raw = json.dumps(
            {
                "records": [
                    {
                        "program": "agy",
                        "chosen": True,
                        "trusted": True,
                        "command": ["agy", "private"],
                    }
                ]
            }
        )
        rex = self.home / "rex"
        rex.write_text("#!/bin/sh\necho '" + raw + "'\n")
        rex.chmod(0o700)
        os.environ["PATH"] = str(self.home) + ":" + os.environ["PATH"]
        _, out = self.command("status", "test")
        self.assertIn("Selected by Rex: agy", out)
        self.assertNotIn("private", out)


class Runtime(Sandbox):
    def test_exact_wire_format(self):
        sid = str(uuid.uuid4())
        with patch.object(runtime.time, "time", return_value=1700000000):
            packet = runtime.packet("agy", 42, sid, "fixture")
        args = b",".join(
            base64.b64encode(x) for x in [b"agy", b"--conversation", sid.encode()]
        )
        body = b"pid=42:time=1700000000:argv=" + args
        digest = hashlib.sha256(body + b":fixture").hexdigest().encode()
        self.assertEqual(packet, b"\x1b]7577;" + body + b":mac=" + digest + b"\x1b\\")
        with self.assertRaises(ValueError):
            runtime.packet("agy", 42, sid + "\n", "fixture")

    def test_codex_ignores_helpers_and_ambiguous_roots(self):
        directory = self.home / ".codex/sessions"
        directory.mkdir(parents=True)

        def rollout(source):
            sid = str(uuid.uuid4())
            p = directory / f"rollout-{sid}.jsonl"
            p.write_text(
                json.dumps(
                    {"type": "session_meta", "payload": {"source": source, "id": sid}}
                )
                + "\n"
            )
            return sid

        sid = rollout("cli")
        rollout({"subagent": {"other": "guardian"}})
        self.assertEqual(runtime.discover("codex", directory.iterdir()), sid)
        rollout("cli")
        self.assertIsNone(runtime.discover("codex", directory.iterdir()))

    def test_agy_requires_exact_presence_directory(self):
        sid = str(uuid.uuid4())
        lock = self.home / ".gemini/antigravity-cli/presence" / (sid + ".lock")
        self.assertEqual(runtime.discover("agy", [lock]), sid)
        self.assertIsNone(runtime.discover("agy", [self.home / lock.name]))

    def test_command_routing(self):
        for app, args in [
            ("codex", ["exec", "hello"]),
            ("agy", ["--print", "hi"]),
            ("opencode", ["run", "--session", "ses_abc"]),
            ("opencode", ["--continue"]),
        ]:
            self.assertEqual(self.plan(app, args), (args, None))
        self.assertEqual(self.plan("codex", []), (["--no-daemon"], ""))
        args, sid = self.plan("opencode", [])
        self.assertEqual(args, ["--session", sid])
        self.assertEqual(self.plan("opencode", args), (args, sid))
        self.assertNotEqual(sid, self.plan("opencode", [])[1])
