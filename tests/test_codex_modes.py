"""Exercise the user-facing installer, including migrations from pre-mode releases."""

from contextlib import redirect_stdout
import io
import json
import os
import sys
from unittest.mock import patch

import manage
import runtime
from test_resume import Sandbox


class CodexModes(Sandbox):
    def setUp(self):
        super().setUp()
        os.environ.update(
            PATH=f"{self.home}:/usr/bin:/bin",
            REX_BLOCK="block:fixture",
            OSC7577_TOKEN="fixture",
        )
        self.cli("codex", "")
        self.rules()

    def cli(self, name, output):
        binary = self.home / name
        binary.write_text("#!/bin/sh\necho '" + output + "'\n")
        binary.chmod(0o700)

    def rules(self, flags=None):
        rule = {"command": ["codex", "resume", {"match": "uuid"}]}
        if flags:
            rule["flags"] = flags
        self.cli("rex", json.dumps({"resume_rules": [{"rule": rule}]}))

    def command(self, *args):
        with (
            patch.object(sys, "argv", ["rex-agent-resume", *args]),
            redirect_stdout(io.StringIO()) as out,
        ):
            result = manage.main()
        return result, out.getvalue()

    def test_default_uses_codex_cli_without_writing_files(self):
        before = {p: p.read_bytes() for p in self.home.iterdir()}
        self.assertEqual(self.command("install")[0], 0)
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.iterdir()})
        rc, output = self.command("doctor")
        self.assertEqual(rc, 0)
        self.assertIn("native CLI", output)

    def test_existing_custom_launcher_is_not_claimed_as_native(self):
        custom = self.home / ".config/rex/bin/codex"
        custom.parent.mkdir(parents=True)
        custom.write_text("#!/bin/sh\n")
        custom.chmod(0o700)
        os.environ["PATH"] = f"{custom.parent}:{os.environ['PATH']}"
        with self.assertRaisesRegex(ValueError, "custom Rex launcher"):
            self.command("install", "--no-daemon")
        self.assertFalse(self.config.exists())

    def test_no_daemon_rule_only_and_reversible(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text("-- keep")
        self.command("install", "--no-daemon", "--dry-run")
        self.assertEqual(self.config.read_text(), "-- keep")
        self.command("install", "--no-daemon")
        self.command("install")
        self.assertFalse(self.login.exists())
        self.assertFalse((self.root / "bin").exists())
        self.assertFalse((self.root / "runtime.py").exists())
        self.assertEqual(self.config.read_text().count(manage.DAEMON_RULE), 1)
        self.assertNotEqual(self.command("doctor")[0], 0)
        self.rules({"--no-daemon": "keep"})
        self.assertEqual(self.command("doctor")[0], 0)
        self.command("uninstall")
        self.assertEqual(self.config.read_text(), "-- keep")
        self.assertFalse(self.root.exists())

    def test_mixed_install_wraps_only_agy(self):
        self.cli("agy", "")
        self.command("install")
        self.assertEqual([p.name for p in (self.root / "bin").iterdir()], ["agy"])
        self.assertNotIn("codex", self.config.read_text())
        self.command("uninstall")
        self.command("install", "--agents", "codex", "agy", "--codex-mode", "no-daemon")
        self.assertIn(manage.RULE, self.config.read_text())
        self.assertIn(manage.DAEMON_RULE, self.config.read_text())
        self.command("uninstall")
        self.assertFalse(self.config.exists())

    def test_legacy_wrapper_is_preserved_until_uninstall(self):
        self.command("install", "--codex-mode", "compat")
        manifest = self.root / "install.json"
        old = json.loads(manifest.read_text())
        del old["codex_mode"]
        manifest.write_text(json.dumps(old))
        self.command("install")
        self.assertEqual(json.loads(manifest.read_text())["codex_mode"], "compat")
        with self.assertRaisesRegex(ValueError, "Uninstall"):
            self.command("install", "--codex-mode", "native")
        self.assertTrue((self.root / "bin/codex").is_file())
        self.command("uninstall")
        self.command("install", "--codex-mode", "native")
        self.assertFalse(self.root.exists())

    def test_missing_rule_or_existing_policy_does_not_get_overwritten(self):
        self.cli("rex", '{"resume_rules":[]}')
        with self.assertRaisesRegex(ValueError, "built-in"):
            self.command("install")
        self.rules({"--no-daemon": "drop"})
        with self.assertRaisesRegex(ValueError, "customization"):
            self.command("install", "--no-daemon")
        self.assertFalse(self.config.exists())
        self.assertFalse(self.root.exists())


class ConfigOverrides(Sandbox):
    def test_overrides_preserve_values_and_order(self):
        override = 'shell_environment_policy.set.REX_BLOCK="block:fixture"'
        for args in [
            ["-c", override],
            ["--config", override, "resume", "--last"],
            ["--config=" + override, "fork"],
            ["-c=" + override, "start a review"],
            ["-c" + override],
            ["-c", override, "--no-daemon", "-c", 'model="example"'],
            ["--no-daemon", "--config", "value=with spaces=here"],
        ]:
            with self.subTest(args=args):
                want = args if "--no-daemon" in args else ["--no-daemon", *args]
                self.assertEqual(runtime.plan("codex", args), (want, ""))

    def test_overrides_do_not_opt_in_unrelated_commands(self):
        for args in [
            ["-c"],
            ["--config="],
            ["-c", "no-value"],
            ["-c", "--remote=test"],
            ["-c", "x=y", "exec", "say hello"],
            ["--config=x=y", "login"],
            ["-c", "x=y", "--remote", "unix://"],
            ["--no-daemon", "-c", "x=y", "--help"],
        ]:
            with self.subTest(args=args):
                self.assertEqual(runtime.plan("codex", args), (args, None))
