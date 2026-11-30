"""Read-only environment diagnostics for agents (``doctor``)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import time

from errors import ERROR_CODES
from version import CONTRACT_VERSION, STUDIO_VERSION


def _check(identifier, status, detail, *, file=None, suggested_action=None, data=None):
    result = {"id": identifier, "status": status, "detail": str(detail)}
    if file:
        result["file"] = str(file)
    if suggested_action:
        result["suggestedAction"] = suggested_action
    if data:
        result["data"] = data
    return result


def _settings_for(root):
    try:
        from sidecar import project
        selected = project(root)
        return selected, None
    except Exception as error:  # diagnostics must never crash
        return None, error


def diagnose(root=None, strict=False):
    root = Path(root).resolve() if root else None
    checks = []
    checks.append(_check(
        "runtime",
        "ok" if sys.version_info >= (3, 10) else "error",
        f"Python {platform.python_version()} on {platform.platform()}",
        data={"executable": sys.executable, "frozen": bool(getattr(sys, "frozen", False))},
        suggested_action=None if sys.version_info >= (3, 10) else "Use Python 3.10 or newer.",
    ))
    if os.name != "nt":
        checks.append(_check(
            "platform", "warning",
            "DayZ Mod Studio and DayZ Tools are Windows-only; read-only commands still work.",
            suggested_action="Run build/test/model commands on Windows 10/11 x64.",
        ))
    else:
        checks.append(_check("platform", "ok", "Windows"))

    from pipeline import STORE
    try:
        STORE.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=STORE, prefix=".doctor-", delete=True) as stream:
            stream.write(b"ok")
            stream.flush()
        checks.append(_check("state", "ok", f"State directory is writable: {STORE}", file=STORE))
    except OSError as error:
        checks.append(_check("state", "error", f"State directory is not writable: {error}", file=STORE,
                             suggested_action=ERROR_CODES["PERMISSION_DENIED"][2]))

    settings = {}
    if root:
        if not root.is_dir():
            checks.append(_check("project", "error", f"Project directory not found: {root}", file=root,
                                 suggested_action=ERROR_CODES["PROJECT_NOT_FOUND"][2]))
        else:
            selected, error = _settings_for(root)
            if error:
                checks.append(_check("project", "error", f"Could not load project: {error}", file=root,
                                     suggested_action=ERROR_CODES["INTERNAL_ERROR"][2]))
            else:
                settings = selected["settings"]
                configured = selected["configured"]
                checks.append(_check(
                    "project", "ok" if configured else "warning",
                    f"{'Configured' if configured else 'Not configured'} project: {root}",
                    file=root,
                    suggested_action=None if configured else ERROR_CODES["PROJECT_NOT_CONFIGURED"][2],
                    data={"state": str(Path(STORE) / 'projects')},
                ))
                _project_checks(root, settings, checks)
    else:
        checks.append(_check("project", "warning", "No project supplied; run with --project DIR for project checks.",
                             suggested_action="Pass --project to diagnose a specific mod."))

    checks.extend(_environment_checks(settings, root))
    if root and root.is_dir():
        checks.extend(_state_checks(root))

    errors = [item for item in checks if item["status"] == "error"]
    warnings = [item for item in checks if item["status"] == "warning"]
    result = {
        "schemaVersion": "1.0.0",
        "studioVersion": STUDIO_VERSION,
        "contractVersion": CONTRACT_VERSION,
        "root": str(root) if root else None,
        "strict": bool(strict),
        "ok": not errors and not (strict and warnings),
        "summary": {"errors": len(errors), "warnings": len(warnings), "checks": len(checks)},
        "checks": checks,
    }
    return result


def _project_checks(root, settings, checks):
    addons = [line.strip() for line in str(settings.get("addons", "")).splitlines() if line.strip()]
    if not addons:
        checks.append(_check("addons", "error", "No addons configured.", file=root,
                             suggested_action=ERROR_CODES["SOURCES_INVALID"][2]))
        return
    for addon in addons:
        config = (root / addon / "config.cpp").resolve()
        ok = config.is_file() and config.is_relative_to(root)
        checks.append(_check(
            f"addon:{addon}", "ok" if ok else "error",
            f"config.cpp {'found' if ok else 'missing'}: {config}",
            file=config,
            suggested_action=None if ok else ERROR_CODES["SOURCES_INVALID"][2],
        ))


def _environment_checks(settings, root):
    checks = []
    tools = str(settings.get("tools", "")).strip()
    if tools:
        builder = Path(tools) / "Bin/AddonBuilder/AddonBuilder.exe"
        checks.append(_check("tools", "ok" if builder.is_file() else "error",
                             f"AddonBuilder {'found' if builder.is_file() else 'missing'}: {builder}",
                             file=builder,
                             suggested_action=None if builder.is_file() else ERROR_CODES["TOOLS_MISSING"][2]))
        for name in ("DSSignFile", "DSCheckSignatures"):
            tool = Path(tools) / f"Bin/DsUtils/{name}.exe"
            checks.append(_check(f"tool:{name}", "ok" if tool.is_file() else "warning",
                                 f"{name} {'found' if tool.is_file() else 'missing'}: {tool}",
                                 file=tool))
    else:
        checks.append(_check("tools", "warning", "DayZ Tools folder is not configured.",
                             suggested_action=ERROR_CODES["TOOLS_MISSING"][2]))

    for key, exe in (("server", "DayZServer_x64.exe"), ("client", "DayZ_BE.exe")):
        value = str(settings.get(key, "")).strip()
        if not value:
            checks.append(_check(key, "warning", f"{key} folder is not configured.",
                                 suggested_action=f"Set {key} with config --set."))
            continue
        executable = Path(value) / exe
        checks.append(_check(key, "ok" if executable.is_file() else "error",
                             f"{exe} {'found' if executable.is_file() else 'missing'}: {executable}",
                             file=executable,
                             suggested_action=None if executable.is_file() else "Verify the DayZ installation path."))
    server = str(settings.get("server", "")).strip()
    config_name = str(settings.get("config", "serverDZ.cfg")).strip()
    if server and config_name:
        config = Path(server) / config_name
        checks.append(_check("server-config", "ok" if config.is_file() else "warning",
                             f"Server config {'found' if config.is_file() else 'missing'}: {config}",
                             file=config))
    if root:
        try:
            usage = shutil.disk_usage(root)
            free_gb = usage.free / 1024**3
            checks.append(_check("disk", "ok" if free_gb >= 1 else "warning",
                                 f"{free_gb:.1f} GB free on the project volume."))
        except OSError as error:
            checks.append(_check("disk", "warning", f"Could not read disk usage: {error}"))
    try:
        from model_export import blender_path
        blender = blender_path()
        checks.append(_check("blender", "ok", f"Blender found: {blender}", file=blender))
    except Exception as error:
        checks.append(_check("blender", "warning", str(error), suggested_action=ERROR_CODES["BLENDER_MISSING"][2]))
    try:
        from pipeline import steam_installs
        libraries = [str(path) for path in steam_installs()]
        checks.append(_check("steam", "ok" if libraries else "warning",
                             f"Steam libraries: {', '.join(libraries)}" if libraries else "No Steam libraries found."))
    except Exception as error:
        checks.append(_check("steam", "warning", f"Steam discovery failed: {error}"))
    return checks


def _state_checks(root):
    from sidecar import state
    directory = state(root)
    logs = sorted((directory / "logs").glob("*.log")) if (directory / "logs").is_dir() else []
    operations = sorted((directory / "operations").glob("*.json")) if (directory / "operations").is_dir() else []
    builds = sorted((directory / "builds").glob("*/manifest.json")) if (directory / "builds").is_dir() else []
    return [_check("state-project", "ok",
                   f"{len(logs)} logs, {len(operations)} operations, {len(builds)} builds.",
                   file=directory,
                   data={"logs": len(logs), "operations": len(operations), "builds": len(builds)})]


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    result = diagnose(args.project, args.strict)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
