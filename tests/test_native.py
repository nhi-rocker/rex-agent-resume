import io
import os
import json
import sys
from contextlib import redirect_stdout
from unittest.mock import patch

import manage
from test_resume import Sandbox


class Native(Sandbox):
    def setUp(self):
        super().setUp()
        os.environ.update(
            PATH=f"{self.home}:/bin:/usr/bin",
            REX_BLOCK="block:test",
            OSC7577_TOKEN="fixture",
        )
        self.fx_rule = [
            "fx",
            "--resume",
            {"match": "under", "dir": str(self.home / ".fx/sessions/v2")},
        ]
        self.pi_rule = ["pi", "--session", {"match": "uuid"}]
        self.cli("pi", "1.6.2")
        self.cli("fx", "")
        self.rules(self.fx_rule, self.pi_rule)

    def cli(self, name, output):
        path = self.home / name
        path.write_text("#!/bin/sh\necho '" + output + "'\n")
        path.chmod(0o700)

    def rules(self, *commands):
        self.cli(
            "rex",
            json.dumps({"resume_rules": [{"rule": {"command": c}} for c in commands]}),
        )

    def install(self, *apps):
        with (
            patch.object(
                sys, "argv", ["rex-agent-resume", "install", "--agents", *apps]
            ),
            redirect_stdout(io.StringIO()),
        ):
            return manage.main()

    def test_native_only_leaves_files_untouched(self):
        self.assertEqual(self.install("fx", "pi"), 0)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.config.exists())
        self.assertFalse(self.login.exists())

    def test_mixed_native_install_does_not_wrap_codex(self):
        self.cli("codex", "")
        self.rules(self.fx_rule, self.pi_rule, manage.CODEX_COMMAND)
        self.install("codex", "fx", "pi")
        self.assertFalse(self.root.exists())
        self.assertFalse(self.config.exists())

    def test_pi_version_boundary(self):
        for version in ("1.6.1", "unknown"):
            self.cli("pi", version)
            with self.assertRaises(ValueError):
                self.install("agy", "pi")
            self.assertFalse(self.root.exists())
        self.cli("pi", "v1.10.0")
        self.assertEqual(self.install("pi"), 0)

    def test_pi_needs_uuid_rule(self):
        self.rules(["pi", "--session", {"match": "id"}])
        with self.assertRaisesRegex(ValueError, "Pi rule"):
            self.install("pi")

    def test_fx_checks_session_directory_and_executable(self):
        self.rules(["fx", "--resume", {"match": "under", "dir": str(self.home)}])
        with self.assertRaisesRegex(ValueError, "fx.lua"):
            self.install("fx")
        self.rules([str(self.home / "fx"), *self.fx_rule[1:]])
        self.assertEqual(self.install("fx"), 0)

    def test_doctor_lists_both_native_agents(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(manage.doctor(), 0)
        self.assertEqual(output.getvalue().count("native CLI"), 2)
        self.assertEqual(output.getvalue().count("rule configured"), 2)
