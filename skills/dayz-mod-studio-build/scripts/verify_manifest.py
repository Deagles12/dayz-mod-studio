#!/usr/bin/env python3
"""Verify a DayZ Mod Studio build manifest without modifying the build.

Recomputes SHA-256 for every file listed in
`<state>/projects/<key>/builds/<buildId>/manifest.json` and reports missing,
changed or unlisted files. Read-only.

Examples:
  python verify_manifest.py --state "%LOCALAPPDATA%\\DayZ Mod Studio" --build-id 20261130-120000-aaaaaaaa
  python verify_manifest.py --manifest "C:/.../builds/<id>/manifest.json" --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def find_manifest(state: Path, build_id: str) -> Path:
    candidates = sorted(state.glob(f"projects/*/builds/{build_id}/manifest.json"))
    if not candidates:
        raise FileNotFoundError(f"manifest not found for build {build_id!r} under {state}")
    if len(candidates) > 1:
        raise ValueError(f"build ID is ambiguous across projects: {len(candidates)} manifests")
    return candidates[0]


def verify(manifest_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    package = Path(manifest["package"])
    expected = manifest.get("files") or {}
    missing, changed, extra = [], [], []
    for relative, wanted in sorted(expected.items()):
        path = package / relative
        if not path.is_file():
            missing.append(relative)
            continue
        actual = digest(path)
        if actual != wanted:
            changed.append({"file": relative, "expected": wanted, "actual": actual})
    for path in package.rglob("*"):
        if path.is_file():
            relative = path.relative_to(package).as_posix()
            if relative not in expected:
                extra.append(relative)
    return {
        "buildId": manifest.get("id"),
        "package": str(package),
        "manifest": str(manifest_path),
        "valid": not missing and not changed and not extra,
        "files": len(expected),
        "missing": sorted(missing),
        "changed": changed,
        "unlisted": sorted(extra),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--manifest", type=Path, help="path to manifest.json")
    scope.add_argument("--build-id", help="build ID under a Studio state directory")
    parser.add_argument("--state", type=Path, help="Studio state root (with --build-id)")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    try:
        path = args.manifest if args.manifest else find_manifest(args.state, args.build_id)
        result = verify(path)
    except (OSError, ValueError, KeyError) as error:
        payload = {"valid": False, "error": str(error)}
        print(json.dumps(payload, indent=2) if args.json else f"error: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{'valid' if result['valid'] else 'invalid'} · {result['files']} files · {result['package']}")
        for name in result["missing"]:
            print(f"missing: {name}")
        for item in result["changed"]:
            print(f"changed: {item['file']}")
        for name in result["unlisted"]:
            print(f"unlisted: {name}")
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
