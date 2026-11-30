#!/usr/bin/env python3
"""Check a DayZ dependency list against local server/client/Workshop folders.

For each entry the helper verifies that the folder exists, that it contains at
least one ``Addons/*.pbo``, and optionally that it ships ``Keys/*.bikey``. It
also reports two dependencies that provide the same key file name with
different bytes.

Exit codes:
  0  all entries are usable and no key conflict was found
  1  at least one entry failed or a key conflict was found
  2  bad arguments (no root, invalid entry, unreadable folder)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

WORKSHOP_ENTRY = re.compile(r"(?:workshop:)?\d+", re.IGNORECASE)


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def resolve(entry: str, bases: list[Path], workshop: Path | None) -> tuple[Path | None, str | None]:
    if WORKSHOP_ENTRY.fullmatch(entry):
        number = entry.split(":")[-1]
        if workshop is None:
            return None, "workshop entry requires --workshop"
        candidate = workshop / number
        if not candidate.is_dir():
            return None, f"workshop item folder not found: {candidate}"
        return candidate, None
    for base in bases:
        candidate = base / entry
        if candidate.is_dir():
            return candidate, None
    tried = ", ".join(str(base / entry) for base in bases) or "(no server/client root)"
    return None, f"folder not found: {tried}"


def inspect(entry: str, folder: Path, require_keys: bool) -> dict:
    pbo = sorted((folder / "Addons").glob("*.pbo"))
    keys = sorted((folder / "Keys").glob("*.bikey"))
    error = None
    if not pbo:
        error = "no Addons/*.pbo files"
    elif require_keys and not keys:
        error = "no Keys/*.bikey files"
    return {
        "entry": entry,
        "path": str(folder),
        "ok": error is None,
        "pbo": len(pbo),
        "keys": len(keys),
        "error": error,
        "keyFiles": [str(item) for item in keys],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 usable, 1 problem found, 2 bad arguments.",
    )
    parser.add_argument("--entry", action="append", required=True, metavar="ENTRY",
                        help="Dependency entry: folder name or Workshop id (repeatable)")
    parser.add_argument("--server", metavar="DIR", help="DayZ server root")
    parser.add_argument("--client", metavar="DIR", help="DayZ client root")
    parser.add_argument("--workshop", metavar="DIR",
                        help="Workshop content root, e.g. steamapps/workshop/content/221100")
    parser.add_argument("--require-keys", action="store_true",
                        help="Fail an entry that ships no Keys/*.bikey")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text")
    args = parser.parse_args(argv)

    bases: list[Path] = []
    for raw in (args.server, args.client):
        if raw:
            path = Path(raw).expanduser()
            if not path.is_dir():
                print(f"deps_check: root is not a directory: {path}", file=sys.stderr)
                return 2
            bases.append(path)
    workshop = Path(args.workshop).expanduser() if args.workshop else None
    if workshop is not None and not workshop.is_dir():
        print(f"deps_check: workshop root is not a directory: {workshop}", file=sys.stderr)
        return 2
    if not bases and workshop is None:
        print("deps_check: pass --server, --client or --workshop", file=sys.stderr)
        return 2
    for entry in args.entry:
        if WORKSHOP_ENTRY.fullmatch(entry) and workshop is None:
            print(f"deps_check: entry {entry} needs --workshop", file=sys.stderr)
            return 2

    rows = []
    for entry in args.entry:
        folder, error = resolve(entry, bases, workshop)
        if folder is None:
            rows.append({"entry": entry, "path": None, "ok": False, "pbo": 0, "keys": 0,
                         "error": error, "keyFiles": []})
            continue
        rows.append(inspect(entry, folder, args.require_keys))

    known: dict[str, tuple[str, str]] = {}
    conflicts = []
    for row in rows:
        if not row["ok"]:
            continue
        for raw in row["keyFiles"]:
            path = Path(raw)
            name = path.name.casefold()
            value = digest(path)
            if name in known and known[name][0] != value:
                conflicts.append({"name": path.name, "first": known[name][1], "second": str(path)})
            else:
                known.setdefault(name, (value, str(path)))

    ok = all(row["ok"] for row in rows) and not conflicts
    if args.json:
        print(json.dumps({"ok": ok, "entries": rows, "keyConflicts": conflicts},
                         indent=2, ensure_ascii=False))
    else:
        for row in rows:
            status = "ok  " if row["ok"] else "FAIL"
            if row["ok"]:
                print(f"{status} {row['entry']} · {row['pbo']} pbo · {row['keys']} keys · {row['path']}")
            else:
                print(f"{status} {row['entry']} · {row['error']}")
        for conflict in conflicts:
            print(f"FAIL key conflict {conflict['name']} · {conflict['first']} != {conflict['second']}")
        print("usable" if ok else "not usable")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
