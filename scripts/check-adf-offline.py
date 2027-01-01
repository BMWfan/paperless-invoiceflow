#!/usr/bin/env python3
"""Read-only, offline static consumer gate. Not a substitute for acceptance or CI."""
from pathlib import Path
import json
import os
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def confined(relative, root=ROOT):
    root = root.resolve()
    path = root / relative
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
        raise SystemExit(f"BLOCKED: missing or unsafe fixture: {relative}")
    return path


def read_json(relative, root=ROOT):
    try:
        return json.loads(confined(relative, root).read_text(encoding="utf-8"))
    except (ValueError, UnicodeError):
        raise SystemExit(f"FAIL: invalid JSON: {relative}") from None


def validate_maintenance_config(root=ROOT):
    marker = read_json(".github/adf-consumer.json", root)
    expected_marker = {
        "schema_version": 1,
        "framework": "agentic-development-framework",
        "auto_update": True,
        "launcher": "scripts/check-framework-pilot.sh",
        "pin_mode": "sha256",
        "sync_bootstrap": False,
    }
    if any(
        type(marker.get(key)) is not type(value) or marker.get(key) != value
        for key, value in expected_marker.items()
    ):
        raise SystemExit("FAIL: updater configuration: incompatible ADF consumer marker")

    dependabot = confined(".github/dependabot.yml", root).read_text(encoding="utf-8")

    def one(pattern, text, label):
        matches = re.findall(pattern, text, re.MULTILINE)
        if len(matches) != 1:
            raise SystemExit(f"FAIL: updater configuration: expected one {label}")
        return matches[0]

    if one(r"^version:\s*(\d+)\s*$", dependabot, "Dependabot config version") != "2":
        raise SystemExit("FAIL: updater configuration: unsupported Dependabot config version")
    ecosystems = re.findall(
        r"^  - package-ecosystem:\s*([^\s#]+)\s*$", dependabot, re.MULTILINE
    )
    if ecosystems != ["github-actions"]:
        raise SystemExit("FAIL: updater configuration: expected one GitHub Actions update")
    one(r'^    directory:\s*["\']?/\s*["\']?\s*$', dependabot, "Dependabot directory")
    target = one(
        r'^    target-branch:\s*["\']?([^"\'\s#]+)["\']?\s*$',
        dependabot,
        "Dependabot target branch",
    )
    if not re.fullmatch(r"release/\d+\.\d+\.\d+", target):
        raise SystemExit("FAIL: updater configuration: target must remain a release branch")
    if one(r"^    schedule:\s*()$", dependabot, "Dependabot schedule") != "":
        raise SystemExit("FAIL: updater configuration: invalid Dependabot schedule")
    if one(r"^      interval:\s*([^\s#]+)\s*$", dependabot, "Dependabot interval") != "weekly":
        raise SystemExit("FAIL: updater configuration: expected weekly Dependabot updates")
    if one(
        r"^    open-pull-requests-limit:\s*(\d+)\s*$",
        dependabot,
        "Dependabot pull request limit",
    ) != "3":
        raise SystemExit("FAIL: updater configuration: unexpected Dependabot pull request limit")

    manifest = read_json("manifest.json", root)
    if target != f"release/{manifest.get('version')}":
        raise SystemExit("FAIL: updater configuration: Dependabot target and manifest differ")
    maintenance = confined("docs/MAINTENANCE.md", root).read_text(encoding="utf-8")
    documented_target = one(
        r"^The current staging target is `([^`]+)`\.",
        maintenance,
        "documented staging target",
    )
    if target != documented_target:
        raise SystemExit("FAIL: updater configuration: Dependabot target and guidance differ")

    launcher = confined("scripts/check-framework-pilot.sh", root).read_text(encoding="utf-8")
    assignments = {}
    for name in ("framework_commit_sha256", "framework_version", "guidance_sha256"):
        assignments[name] = one(
            rf"^{name}=(.*)$", launcher, f"{name} launcher pin"
        )
    if not re.fullmatch(r"[0-9a-f]{64}", assignments["framework_commit_sha256"]):
        raise SystemExit("FAIL: updater configuration: invalid framework commit digest")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:rc\d+)?", assignments["framework_version"]):
        raise SystemExit("FAIL: updater configuration: invalid framework version pin")
    if not re.fullmatch(r"[0-9a-f]{64}", assignments["guidance_sha256"]):
        raise SystemExit("FAIL: updater configuration: invalid guidance digest")
    if not re.search(
        r'^\[\[ "\$FRAMEWORK_COMMIT" =~ \^\[0-9a-f\]\{40\}\$ \]\] &&$',
        launcher,
        re.MULTILINE,
    ):
        raise SystemExit("FAIL: updater configuration: launcher must require a full lowercase commit")
    expected_commit_check = """[[ "$(printf %s "$FRAMEWORK_COMMIT" | sha256sum | cut -d' ' -f1)" == "$framework_commit_sha256" ]] ||"""
    if expected_commit_check not in (line.strip() for line in launcher.splitlines()):
        raise SystemExit("FAIL: updater configuration: launcher must enforce its commit digest")


def node_check(relative, source=None, module=False):
    # Syntax check only. Do not execute extension scripts or print raw source.
    argv = ["node", "--check"]
    if source is None:
        argv.append(str(confined(relative)))
    else:
        if module:
            argv.append("--input-type=module")
        argv.append("-")
    # Do not let inherited Node startup flags execute preloads or write caches.
    # A trusted PATH/toolchain and isolated fixture are still required.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("NODE_")}
    try:
        result = subprocess.run(argv, input=source, text=True, cwd=ROOT, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit("BLOCKED: Node unavailable or check timed out") from None
    if result.returncode:
        raise SystemExit(f"FAIL: JavaScript syntax: {relative}")


def main():
    validate_maintenance_config()
    manifest = read_json("manifest.json")
    if manifest.get("manifest_version") != 3 or not manifest.get("version"):
        raise SystemExit("FAIL: invalid MV3 manifest")
    files = ("manifest.json", "popup.html", "options.html", "src/background.js",
             "src/content.js", "src/paperless.js", "src/popup.js", "src/options.js",
             "src/plugins/amazon.js", "src/plugins/ebay.js", "src/plugins/zalando.js",
             "src/plugins/mediamarkt.js", "src/plugins/otto.js",
             "icons/icon16.png", "icons/icon48.png", "icons/icon128.png")
    for path in files:
        confined(path)
    scripts = sorted((ROOT / "src").rglob("*.js"))
    if not scripts:
        raise SystemExit("BLOCKED: no extension scripts")
    for path in scripts:
        node_check(str(path.relative_to(ROOT)))
    print("PASS: updater marker, release target and hash-only launcher pins")
    print("PASS: MV3 manifest, CI-required files and all src JS syntax")


if __name__ == "__main__":
    main()
