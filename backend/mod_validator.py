"""Offline Mod Validator for DayZ addons.

This is intentionally structural, not a DayZ config interpreter.  It catches
the failures that otherwise only appear after a slow AddonBuilder/game cycle:

* missing or unbalanced config.cpp;
* missing CfgPatches and unknown classes declared in CfgPatches lists;
* duplicate class names and missing #include files;
* requiredAddons that are neither vanilla nor available locally;
* missing .p3d/.paa/.rvmat/.ogg resources referenced by config.cpp;
* invalid or conflicting $PBOPREFIX$ values.

Every issue is emitted with the same structured fields as CLI errors so an
agent can fix the first error and re-run the validator deterministically.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from errors import ERROR_CODES

RESOURCE_SUFFIXES = (
    ".p3d", ".paa", ".rvmat", ".ogg", ".wav", ".ptc", ".emat", ".layout",
    ".fxy", ".lip", ".rtm", ".bikb", ".anm",
)
CLASS_PATCHES_LISTS = ("units", "weapons", "magazines", "worlds")
VANILLA_PREFIXES = ("DZ_", "dz_", "DayZ", "dayz")

_CLASS = re.compile(r"\bclass\s+([A-Za-z_]\w*)\s*(?::\s*([A-Za-z_]\w*))?", re.I)
_INCLUDE = re.compile(r'(?m)^\s*#include\s+["<]([^">]+)[">]')
_REQUIRED = re.compile(r"requiredAddons\s*\[\s*\]\s*=\s*\{([^}]*)\}", re.I | re.S)
_STRING = re.compile(r'"([^"\r\n]*)"')
_RESOURCE = re.compile(
    r'"([^"\r\n]+\.(?:' + "|".join(item.lstrip(".") for item in RESOURCE_SUFFIXES) + r'))"',
    re.I,
)
_RVMAT_TEXTURE = re.compile(r'(?im)^\s*(?:texture|stage\d*|tex)\s*=\s*"([^"]+)"')


def _issue(code, message, *, file=None, line=None, severity=None, details=None):
    if code not in ERROR_CODES:
        raise ValueError(code)
    return {
        "errorCode": code,
        "stage": "validation",
        "severity": severity or ERROR_CODES[code][0],
        "message": str(message),
        "file": str(file) if file else None,
        "line": int(line) if line else None,
        "suggestedAction": ERROR_CODES[code][2],
        **({"details": details} if details else {}),
    }


def _line(text, offset):
    return text.count("\n", 0, offset) + 1


def strip_comments(text):
    """Remove // and /* */ comments without touching quoted strings."""
    out = []
    index = 0
    quote = None
    while index < len(text):
        char = text[index]
        nxt = text[index + 1] if index + 1 < len(text) else ""
        if quote:
            out.append(char)
            if char == "\\" and index + 1 < len(text):
                out.append(nxt)
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if char in "\"'":
            quote = char
            out.append(char)
            index += 1
            continue
        if char == "/" and nxt == "/":
            while index < len(text) and text[index] not in "\r\n":
                index += 1
            continue
        if char == "/" and nxt == "*":
            end = text.find("*/", index + 2)
            if end < 0:
                out.append("\n" * text.count("\n", index))
                break
            out.append("\n" * text.count("\n", index, end + 2))
            index = end + 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _balance(text, path):
    pairs = {"{": "}", "(": ")", "[": "]"}
    stack = []
    quote = None
    for index, char in enumerate(text):
        if quote:
            if char == quote and (index == 0 or text[index - 1] != "\\"):
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char in pairs:
            stack.append((char, index))
        elif char in pairs.values():
            if not stack or pairs[stack[-1][0]] != char:
                return [_issue("CONFIG_INVALID",
                               f"Unbalanced '{char}' in {path.name}.",
                               file=path, line=_line(text, index))]
            stack.pop()
    if stack:
        char, index = stack[-1]
        return [_issue("CONFIG_INVALID",
                       f"Unclosed '{char}' in {path.name}.",
                       file=path, line=_line(text, index))]
    return []


def _classes(text, path):
    seen = {}
    issues = []
    for match in _CLASS.finditer(text):
        name = match.group(1)
        key = name.casefold()
        if key in seen:
            issues.append(_issue(
                "CONFIG_INVALID",
                f"Class '{name}' is declared more than once in {path.name}.",
                file=path, line=_line(text, match.start()), severity="warning",
                details={"firstLine": seen[key]},
            ))
        else:
            seen[key] = _line(text, match.start())
    return seen, issues


def _read_config(path, root, depth=0, visited=None):
    """Return aggregated config facts for path and its #include graph."""
    visited = visited if visited is not None else set()
    resolved = path.resolve()
    if resolved in visited:
        return {"files": [], "classes": {}, "requires": set(), "resources": [], "issues": [],
                "cfgpatches": False}
    visited.add(resolved)
    if depth > 8:
        return {"files": [], "classes": {}, "requires": set(), "resources": [], "issues": [
            _issue("CONFIG_INVALID", "config.cpp include depth exceeds 8.", file=path)
        ], "cfgpatches": False}

    text = path.read_text(encoding="utf-8-sig", errors="replace")
    clean = strip_comments(text)
    facts = {"files": [str(path)], "classes": {}, "requires": set(), "resources": [],
             "issues": _balance(clean, path), "cfgpatches": bool(re.search(r"\bclass\s+CfgPatches\b", clean, re.I))}
    classes, class_issues = _classes(clean, path)
    facts["classes"].update(classes)
    facts["issues"].extend(class_issues)

    for match in _REQUIRED.finditer(clean):
        facts["requires"].update(_STRING.findall(match.group(1)))
    for match in _RESOURCE.finditer(clean):
        facts["resources"].append((match.group(1), path, _line(clean, match.start())))

    for match in _INCLUDE.finditer(clean):
        target = match.group(1).replace("\\", "/")
        include = (path.parent / target).resolve()
        if not include.is_file():
            facts["issues"].append(_issue(
                "CONFIG_INVALID",
                f"Included file not found: {match.group(1)}",
                file=path, line=_line(clean, match.start()),
            ))
            continue
        child = _read_config(include, root, depth + 1, visited)
        facts["files"].extend(child["files"])
        for name, line in child["classes"].items():
            if name in facts["classes"]:
                facts["issues"].append(_issue(
                    "CONFIG_INVALID",
                    f"Class '{name}' is declared in both the parent and {include.name}.",
                    file=include, line=line, severity="warning",
                    details={"firstLine": facts["classes"][name]},
                ))
        facts["classes"].update(child["classes"])
        facts["requires"].update(child["requires"])
        facts["resources"].extend(child["resources"])
        facts["issues"].extend(child["issues"])
        facts["cfgpatches"] = facts["cfgpatches"] or child["cfgpatches"]
    return facts


def _cfgpatches_lists(text):
    """Extract class names named by CfgPatches units/weapons/magazines/worlds."""
    result = {}
    for name in CLASS_PATCHES_LISTS:
        match = re.search(rf"\b{name}\s*\[\s*\]\s*=\s*\{{([^}}]*)\}}", text, re.I | re.S)
        if match:
            result[name] = _STRING.findall(match.group(1))
    return result


def _prefix(addon):
    marker = addon / "$PBOPREFIX$"
    if marker.is_file():
        return marker.read_text(encoding="utf-8-sig", errors="replace").strip()
    return ""


def _resolve_resource(value, addon, root, prefixes):
    raw = value.replace("/", "\\").strip()
    if not raw or raw.startswith(("http://", "https://")):
        return True
    candidates = []
    relative = raw.lstrip("\\")
    if raw.startswith("\\"):
        parts = relative.split("\\", 1)
        for prefix in prefixes:
            if len(parts) == 2 and prefix and parts[0].casefold() == prefix.casefold():
                candidates.append(addon / parts[1])
                candidates.append(root / relative)
                break
        candidates.extend((addon / relative, root / relative))
    else:
        candidates.append(addon / relative)
        candidates.append(root / relative)
    for candidate in candidates:
        try:
            if candidate.resolve().is_file():
                return True
        except OSError:
            continue
    return False


def _dependency_rows(settings, root):
    rows = []
    if not settings:
        return rows
    server = Path(settings.get("server") or "") if settings.get("server") else None
    client = Path(settings.get("client") or "") if settings.get("client") else None
    for key in ("base", "server_only"):
        for entry in str(settings.get(key, "")).splitlines():
            entry = entry.strip()
            if not entry:
                continue
            row = {"entry": entry, "kind": key, "available": False, "path": None, "error": None}
            path = None
            if re.fullmatch(r"(?:workshop:)?\d+", entry, re.I):
                from test_workflow import workshop_locations
                number = entry.split(":")[-1]
                path = next((location / number for location in workshop_locations()
                             if (location / number).is_dir()), None)
            else:
                for base in (server, client):
                    if base and (base / entry).is_dir():
                        path = base / entry
                        break
                path = path or (server / entry if server else None)
            if path is None or not path.is_dir():
                row["error"] = "Dependency folder not found."
            elif not any((path / "Addons").glob("*.pbo")):
                row["error"] = "Dependency contains no Addons/*.pbo files."
            else:
                row.update(available=True, path=str(path.resolve()))
            rows.append(row)
    return rows


def _scan_rvmat(path, root, addon, prefixes, issues):
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return
    clean = strip_comments(text)
    for match in _RVMAT_TEXTURE.finditer(clean):
        value = match.group(1)
        if value.lower().endswith((".paa", ".tga", ".png")):
            if not _resolve_resource(value, addon, root, prefixes):
                issues.append(_issue(
                    "RESOURCE_MISSING",
                    f"Texture referenced by {path.name} was not found: {value}",
                    file=path, line=_line(clean, match.start()),
                ))


def validate_addon(root, addon, settings=None, dependency_rows=None):
    root = Path(root).resolve()
    addon = (root / addon).resolve()
    issues = []
    report = {"path": str(addon.relative_to(root)) if addon.is_relative_to(root) else str(addon),
              "config": None, "prefix": _prefix(addon), "classes": 0,
              "requiredAddons": [], "resources": 0, "files": []}
    if not addon.is_dir():
        issues.append(_issue("SOURCES_INVALID", f"Addon folder not found: {addon}", file=addon))
        report["issues"] = issues
        return report
    config = addon / "config.cpp"
    report["config"] = str(config)
    if not config.is_file():
        issues.append(_issue("SOURCES_INVALID", f"config.cpp not found in {addon.name}.", file=addon))
        report["issues"] = issues
        return report

    facts = _read_config(config, root)
    issues.extend(facts["issues"])
    report["classes"] = len(facts["classes"])
    report["files"] = sorted(set(facts["files"]))
    report["requiredAddons"] = sorted(facts["requires"])
    report["resources"] = len(facts["resources"])
    if not facts["cfgpatches"]:
        issues.append(_issue("CONFIG_INVALID", "config.cpp has no CfgPatches class.", file=config, line=1))

    prefixes = {addon.name, report["prefix"]} - {""}
    declared = report["prefix"]
    configured = str((settings or {}).get("prefix", "")).strip()
    if declared and (not re.fullmatch(r"[A-Za-z0-9_\\-]+", declared) or declared.startswith("\\")
                     or declared.endswith("\\")):
        issues.append(_issue("PBO_INVALID", f"Invalid $PBOPREFIX$ value: {declared}", file=addon / "$PBOPREFIX$"))
    if configured and declared and configured.casefold() != declared.casefold():
        issues.append(_issue(
            "PBO_INVALID",
            f"Configured prefix '{configured}' differs from $PBOPREFIX$ '{declared}'.",
            file=addon / "$PBOPREFIX$",
        ))

    # CfgPatches lists must point at classes declared by this addon.
    text = strip_comments(config.read_text(encoding="utf-8-sig", errors="replace"))
    known = {name.casefold() for name in facts["classes"]}
    for field, names in _cfgpatches_lists(text).items():
        for name in names:
            if name.casefold() not in known:
                issues.append(_issue(
                    "CONFIG_INVALID",
                    f"CfgPatches {field}[] references unknown class '{name}'.",
                    file=config, severity="warning",
                ))

    # Required addons: vanilla prefixes and locally available addons are fine.
    available = set()
    for item in (settings or {}).get("addons", "").splitlines():
        item = item.strip()
        if item:
            available.add(Path(item).name.casefold())
            available.add(_prefix((root / item)).casefold())
    for row in dependency_rows or []:
        if row.get("available"):
            available.add(Path(row["entry"]).name.casefold())
            available.add(Path(row["path"]).name.casefold())
            available.add(_prefix(Path(row["path"])).casefold())
    for dependency in sorted(facts["requires"]):
        if dependency.casefold() in available:
            continue
        if any(dependency.startswith(prefix) for prefix in VANILLA_PREFIXES):
            continue
        issues.append(_issue(
            "DEPENDENCY_MISSING",
            f"requiredAddons entry '{dependency}' is not available in this project or its configured dependencies.",
            file=config, severity="warning",
            details={"requiredAddon": dependency, "available": sorted(filter(None, available))},
        ))

    # Resource paths. Vanilla paths are expected to be absent; only warn.
    for value, source, line in facts["resources"]:
        if not _resolve_resource(value, addon, root, prefixes):
            issues.append(_issue(
                "RESOURCE_MISSING",
                f"Resource not found locally: {value}",
                file=source, line=line,
                details={"resource": value, "note": "A dependency may provide this path; verify it at runtime."},
            ))
            if value.lower().endswith(".rvmat"):
                continue
        elif value.lower().endswith(".rvmat"):
            candidate = next((path for path in (addon / value.replace("/", "\\").lstrip("\\"),
                                                root / value.replace("/", "\\").lstrip("\\"))
                              if path.is_file()), None)
            if candidate:
                _scan_rvmat(candidate, root, addon, prefixes, issues)
    report["issues"] = issues
    return report


def validate_mod(root, addons=None, settings=None, strict=False):
    root = Path(root).resolve()
    settings = settings or {}
    if not root.is_dir():
        issue = _issue("PROJECT_NOT_FOUND", f"Project directory not found: {root}", file=root)
        return _report(root, [issue], [], [], strict)
    if addons is None:
        configured = str(settings.get("addons", "")).strip()
        addons = [line.strip() for line in configured.splitlines() if line.strip()] if configured else []
        if not addons:
            from pipeline import discover
            addons = discover(root)
    addons = [str(item) for item in addons]
    if not addons:
        issue = _issue("SOURCES_INVALID",
                       "No addon with config.cpp and CfgPatches was found.",
                       file=root)
        return _report(root, [issue], [], [], strict)
    dependency_rows = _dependency_rows(settings, root)
    reports = [validate_addon(root, addon, settings, dependency_rows) for addon in addons]
    issues = []
    for item in reports:
        issues.extend(item["issues"])

    # Cross-addon PBO name/prefix collisions.
    names, prefixes = {}, {}
    for item in reports:
        name = Path(item["path"]).name.casefold()
        prefix = (item["prefix"] or name).casefold()
        if name in names:
            issues.append(_issue("PBO_INVALID", f"Duplicate addon/PBO name: {name}", file=Path(item["path"])))
        names[name] = item["path"]
        if prefix in prefixes:
            issues.append(_issue("PBO_INVALID", f"Duplicate PBO prefix: {item['prefix'] or name}",
                                 file=Path(item["path"])))
        prefixes[prefix] = item["path"]

    for row in dependency_rows:
        if row.get("error"):
            issues.append(_issue(
                "DEPENDENCY_MISSING",
                f"Dependency '{row['entry']}' is unavailable: {row['error']}",
                file=root, severity="error",
                details=row,
            ))
    return _report(root, issues, reports, dependency_rows, strict)


def _report(root, issues, addons, dependencies, strict):
    errors = [item for item in issues if item["severity"] == "error"]
    warnings = [item for item in issues if item["severity"] == "warning"]
    valid = not errors and not (strict and warnings)
    return {
        "schemaVersion": "1.0.0",
        "root": str(root),
        "valid": valid,
        "strict": bool(strict),
        "summary": {
            "addons": len(addons),
            "errors": len(errors),
            "warnings": len(warnings),
            "checks": len(issues),
        },
        "addons": addons,
        "dependencies": dependencies,
        "issues": issues,
    }


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--addon", action="append", dest="addons")
    args = parser.parse_args(argv)
    result = validate_mod(Path(args.root), args.addons, {}, args.strict)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
