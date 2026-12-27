#!/usr/bin/env python3
"""Read-only, offline static consumer gate. Not a substitute for acceptance or CI."""
from pathlib import Path
import json
import os
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def confined(relative):
    path = ROOT / relative
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
        raise SystemExit(f"BLOCKED: missing or unsafe fixture: {relative}")
    return path


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def read_json(relative):
    try:
        return json.loads(read_text(relative), object_pairs_hook=unique_keys)
    except (ValueError, UnicodeError):
        raise SystemExit(f"FAIL: invalid JSON: {relative}") from None


def read_text(relative):
    try:
        return confined(relative).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise SystemExit(f"FAIL: unreadable text file: {relative}") from None


def validate_updater_configuration(manifest):
    marker = read_json(".github/adf-consumer.json")
    expected_marker = {
        "schema_version": 1,
        "framework": "agentic-development-framework",
        "auto_update": True,
        "launcher": "scripts/check-framework-pilot.sh",
        "pin_mode": "sha256",
        "sync_bootstrap": False,
    }
    # JSON booleans and numbers must stay distinct even though True == 1 in Python.
    if marker != expected_marker or any(
        type(marker[key]) is not type(value) for key, value in expected_marker.items()
    ):
        raise SystemExit("FAIL: invalid updater configuration: ADF marker")
    confined(marker["launcher"])

    version = manifest["version"]
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", version):
        raise SystemExit("FAIL: expected a numeric x.y.z manifest version")

    # Enforce the reviewed layout, not a partial YAML parser. Matching isolated
    # keys would also accept unrelated sections, duplicate targets or extra jobs.
    expected = [
        "version: 2",
        "updates:",
        "  - package-ecosystem: github-actions",
        '    directory: "/"',
        f'    target-branch: "release/{version}"',
        "    schedule:",
        "      interval: weekly",
        "    open-pull-requests-limit: 3",
    ]
    text = read_text(".github/dependabot.yml")
    if any(not char.isprintable() and char != "\n" for char in text):
        raise SystemExit("FAIL: invalid Dependabot control character")
    actual = [line.rstrip(" ") for line in text.split("\n")
              if line.strip(" ") and not line.lstrip(" ").startswith("#")]
    if actual != expected:
        raise SystemExit("FAIL: Dependabot layout or target differs from docs/MAINTENANCE.md")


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
    manifest = read_json("manifest.json")
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != 3 or not manifest.get("version"):
        raise SystemExit("FAIL: invalid MV3 manifest")
    validate_updater_configuration(manifest)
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
    print("PASS: MV3 manifest, updater configuration, CI-required files and all src JS syntax")


if __name__ == "__main__":
    main()
