"""Offline regression fixtures for the repository's two updater contracts."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/check-adf-offline.py"


class UpdaterQualificationTest(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        root = Path(fixture.name)
        (root / ".github").mkdir()
        (root / "scripts").mkdir()
        self.launcher = root / "scripts/check-framework-pilot.sh"
        self.launcher.touch()
        checker = root / "scripts" / SCRIPT.name
        checker.write_bytes(SCRIPT.read_bytes())
        self.check = runpy.run_path(str(checker))["validate_updater_configuration"]
        self.manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.branch = "release/" + self.manifest["version"]
        self.marker = root / ".github/adf-consumer.json"
        self.config = root / ".github/dependabot.yml"
        for path in (self.marker, self.config):
            path.write_bytes((ROOT / ".github" / path.name).read_bytes())
        self.base = self.config.read_text(encoding="utf-8")

    def test_current_contract(self):
        self.check(self.manifest)

    def test_next_branch_moves_with_manifest(self):
        self.config.write_text(self.base.replace(self.branch, "release/1.2.3"), encoding="utf-8")
        self.check({"version": "1.2.3"})

    def test_missing_launcher(self):
        self.launcher.unlink()
        with self.assertRaisesRegex(SystemExit, "unsafe fixture"):
            self.check(self.manifest)

    def test_rejects_unsafe_version(self):
        for version in (1, "1.2", "1.2.3\nextra"):
            with self.assertRaisesRegex(SystemExit, "manifest version"):
                self.check({"version": version})

    def test_rejects_misleading_yaml(self):
        for text in (
            self.base.replace(self.branch, "main"),
            self.base.replace("updates:", "other:"),
            self.base.replace("      interval:", "    interval:"),
            self.base.replace("weekly", "daily"),
            self.base.replace("limit: 3", "limit: 4"),
            self.base.replace(self.branch + '"', self.branch + "'"),
            self.base + "    target-branch: main\n",
            self.base + "  - package-ecosystem: npm\n",
            self.base + "# comment\u2028updates: []\n",
            self.base + "---\nversion: 2\n",
        ):
            with self.subTest(text=text):
                self.assertNotEqual(text, self.base)
                self.config.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(SystemExit, "Dependabot"):
                    self.check(self.manifest)

    def test_rejects_marker_drift_and_wrong_types(self):
        good = json.loads(self.marker.read_text(encoding="utf-8"))
        for key, value in (("schema_version", True), ("auto_update", 1),
                           ("sync_bootstrap", 0), ("launcher", "other.sh"),
                           ("pin_mode", "tag"), ("unknown", False)):
            with self.subTest(key=key):
                self.marker.write_text(json.dumps({**good, key: value}), encoding="utf-8")
                with self.assertRaisesRegex(SystemExit, "ADF marker"):
                    self.check(self.manifest)

    def test_rejects_duplicate_json_key(self):
        valid = self.marker.read_text(encoding="utf-8")
        self.marker.write_text(valid.replace("{", '{"pin_mode":"tag",', 1), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "invalid JSON"):
            self.check(self.manifest)


if __name__ == "__main__":
    unittest.main()
