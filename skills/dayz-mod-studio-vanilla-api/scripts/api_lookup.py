#!/usr/bin/env python3
"""Search a local vanilla DayZ source folder for a class or config key.

Prints bounded ``file:line: kind: text`` matches. Read-only, offline, and
deterministic: directories and files are visited in sorted order.

Exit codes:
  0  at least one match was found
  1  no match was found
  2  bad root or arguments
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

DEFAULT_EXTENSIONS = (".cpp", ".hpp", ".c", ".h", ".xml", ".cfg")
DEFAULT_IGNORE = {".git", ".svn", "node_modules", "__pycache__", "build", "backups"}
MAX_FILE_BYTES = 4 * 1024 * 1024
SNIPPET = 200


def class_pattern(symbol: str) -> re.Pattern[str]:
    escaped = re.escape(symbol)
    return re.compile(
        rf"\bclass\s+({escaped})(?![A-Za-z0-9_])(\s*:\s*([A-Za-z_]\w*))?",
        re.IGNORECASE,
    )


def key_pattern(symbol: str) -> re.Pattern[str]:
    escaped = re.escape(symbol)
    return re.compile(
        rf"(?<![A-Za-z0-9_])({escaped})\s*(?:\[[^\]]*\])?\s*=",
        re.IGNORECASE,
    )


def walk(root: Path, ignore: set[str], extensions: tuple[str, ...], max_files: int):
    scanned = 0
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name.casefold() not in ignore)
        for filename in sorted(filenames):
            if not filename.casefold().endswith(extensions):
                continue
            path = Path(directory) / filename
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            scanned += 1
            if scanned > max_files:
                return
            yield path


def snippet(text: str) -> str:
    return " ".join(text.strip().split())[:SNIPPET]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 matches, 1 no match, 2 bad root/arguments.",
    )
    parser.add_argument("--root", required=True, help="Vanilla source folder to search")
    parser.add_argument("--symbol", required=True, help="Class name or config key to find")
    parser.add_argument("--kind", choices=("class", "key", "any"), default="any",
                        help="Declaration kind to report (default: any)")
    parser.add_argument("--limit", type=int, default=40, help="Maximum matches to print (default: 40)")
    parser.add_argument("--max-files", type=int, default=50000, help="Stop after this many files")
    parser.add_argument("--extensions", default=",".join(DEFAULT_EXTENSIONS),
                        help="Comma-separated text extensions to scan")
    parser.add_argument("--ignore", action="append", default=[], metavar="DIR",
                        help="Extra directory name to skip (repeatable)")
    args = parser.parse_args(argv)

    if args.limit < 1 or args.max_files < 1:
        print("api_lookup: --limit and --max-files must be positive", file=sys.stderr)
        return 2
    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"api_lookup: root is not a directory: {root}", file=sys.stderr)
        return 2

    extensions = tuple(
        item.strip().lower() if item.strip().startswith(".") else "." + item.strip().lower()
        for item in args.extensions.split(",") if item.strip()
    )
    if not extensions:
        print("api_lookup: no extensions to scan", file=sys.stderr)
        return 2
    ignore = {name.casefold() for name in DEFAULT_IGNORE | set(args.ignore)}

    classes = class_pattern(args.symbol)
    keys = key_pattern(args.symbol)
    found = 0
    printed = 0

    for path in walk(root, ignore, extensions, args.max_files):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if not line:
                continue
            kind = None
            declaration = ""
            if args.kind in ("class", "any"):
                match = classes.search(line)
                if match:
                    kind = "class"
                    base = match.group(3)
                    declaration = f"class {match.group(1)}" + (f" : {base}" if base else "")
            if kind is None and args.kind in ("key", "any") and not line.lstrip().startswith("//"):
                if keys.search(line):
                    kind = "key"
                    declaration = f"key {args.symbol}"
            if kind is None:
                continue
            found += 1
            if printed >= args.limit:
                continue
            printed += 1
            try:
                relative = path.relative_to(root).as_posix()
            except ValueError:
                relative = str(path)
            print(f"{relative}:{number}: {kind}: {declaration} | {snippet(line)}")

    if args.kind in ("class", "key", "any") and printed >= args.limit:
        print(f"-- limit {args.limit} reached; narrow the root or raise --limit", file=sys.stderr)
    if found == 0:
        print(f"api_lookup: no {args.kind} match for {args.symbol!r} under {root}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
