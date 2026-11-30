#!/usr/bin/env python3
"""Structural audit for the DayZ Mod Studio Agent Skills pack (no PyYAML).

Checks frontmatter, name/directory parity, description rules, metadata,
reference and script presence, line budgets, relative links, duplicate H2
headings and leftover placeholder text. Prints JSON and exits 1 when a finding
exists. Offline, deterministic, standard library only.

Exit codes:
  0  no findings
  1  at least one finding
  2  bad arguments or no skills found
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
H2 = re.compile(r"^## (.+)$", re.MULTILINE)
FENCE = re.compile(r"(?ms)^(`{3}|~{3}).*?^\1[ \t]*$")
INLINE = re.compile(r"`[^`\n]*`")
LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
PLACEHOLDER = ("TO" + "DO", chr(64) * 2)


def parse_frontmatter(text: str) -> tuple[dict, str] | tuple[None, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        return None, text
    data: dict = {}
    parent = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        key, _, value = raw.strip().partition(":")
        key, value = key.strip(), value.strip()
        if indent >= 2 and isinstance(data.get(parent), dict):
            data[parent][key] = scalar(value)
        elif value == "":
            data[key] = {}
            parent = key
        else:
            data[key] = scalar(value)
            parent = None
    return data, "\n".join(lines[end + 1:])


def scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def links(text: str):
    stripped = FENCE.sub("", text)
    stripped = INLINE.sub("", stripped)
    for match in LINK.finditer(stripped):
        target = match.group(2).strip().strip("<>")
        if not target or target.startswith(("#", "http://", "https://", "mailto:", "//")):
            continue
        yield target.split("#", 1)[0].split("?", 1)[0]


def audit_skill(directory: Path, max_lines: int, require_scripts: bool):
    findings: list[dict] = []
    notes: list[dict] = []
    path = directory / "SKILL.md"

    def add(code: str, detail: str) -> None:
        findings.append({"skill": directory.name, "code": code, "detail": detail})

    def note(code: str, detail: str) -> None:
        notes.append({"skill": directory.name, "code": code, "detail": detail})

    text = path.read_text(encoding="utf-8")
    data, body = parse_frontmatter(text)
    if data is None:
        add("FRONTMATTER", "missing or unclosed YAML frontmatter")
        return findings, notes, 0

    name = data.get("name")
    if not isinstance(name, str) or not name:
        add("NAME", "name must be a non-empty string")
    elif name != directory.name:
        add("NAME_MISMATCH", f"name {name!r} does not match directory {directory.name!r}")
    elif not NAME.fullmatch(name):
        add("NAME_INVALID", f"name is not lowercase kebab-case: {name!r}")

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        add("DESCRIPTION", "description must be a non-empty string")
    else:
        if len(description) > 1024:
            add("DESCRIPTION_LENGTH", f"description has {len(description)} characters")
        if not description.startswith(("Use when", "Use for")):
            add("DESCRIPTION_PREFIX", "description must start with 'Use when' or 'Use for'")

    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        add("METADATA", "metadata must be a mapping of strings")
    else:
        for key in ("version", "upstream"):
            if not isinstance(metadata.get(key), str):
                add("METADATA", f"metadata.{key} must be a string")
        if "audited" not in metadata:
            note("AUDITED", "metadata.audited is not set")
    if "license" in data:
        add("LICENSE", "license key is not allowed in this pack")
    if not body.strip():
        add("BODY", "SKILL.md has no instruction body")

    lines = len(text.splitlines())
    if lines > max_lines:
        note("BUDGET", f"SKILL.md has {lines} lines (budget {max_lines})")

    references = directory / "references"
    reference_files = sorted(references.glob("*.md")) if references.is_dir() else []
    if not reference_files:
        add("REFERENCES", "missing references/*.md")
    elif sum(item.stat().st_size for item in reference_files) <= 500:
        add("REFERENCES", "reference files are effectively empty")

    scripts = sorted((directory / "scripts").glob("*.py")) if (directory / "scripts").is_dir() else []
    if require_scripts and not scripts:
        add("SCRIPTS", "missing scripts/*.py")
    elif not scripts:
        note("SCRIPTS", "no deterministic helper in scripts/")

    seen: set[str] = set()
    for heading in H2.findall(text):
        if heading.strip() in seen:
            add("DUPLICATE_HEADING", f"duplicate heading {heading.strip()!r}")
        seen.add(heading.strip())

    for target in links(text):
        resolved = (path.parent / target).resolve()
        if not resolved.exists():
            add("LINK", f"broken link: {target}")

    stripped = INLINE.sub("", text)
    for marker in PLACEHOLDER:
        if marker in stripped:
            add("PLACEHOLDER", f"placeholder {marker!r} left in SKILL.md")
    return findings, notes, lines


def main(argv: list[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 clean, 1 findings, 2 bad arguments.",
    )
    parser.add_argument("--root", default=str(default_root), help="Skills pack root")
    parser.add_argument("--max-lines", type=int, default=110, help="SKILL.md line budget")
    parser.add_argument("--require-scripts", action="store_true",
                        help="Treat a missing scripts/*.py as a finding")
    parser.add_argument("--strict", action="store_true", help="Promote notes to findings")
    parser.add_argument("--json", action="store_true", help="Print JSON (default)")
    args = parser.parse_args(argv)

    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"pack_audit: root is not a directory: {root}", file=sys.stderr)
        return 2
    directories = sorted(
        item for item in root.glob("dayz-mod-studio*")
        if item.is_dir() and (item / "SKILL.md").is_file()
    )
    if not directories:
        print(f"pack_audit: no skill directories under {root}", file=sys.stderr)
        return 2

    findings: list[dict] = []
    notes: list[dict] = []
    summary = []
    names: list[str] = []
    for directory in directories:
        skill_findings, skill_notes, lines = audit_skill(directory, args.max_lines, args.require_scripts)
        findings.extend(skill_findings)
        notes.extend(skill_notes)
        data, _ = parse_frontmatter((directory / "SKILL.md").read_text(encoding="utf-8"))
        name = data.get("name") if data else None
        if isinstance(name, str):
            names.append(name)
        summary.append({"directory": directory.name, "lines": lines,
                        "references": len(list((directory / "references").glob("*.md"))),
                        "scripts": len(list((directory / "scripts").glob("*.py")))})

    duplicate = sorted({name for name in names if names.count(name) > 1})
    for name in duplicate:
        findings.append({"skill": name, "code": "DUPLICATE_NAME", "detail": "skill name appears more than once"})

    if args.strict:
        findings.extend(notes)
        notes = []

    findings.sort(key=lambda item: (item["skill"], item["code"], item["detail"]))
    notes.sort(key=lambda item: (item["skill"], item["code"], item["detail"]))
    result = {
        "root": str(root),
        "skills": summary,
        "count": len(summary),
        "findings": findings,
        "notes": notes,
        "ok": not findings,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
