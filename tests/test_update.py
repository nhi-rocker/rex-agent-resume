"""Exercise the public update command against a local Git upstream."""

import json
import os
import shutil
import subprocess

from test_resume import Sandbox, SOURCE


class Update(Sandbox):
    def setUp(self):
        super().setUp()
        self.upstream = self.home / "upstream"
        self.checkout = self.home / "working copy"
        self.upstream.mkdir()
        shutil.copy(SOURCE / "rex-agent-resume", self.upstream)
        shutil.copytree(SOURCE / "lua", self.upstream / "lua")
        shutil.copytree(
            SOURCE / "native",
            self.upstream / "native",
            ignore=shutil.ignore_patterns(".blood", "out"),
        )
        self.git("init", "-q")
        self.commit("initial")
        self.git("clone", "-q", str(self.upstream), str(self.checkout))
        out = self.checkout / "native/out"
        out.mkdir()
        shutil.copy(SOURCE / "native/out/rex-agent-resume", out)
        self.config.parent.mkdir(parents=True)
        self.module = self.config.parent / "agent_resume.lua"
        self.dashboard = self.config.parent / "agent_resume_dashboard.lua"
        self.log = self.home / "rex calls"
        rex = self.home / "rex"
        rex.write_text("""#!/bin/sh
echo "$*" >> "$HOME/rex calls"
test "$2" != "$FAIL"
""")
        rex.chmod(0o700)
        os.environ["PATH"] = str(self.home) + ":" + os.environ["PATH"]

    def git(self, *args):
        subprocess.run(
            ["git", "-C", self.upstream, *args], check=True, capture_output=True
        )

    def commit(self, message):
        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            message,
        )

    def cli(self, *args, fail=False):
        result = subprocess.run(
            [self.checkout / "rex-agent-resume", *args],
            cwd=self.home,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode != 0, fail, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def install_lua(self):
        shutil.copy(self.checkout / "lua/agent_resume.lua", self.module)
        shutil.copy(self.checkout / "lua/dashboard.lua", self.dashboard)

    def advance(self):
        for name in ("agent_resume.lua", "dashboard.lua"):
            with (self.upstream / "lua" / name).open("a") as f:
                f.write("-- new version\n")
        with (self.upstream / "native/launcher.zsh").open("a") as f:
            f.write("# new version\n")
        p = self.upstream / "rex-agent-resume"
        p.write_text(p.read_text().replace("set -eu", "set -eu\necho 'new updater'"))
        self.commit("update")

    def test_fast_forward_keeps_selection_and_refreshes_both_lua_files(self):
        self.cli("install", "--agents", "codex", "agy", "--codex-mode", "compat")
        self.install_lua()
        self.advance()
        self.assertIn("new updater", self.cli("update"))
        record = json.loads((self.root / "install.json").read_text())
        self.assertEqual(record["agents"], ["agy", "codex"])
        self.assertEqual(record["codex_mode"], "compat")
        self.assertEqual(
            (self.root / "bin/agy").read_bytes(),
            (self.upstream / "native/launcher.zsh").read_bytes(),
        )
        self.assertTrue(self.module.read_text().endswith("-- new version\n"))
        self.assertTrue(self.dashboard.read_text().endswith("-- new version\n"))
        self.assertEqual(
            self.log.read_text().splitlines(), ["config check", "config reload"]
        )
        self.assertIn("up to date", self.cli("update", "--local"))

    def test_checkout_only_does_not_install_anything(self):
        self.advance()
        self.assertIn("Checkout only", self.cli("update"))
        for path in (
            self.root,
            self.login,
            self.module,
            self.dashboard,
            self.config,
            self.log,
        ):
            self.assertFalse(path.exists())

    def test_custom_copy_stops_all_writes(self):
        self.install_lua()
        self.dashboard.write_text("-- custom\n")
        before = self.module.read_bytes()
        self.advance()
        self.assertIn("edited Lua", self.cli("update", fail=True))
        self.assertEqual(self.module.read_bytes(), before)
        self.assertEqual(self.dashboard.read_text(), "-- custom\n")
        self.assertFalse(self.log.exists())

    def test_validation_failure_rolls_back_installed_files_and_can_retry(self):
        self.cli("install", "--agents", "agy")
        self.install_lua()
        files = [
            self.root / "bin/agy",
            self.root / "install.json",
            self.module,
            self.dashboard,
        ]
        before = [p.read_bytes() for p in files]
        self.advance()
        os.environ["FAIL"] = "check"
        self.cli("update", fail=True)
        self.assertEqual(before, [p.read_bytes() for p in files])
        self.assertEqual(self.log.read_text(), "config check\n")
        del os.environ["FAIL"]
        self.cli("update", "--local")
        self.assertNotEqual(self.dashboard.read_bytes(), before[-1])

    def test_dirty_checkout_does_not_pull(self):
        self.advance()
        (self.checkout / "native/launcher.zsh").write_text("# local\n")
        self.assertIn("stash", self.cli("update", fail=True))
        self.assertEqual(
            (self.checkout / "native/launcher.zsh").read_text(), "# local\n"
        )

    def test_lua_only_reload_failure_is_actionable(self):
        self.install_lua()
        self.advance()
        os.environ["FAIL"] = "reload"
        self.assertIn("rex config reload", self.cli("update", fail=True))
        self.assertTrue(self.dashboard.read_text().endswith("-- new version\n"))
        self.assertFalse(self.root.exists())

    def test_deleted_managed_section_is_not_recreated(self):
        self.cli("install", "--agents", "agy")
        self.login.write_text("# intentionally removed\n")
        self.assertIn(
            "Missing managed section", self.cli("update", "--local", fail=True)
        )
        self.assertEqual(self.login.read_text(), "# intentionally removed\n")
        self.assertFalse(self.log.exists())

    def test_divergent_branches_leave_the_installation_untouched(self):
        self.install_lua()
        original = self.dashboard.read_bytes()
        self.advance()
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "--allow-empty",
                "-qm",
                "local",
            ],
            cwd=self.checkout,
            check=True,
        )
        self.assertIn("git pull failed", self.cli("update", fail=True))
        self.assertEqual(self.dashboard.read_bytes(), original)
        self.assertFalse(self.log.exists())
