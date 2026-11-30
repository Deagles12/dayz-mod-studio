#!/usr/bin/env python3
"""Compare two `contract --json` outputs and report command and error changes.

Accepts the CLI contract objects written by ``contract --write DIR``
(``cli-v1.json``) or captured from ``dayz-backend.exe --json contract``.
Offline, deterministic, standard library only.

Exit codes:
  0  no breaking change
  1  a breaking change (removed command, flag, subcommand, alias or error code,
     or a lower contractVersion)
  2  bad arguments or unreadable contract
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def load(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
        for number, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            event = json.loads(line)
            if isinstance(event, dict) and event.get("event") == "result":
                data = event
    if not isinstance(data, dict):
        raise ValueError("not a CLI contract: no object or result event")
    data = envelope(data)
    if not isinstance(data.get("commands"), dict):
        raise ValueError("not a CLI contract: missing commands mapping")
    codes = data.get("errorCodes")
    if codes is not None and not isinstance(codes, dict):
        raise ValueError("not a CLI contract: errorCodes must be a mapping")
    return data


def envelope(data: dict) -> dict:
    """Unwrap a JSONL contract result if the file captured events."""
    if isinstance(data.get("value"), dict) and isinstance(data["value"].get("commands"), dict):
        return data["value"]
    return data


def normalize_command(command: dict) -> dict:
    subcommands = command.get("subcommands") or {}
    return {
        "summary": command.get("summary", ""),
        "capabilities": sorted(str(item) for item in command.get("capabilities", [])),
        "requiresProject": command.get("requiresProject"),
        "mutates": command.get("mutates"),
        "aliases": sorted(str(item) for item in command.get("aliases", [])),
        "flags": {str(key): str(value) for key, value in (command.get("flags") or {}).items()},
        "subcommands": {
            str(name): {str(key): str(value) for key, value in (value.get("flags") or {}).items()}
            for name, value in subcommands.items() if isinstance(value, dict)
        },
    }


def walk(old, new, path: str, out: list[dict]) -> None:
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            child = f"{path}.{key}" if path else key
            if key not in new:
                out.append({"op": "removed", "path": child})
            elif key not in old:
                out.append({"op": "added", "path": child})
            else:
                walk(old[key], new[key], child, out)
        return
    if isinstance(old, list) and isinstance(new, list):
        for item in sorted(set(old) - set(new)):
            out.append({"op": "removed", "path": f"{path}[{item}]"})
        for item in sorted(set(new) - set(old)):
            out.append({"op": "added", "path": f"{path}[{item}]"})
        return
    if old != new:
        out.append({"op": "changed", "path": path})


def version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", str(value)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 compatible, 1 breaking, 2 bad input.",
    )
    parser.add_argument("--old", required=True, metavar="FILE", help="Older contract JSON")
    parser.add_argument("--new", required=True, metavar="FILE", help="Newer contract JSON")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text")
    args = parser.parse_args(argv)

    try:
        old = envelope(load(Path(args.old).expanduser()))
        new = envelope(load(Path(args.new).expanduser()))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"contract_diff: {error}", file=sys.stderr)
        return 2

    old_commands = {name: normalize_command(value) for name, value in old["commands"].items()
                    if isinstance(value, dict)}
    new_commands = {name: normalize_command(value) for name, value in new["commands"].items()
                    if isinstance(value, dict)}
    added = sorted(set(new_commands) - set(old_commands))
    removed = sorted(set(old_commands) - set(new_commands))
    changed = {}
    for name in sorted(set(old_commands) & set(new_commands)):
        diffs: list[dict] = []
        walk(old_commands[name], new_commands[name], "", diffs)
        if diffs:
            changed[name] = diffs

    old_codes = old.get("errorCodes") or {}
    new_codes = new.get("errorCodes") or {}
    codes_added = sorted(set(new_codes) - set(old_codes))
    codes_removed = sorted(set(old_codes) - set(new_codes))
    codes_changed = {}
    for name in sorted(set(old_codes) & set(new_codes)):
        diffs = []
        walk(old_codes[name], new_codes[name], "", diffs)
        if diffs:
            codes_changed[name] = diffs

    reasons = []
    if removed:
        reasons.append("commands removed: " + ", ".join(removed))
    if codes_removed:
        reasons.append("error codes removed: " + ", ".join(codes_removed))
    for name, diffs in changed.items():
        for diff in diffs:
            if diff["op"] == "removed":
                reasons.append(f"{name}: removed {diff['path']}")
    old_version = str(old.get("contractVersion", ""))
    new_version = str(new.get("contractVersion", ""))
    if old_version and new_version and version_key(new_version) < version_key(old_version):
        reasons.append(f"contractVersion decreased: {old_version} -> {new_version}")
    breaking = bool(reasons)

    result = {
        "old": str(Path(args.old)),
        "new": str(Path(args.new)),
        "contractVersion": {"old": old_version, "new": new_version},
        "studioVersion": {"old": old.get("studioVersion"), "new": new.get("studioVersion")},
        "commands": {"added": added, "removed": removed, "changed": changed},
        "errorCodes": {"added": codes_added, "removed": codes_removed, "changed": codes_changed},
        "breaking": breaking,
        "reasons": sorted(reasons),
    }

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if breaking else 0

    print(f"contract {old_version or '?'} -> {new_version or '?'} "
          f"· studio {old.get('studioVersion') or '?'} -> {new.get('studioVersion') or '?'}")
    print(f"commands added: {len(added)}")
    for name in added:
        print(f"  + {name}")
    print(f"commands removed: {len(removed)}")
    for name in removed:
        print(f"  - {name}")
    print(f"commands changed: {len(changed)}")
    for name, diffs in changed.items():
        for diff in diffs:
            print(f"  ~ {name}: {diff['op']} {diff['path']}")
    print(f"error codes added: {len(codes_added)}")
    for name in codes_added:
        print(f"  + {name}")
    print(f"error codes removed: {len(codes_removed)}")
    for name in codes_removed:
        print(f"  - {name}")
    if codes_changed:
        print(f"error codes changed: {len(codes_changed)}")
        for name, diffs in codes_changed.items():
            for diff in diffs:
                print(f"  ~ {name}: {diff['op']} {diff['path']}")
    print("breaking: " + ("yes" if breaking else "no"))
    for reason in result["reasons"]:
        print(f"  ! {reason}")
    return 1 if breaking else 0


if __name__ == "__main__":
    raise SystemExit(main())
