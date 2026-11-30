#!/usr/bin/env python3
"""Print the first actionable issue from a saved `validate --json` report.

The input may be the plain report object or the newline-delimited JSON stream
produced by ``dayz-backend.exe --json validate``. The helper is offline,
deterministic, and uses only the Python standard library.

Exit codes:
  0  no actionable issue (the report passes for the selected policy)
  1  an actionable issue exists; the first one was printed
  2  the input is missing, unreadable, or not a validate report
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}
TERMINAL = {"result", "error"}


def _report_from_event(event: dict) -> dict:
    """Normalise a JSONL terminal event into a report-shaped mapping."""
    if event.get("event") == "error":
        issue = {key: event.get(key) for key in
                 ("errorCode", "stage", "severity", "message", "file", "line", "suggestedAction")}
        issue["severity"] = issue.get("severity") or "error"
        return {"valid": False, "issues": [issue], "summary": {}}
    value = event.get("value")
    if isinstance(value, dict):
        return value
    raise ValueError("result event has no object value")


def load_report(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    stripped = text.lstrip()
    if not stripped:
        raise ValueError("file is empty")
    try:
        loaded = json.loads(stripped)
    except json.JSONDecodeError:
        loaded = None
    if isinstance(loaded, dict):
        return _unwrap(loaded)

    report = None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"line {number} is not JSON: {error.msg}") from error
        if isinstance(event, dict) and event.get("event") in TERMINAL:
            report = _report_from_event(event)
    if report is None:
        raise ValueError("no result/error event found in the JSONL stream")
    return _unwrap(report)


def _unwrap(data: dict) -> dict:
    if isinstance(data.get("issues"), list):
        return data
    if isinstance(data.get("value"), dict) and isinstance(data["value"].get("issues"), list):
        return data["value"]
    raise ValueError("object has no issues[] list; is this a validate report?")


def issues_of(report: dict) -> list[dict]:
    return [item for item in report.get("issues", []) if isinstance(item, dict)]


def actionable(report: dict, strict: bool) -> list[dict]:
    selected = [
        item for item in issues_of(report)
        if item.get("severity") == "error" or (strict and item.get("severity") == "warning")
    ]
    selected.sort(key=lambda item: (
        SEVERITY_RANK.get(str(item.get("severity")), 9),
        str(item.get("file") or ""),
        int(item.get("line") or 0),
        str(item.get("errorCode") or ""),
        str(item.get("message") or ""),
    ))
    return selected


def counts(report: dict) -> tuple[int, int]:
    issues = issues_of(report)
    errors = sum(1 for item in issues if item.get("severity") == "error")
    warnings = sum(1 for item in issues if item.get("severity") == "warning")
    return errors, warnings


def location(issue: dict) -> str:
    where = str(issue.get("file") or "<project>")
    if issue.get("line"):
        where = f"{where}:{issue['line']}"
    return where


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 nothing actionable, 1 issue printed, 2 bad input.",
    )
    parser.add_argument("report", help="Saved validate report (JSON or JSONL)")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as actionable")
    parser.add_argument("--json", action="store_true", help="Print machine-readable summary")
    args = parser.parse_args(argv)

    path = Path(args.report).expanduser()
    if not path.is_file():
        print(f"validate_report: no such file: {path}", file=sys.stderr)
        return 2
    try:
        report = load_report(path)
    except (OSError, ValueError) as error:
        print(f"validate_report: {error}", file=sys.stderr)
        return 2

    errors, warnings = counts(report)
    selected = actionable(report, args.strict)

    if args.json:
        print(json.dumps({
            "strict": args.strict,
            "valid": not selected,
            "errors": errors,
            "warnings": warnings,
            "actionable": len(selected),
            "firstIssue": selected[0] if selected else None,
        }, indent=2, ensure_ascii=False))
        return 1 if selected else 0

    verdict = "valid" if not selected else "invalid"
    print(f"{verdict} · {errors} errors · {warnings} warnings · strict={str(args.strict).lower()}")
    if not selected:
        print("no actionable issue")
        if warnings:
            print("warnings remain; rerun with --strict for a release gate")
        return 0

    issue = selected[0]
    print(f"{str(issue.get('severity') or 'error').upper()} {issue.get('errorCode') or 'UNKNOWN'} · {location(issue)}")
    print(f"  {issue.get('message') or '(no message)'}")
    if issue.get("suggestedAction"):
        print(f"  fix: {issue['suggestedAction']}")
    if len(selected) > 1:
        print(f"  {len(selected) - 1} more actionable issue(s) follow in the report")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
