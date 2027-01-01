import json
import runpy
import tempfile
import unittest
from pathlib import Path

validate_maintenance_config = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/check-adf-offline.py")
)["validate_maintenance_config"]


class MaintenanceConfigTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / ".github").mkdir()
        (self.root / "docs").mkdir()
        (self.root / "scripts").mkdir()
        self.write_json(
            ".github/adf-consumer.json",
            {
                "schema_version": 1,
                "framework": "agentic-development-framework",
                "auto_update": True,
                "launcher": "scripts/check-framework-pilot.sh",
                "pin_mode": "sha256",
                "sync_bootstrap": False,
            },
        )
        self.write_json("manifest.json", {"version": "0.3.0"})
        (self.root / ".github/dependabot.yml").write_text(
            'version: 2\nupdates:\n'
            '  - package-ecosystem: github-actions\n'
            '    directory: "/"\n'
            '    target-branch: "release/0.3.0"\n'
            '    schedule:\n'
            '      interval: weekly\n'
            '    open-pull-requests-limit: 3\n',
            encoding="utf-8",
        )
        (self.root / "docs/MAINTENANCE.md").write_text(
            "The current staging target is `release/0.3.0`.\n", encoding="utf-8"
        )
        (self.root / "scripts/check-framework-pilot.sh").write_text(
            "framework_commit_sha256=" + "a" * 64 + "\n"
            "framework_version=0.3.0rc2\n"
            "guidance_sha256=" + "b" * 64 + "\n"
            '[[ "$FRAMEWORK_COMMIT" =~ ^[0-9a-f]{40}$ ]] &&\n'
            '[[ "$(printf %s "$FRAMEWORK_COMMIT" | sha256sum | cut -d\' \' -f1)" == "$framework_commit_sha256" ]] ||\n',
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_json(self, relative, value):
        (self.root / relative).write_text(json.dumps(value), encoding="utf-8")

    def test_accepts_staged_hash_only_maintenance_configuration(self):
        validate_maintenance_config(self.root)

    def test_rejects_non_hash_only_adf_marker(self):
        marker = json.loads((self.root / ".github/adf-consumer.json").read_text())
        marker["pin_mode"] = "version"
        self.write_json(".github/adf-consumer.json", marker)

        with self.assertRaisesRegex(SystemExit, "incompatible ADF consumer marker"):
            validate_maintenance_config(self.root)

    def test_rejects_default_branch_or_mismatched_dependabot_target(self):
        config = self.root / ".github/dependabot.yml"
        config.write_text(
            config.read_text(encoding="utf-8").replace("release/0.3.0", "main"),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(SystemExit, "target must remain a release branch"):
            validate_maintenance_config(self.root)

    def test_rejects_release_target_that_does_not_match_manifest(self):
        config = self.root / ".github/dependabot.yml"
        config.write_text(
            config.read_text(encoding="utf-8").replace("release/0.3.0", "release/0.4.0"),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(SystemExit, "Dependabot target and manifest differ"):
            validate_maintenance_config(self.root)

    def test_rejects_malformed_or_duplicated_launcher_pins(self):
        launcher = self.root / "scripts/check-framework-pilot.sh"
        launcher.write_text(
            launcher.read_text(encoding="utf-8").replace("framework_version=0.3.0rc2", "framework_version=latest"),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SystemExit, "invalid framework version pin"):
            validate_maintenance_config(self.root)

        launcher.write_text(
            launcher.read_text(encoding="utf-8") + "guidance_sha256=" + "c" * 64 + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SystemExit, "expected one guidance_sha256 launcher pin"):
            validate_maintenance_config(self.root)


if __name__ == "__main__":
    unittest.main()
