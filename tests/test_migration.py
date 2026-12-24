"""Compatibility with the previous install.json layout in an isolated home."""

import hashlib
import json

from test_resume import Sandbox, SOURCE


class Migration(Sandbox):
    def setUp(self):
        super().setUp()
        self.configure(apps=["agy"])
        self.binary = self.root / "resume"
        self.binary.unlink()
        self.legacy = self.root / "runtime.py"
        self.launcher = self.root / "bin/agy"
        self.legacy.write_bytes(b"# earlier monitor\n")
        self.launcher.write_bytes(
            b'#!/bin/zsh -f\nexec /usr/bin/python3 -I "${0:a:h:h}/runtime.py" agy "$@"\n'
        )
        self.manifest = self.root / "install.json"
        record = json.loads(self.manifest.read_text())
        record["hashes"] = {
            str(path.relative_to(self.root)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in [self.launcher, self.legacy]
        }
        self.manifest.write_text(json.dumps(record, indent=2))

    def test_upgrades_owned_files_and_can_uninstall(self):
        self.command("install", "--dry-run")
        self.assertFalse(self.binary.exists())
        self.assertTrue(self.legacy.exists())
        self.command("install")
        self.assertFalse(self.legacy.exists())
        self.assertEqual(
            self.binary.read_bytes(),
            (SOURCE / "native/out/rex-agent-resume").read_bytes(),
        )
        self.assertEqual(self.binary.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("python", self.launcher.read_text())
        self.assertEqual(json.loads(self.manifest.read_text())["agents"], ["agy"])
        self.command("uninstall")
        self.assertFalse(self.root.exists())

    def test_local_edits_block_migration_without_removing_launcher(self):
        self.legacy.write_text("# local modification")
        before = self.launcher.read_bytes()
        with self.assertRaisesRegex(ValueError, "Locally edited"):
            self.command("install")
        self.assertFalse(self.binary.exists())
        self.assertEqual(self.launcher.read_bytes(), before)
        self.assertEqual(self.legacy.read_text(), "# local modification")
