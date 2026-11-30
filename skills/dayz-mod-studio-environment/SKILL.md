---
name: dayz-mod-studio-environment
description: "Use when finding or verifying a DayZ Mod Studio installation, its dayz-backend, DayZ Tools, server, client, project root, state directory and settings. Run before any build, deploy, test, Workshop, texture, model or remote operation, or when a project is not configured."
compatibility: "Windows 10/11. Studio 2.4.0 with its bundled Python CLI. The read-only finder script needs Python 3.10+."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Environment and project discovery

## Purpose

Establish the real installation and project context before touching a mod.
Portable copies are common, machine state is not beside the executable, and
`--recent` is scoped to one installation. Guessing paths causes wrong builds.

Constants and the safety list live in
[`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user says "use DayZ Mod Studio" but no executable path is known.
- The backend is missing, the app is portable, multiple copies exist, or
  `--recent` points to nothing.
- A build/test fails because tools, server, client, project or addons are
  unresolved.
- The user wants to inspect readiness or configure a project without changing code.

Do not use this skill to build or deploy; route onward once context is known.

## Dependencies

- Windows 10/11 for the app.
- `dayz-mod-studio.exe` and normally `dayz-backend.exe` beside it.
- DayZ Tools for build/sign/textures; DayZ Server and client for tests.
- Python 3.10+ only for the helper scripts.

## Procedure

### 1. Locate the app

```powershell
python scripts/find_studio.py --json
python scripts/find_studio.py --json --search-root "D:\Portable" --project "D:\Mods\MyMod"
```

Prefer an explicit path from the user. The finder checks environment
variables, `PATH`, App Paths, uninstall entries, common portable locations and
only then a bounded walk. It is read-only.

Select a copy only if the backend exists beside it, `--help` runs, and it is
the copy the user expects. If several copies exist, ask; do not silently merge
their recent projects.

### 2. Verify the CLI and diagnose

```powershell
& $backend --help
& $backend --json contract
& $backend --project "D:\Mods\MyMod" --json doctor
& $backend --project "D:\Mods\MyMod" --json status
```

`doctor` is read-only and reports Python, state, tools, server, client, server
config, Blender, Steam, disk and project checks. Use `doctor --strict` in CI or
when a warning must block. `status` adds builds, checks, publication, remote
selection, backups and logs.

A clean `--help` proves only that the parser starts. It does not prove DayZ
Tools, Steam or the project are ready.

### 3. Locate DayZ content

| Component | Marker |
|---|---|
| DayZ Tools | `Bin/AddonBuilder/AddonBuilder.exe` |
| DayZ Server | `DayZServer_x64.exe` |
| DayZ client | `DayZ_BE.exe` |

A configured path is accepted only if its marker exists; otherwise Studio falls
back to Steam library detection. Do not move or modify the DayZ installation
and do not infer a server path from the client path.

### 4. Resolve the project

Use, in order: an absolute path from the user; `--recent`; the current directory
only when the user works there intentionally.

A project needs an addon folder with `config.cpp` containing `CfgPatches` or an
`#include`; optional `mod.cpp`, `$PBOPREFIX$`, and no links/junctions. Discovery
ignores build, backup, test, tool, output, asset, mission, hidden and `@`
directories and descends fewer than five levels.

```powershell
& $backend --project "D:\Mods\MyMod" --json config
& $backend --project "D:\Mods\MyMod" --json validate
```

### 5. Read state

State root, layout, project-state key and file names are documented in
[`references/paths-and-state.md`](references/paths-and-state.md). Treat failed
`checks[]` entries as blockers for the matching operation. Do not delete state
to "fix" a check.

### 6. Configure only through real keys

```powershell
& $backend --project "D:\Mods\MyMod" --json config --get tools
& $backend --project "D:\Mods\MyMod" --json config `
  --set tools "D:\Steam\steamapps\common\DayZ Tools" `
  --set server "D:\Steam\steamapps\common\DayZServer" --set addons "addons/Core"
```

Keys must exist; booleans accept only `true`/`false`; other values are strings;
validation precedes saving; `--get` and `--set` are exclusive. Full list:
[`references/settings.md`](references/settings.md).

### 7. Verify

Rerun `doctor` and `status`. Report selected paths, project root, failing checks
in the app's words, and whether the requested command is now safe.

Common errors (`PROJECT_NOT_FOUND`, `PROJECT_NOT_CONFIGURED`, `SETTING_UNKNOWN`,
`TOOLS_MISSING`, link/addon failures), portable-copy and `environment_override`
cases are in [`references/paths-and-state.md`](references/paths-and-state.md).

## Safety and limitations

- Discovery is read-only; it does not save settings or touch the project.
- Do not scan all of `C:\` or a network share without consent.
- Never delete state or keys to bypass a check; redact private paths and tokens.
- The app is Windows-only; finding files on Linux does not make it runnable.
- Anchors: `backend/sidecar.py`, `pipeline.py`, `diagnostics.py`.
