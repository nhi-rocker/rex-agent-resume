"""Regressions for installation, discovery and process ownership."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import uuid
from contextlib import closing
from unittest.mock import patch

from reference import manage
from reference import runtime
from test_resume import Sandbox, SOURCE
import pty


class Configuration(Sandbox):
    def test_removal_preserves_appended_shell_and_lua_statements(self):
        self.config.parent.mkdir(parents=True)
        for path in (self.login, self.config):
            path.write_bytes(b"first")
        self.configure()
        for path in (self.login, self.config):
            with path.open("ab") as stream:
                stream.write(b"second\n")
        self.configure(remove=True)
        for path in (self.login, self.config):
            self.assertEqual(path.read_bytes(), b"first\nsecond\n")

    def test_upgrades_old_body_but_refuses_user_edits(self):
        self.configure()
        path = self.root / "install.json"
        data = json.loads(path.read_text())
        block = data["sections"][str(self.login)]
        block["body"] = block["body"].replace(manage.SHELL, "# old version")
        self.login.write_text(block["body"])
        path.write_text(json.dumps(data))
        self.assertTrue(self.login.read_bytes().startswith(b"# >>>"))
        self.configure()
        self.assertIn(manage.SHELL, self.login.read_text())
        self.login.write_text(
            self.login.read_text().replace(manage.SHELL, "user edits")
        )
        with self.assertRaises(ValueError):
            self.configure(remove=True)

    def test_manifest_without_sections(self):
        self.configure()
        manifest = self.root / "install.json"
        record = json.loads(manifest.read_text())
        del record["sections"]
        manifest.write_text(json.dumps(record))
        self.login.write_bytes(b"first\n" + self.login.read_bytes() + b"second\n")
        self.configure()
        self.configure(remove=True)
        self.assertEqual(self.login.read_bytes(), b"first\nsecond\n")

    def test_recover_empty_bin_from_old_failed_install(self):
        directory = self.root / "bin"
        directory.mkdir(parents=True)
        user_file = directory / "custom"
        user_file.touch()
        with self.assertRaises(ValueError):
            self.configure()
        user_file.unlink()
        self.configure()
        self.assertTrue((directory / "agy").is_file())

    def test_installation_directory_modes(self):
        self.configure()
        for d in (self.root, self.root / "bin"):
            self.assertEqual(d.stat().st_mode & 0o777, 0o700)

    def test_symlinked_management_cli(self):
        link = self.home / "cli"
        link.symlink_to(SOURCE / "rex-agent-resume")
        subprocess.run([link, "--help"], stdout=subprocess.DEVNULL, check=True)

    def test_doctor_checks_real_binary_and_pane(self):
        self.configure(apps=["agy"])
        os.environ.update(
            PATH=f"{self.root}/bin:{self.home}:/bin:/usr/bin",
            REX_BLOCK="block:demo",
            OSC7577_TOKEN="fixture",
        )

        def executable(name):
            p = self.home / name
            p.write_text("#!/bin/sh\nexit 0\n")
            p.chmod(0o700)

        executable("rex")
        rule = {"rule": {"command": ["agy", "--conversation", {"match": "uuid"}]}}
        (self.home / "rex").write_text(
            "#!/bin/sh\necho '" + json.dumps({"resume_rules": [rule]}) + "'\n"
        )
        self.assertNotEqual(self.command("doctor", check=False)[0], 0)
        executable("agy")
        _, output = self.command("doctor", "--verbose")
        os.environ["REX_BLOCK"] = "bogus"
        self.assertNotEqual(self.command("doctor", check=False)[0], 0)
        self.assertIn("script launcher", output)
        self.assertNotIn("fixture", output)

    def test_custom_launcher_summary_checks_each_rule(self):
        directory = self.home / ".config/rex/bin"
        directory.mkdir(parents=True)
        os.environ.update(
            PATH=f"{directory}:{self.home}:/bin:/usr/bin",
            REX_BLOCK="block:demo",
            OSC7577_TOKEN="private-token",
        )
        for f in [directory / "agy", self.home / "agy", self.home / "rex"]:
            f.write_text("#!/bin/sh\n")
            f.chmod(0o700)
        for command, rc in [
            (["agy", "--conversation", {"match": "uuid"}], 0),
            (["agy", "--wrong", {"match": "uuid"}], 1),
        ]:
            rules = {"resume_rules": [{"rule": {"command": command}}]}
            (self.home / "rex").write_text(
                "#!/bin/sh\necho '" + json.dumps(rules) + "'\n"
            )
            result, summary = self.command("doctor", check=False)
            self.assertEqual(result, rc, summary)
            self.assertIn("Custom launchers", summary)
            self.assertIn("rule missing" if rc else "rule configured", summary)
            for hidden in (
                "private-token",
                str(self.home),
                "resume_rules",
                "No installation found",
            ):
                self.assertNotIn(hidden, summary)

    def test_doctor_terminal_colors_and_plain_output(self):
        def capture():
            master, slave = pty.openpty()
            try:
                result = subprocess.run(
                    [SOURCE / "rex-agent-resume", "doctor"], stdout=slave, timeout=5
                )
                self.assertEqual(result.returncode, 1)
                return os.read(master, 4096).decode()
            finally:
                os.close(slave)
                os.close(master)

        os.environ.update(REX_BLOCK="block:test", TERM="xterm-256color")
        styled = capture()
        self.assertIn("\x1b[32m✓", styled)
        self.assertIn("\x1b[31m✗", styled)
        self.assertIn("Needs attention", styled)
        with patch.dict(os.environ, NO_COLOR="1"):
            plain = capture()
        self.assertIn("✓ Rex pane", plain)
        self.assertNotIn("\x1b", plain)
        self.assertTrue(self.command("doctor", check=False)[1].isascii())


class Discovery(Sandbox):
    def test_aliased_directories(self):
        target = self.home / "data"
        target.mkdir()
        sid = str(uuid.uuid4())
        for name in [".codex/sessions", ".gemini/antigravity-cli/presence"]:
            link = self.home / name
            link.parent.mkdir(parents=True)
            link.symlink_to(target)
        rollout = target / f"rollout-{sid}.jsonl"
        rollout.write_text(
            json.dumps(
                {"type": "session_meta", "payload": {"source": "cli", "id": sid}}
            )
        )
        self.assertEqual(runtime.discover("codex", [rollout]), sid)
        self.assertEqual(runtime.discover("agy", [target / (sid + ".lock")]), sid)

    def test_command_forms(self):
        for arg in [
            "-i=hello",
            "--conversation=id",
            "--resume=id",
            "--prompt-interactive=hello",
            "-r=id",
        ]:
            self.assertEqual(self.plan("agy", [arg]), ([arg], ""))
        for cmd in ["exec", "mcp", "login"]:
            args = ["--no-daemon", cmd, "hello"]
            self.assertEqual(self.plan("codex", args), (args, None))

    def test_broken_path_and_nested_multiplexers_pass_through(self):
        loop = self.home / "loop"
        loop.symlink_to(loop)
        self.configure(apps=["codex"])
        binary = self.home / "codex"
        binary.write_text('#!/bin/sh\necho "argcount=$#"\n')
        binary.chmod(0o700)
        os.environ.update(
            PATH=f"{self.root}/bin:{loop}:{self.home}",
            REX_BLOCK="block:test",
            OSC7577_TOKEN="fixture",
        )
        for var in ("TMUX", "STY"):
            with patch.dict(os.environ, {var: "nested"}):
                master, slave = pty.openpty()
                try:
                    subprocess.run(
                        [self.root / "bin/codex"],
                        stdin=slave,
                        stdout=slave,
                        check=True,
                        timeout=5,
                    )
                    self.assertEqual(os.read(master, 4096).strip(), b"argcount=0")
                finally:
                    os.close(master)
                    os.close(slave)

    def test_opencode_needs_observed_session_in_project(self):
        path = self.home / "db"
        os.environ["OPENCODE_DB"] = str(path)
        sid = "ses_example"
        self.assertFalse(runtime.confirmed_opencode(sid, 100))
        self.assertFalse(path.exists())
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute(
                "CREATE TABLE session_v2(id,directory,parent_id,time_archived,time_created,time_viewed,time_updated)"
            )
            db.execute(
                "INSERT INTO session_v2 VALUES(?,?,NULL,NULL,10,NULL,150)",
                (sid, str(Path.cwd())),
            )
            self.assertFalse(runtime.confirmed_opencode(sid, 100))
            db.execute("UPDATE session_v2 SET time_viewed=110")
            self.assertFalse(runtime.confirmed_opencode("ses_other", 100))
            self.assertTrue(runtime.confirmed_opencode(sid, 100))
            db.execute("UPDATE session_v2 SET directory='/'")
            self.assertFalse(runtime.confirmed_opencode(sid, 100))


class RuleAlternatives(Sandbox):
    def test_alternatives_must_include_the_actual_reported_word(self):
        for app, flag, short, kind in [
            ("agy", "--conversation", "--resume", "uuid"),
            ("opencode", "--session", "-s", "id"),
            ("claude", "--resume", "-r", "uuid"),
            ("fx", "--resume", "-r", "under"),
            ("pi", "--session", "--resume", "uuid"),
            ("codex", "resume", "exec", "uuid"),
        ]:
            with self.subTest(app=app):
                matcher = {"match": kind}
                expected = [app, flag, matcher]
                self.assertTrue(
                    manage.accepts_command([app, [short, flag], matcher], expected)
                )
                self.assertFalse(
                    manage.accepts_command([app, short, matcher], expected)
                )
                self.assertFalse(
                    manage.accepts_command(
                        [app, [short, flag], {"match": "any"}], expected
                    )
                )
                self.assertFalse(manage.accepts_command([app, [short, flag]], expected))

    def test_doctor_recognizes_external_rules_without_claiming_a_launcher(self):
        os.environ.update(
            PATH=f"{self.home}:/bin:/usr/bin",
            REX_BLOCK="block:example",
            OSC7577_TOKEN="fixture",
        )
        rules = []
        for name, flags, kind in [
            ("agy", ["--resume", "--conversation", "-r"], "uuid"),
            ("opencode", ["--session", "-s"], "id"),
            ("claude", ["--resume", "-r"], "uuid"),
        ]:
            (self.home / name).touch(mode=0o700)
            rules.append({"rule": {"command": [name, flags, {"match": kind}]}})
        rex = self.home / "rex"
        rex.write_text(
            "#!/bin/sh\necho '" + json.dumps({"resume_rules": rules}) + "'\n"
        )
        rex.chmod(0o700)
        _, output = self.command("doctor")
        self.assertEqual(output.count("compatible rule"), 3)
        self.assertNotIn("launcher active", output)
        self.assertFalse(self.root.exists())
