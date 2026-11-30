---
name: dayz-mod-studio-dependencies
description: "Use when a DayZ mod must load other mods: decide between requiredAddons in config.cpp and the base/server_only settings, resolve installed folders or Workshop IDs, and diagnose missing or conflicting dependencies, missing PBOs, and bikey conflicts reported by `validate` and `doctor`."
compatibility: "DayZ Mod Studio 2.4.x with dayz-backend.exe. Read-only analysis; no Steam login, server start or network. Needs the configured server/client folders or Steam Workshop content for local resolution. Python 3.10+ only for the offline checker."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Resolve dependencies, addons and keys

## Purpose

A mod fails at server start when a dependency is declared but not loaded, loaded
but unlisted, or listed twice with different content. Four different things are
called "a dependency"; this separates them with a deterministic offline check.

## Activate when

- The mod needs another mod at runtime, a class/resource comes from one, or
  `validate` reports `DEPENDENCY_MISSING` / `doctor` a missing root.
- The user asks about Workshop IDs, `base`, `server_only`, load order, or keys.
- The server starts but reports a missing addon or signature problem.

Class/name verification routes to `dayz-mod-studio-vanilla-api`, startup
evidence to `dayz-mod-studio-testing`.

## Four things called a dependency

| Concept | Declared in | Consumed by | Failure when wrong |
|---|---|---|---|
| `requiredAddons` | `config.cpp` of the addon that declares/uses classes | Config load and validator | Missing addon at start; `DEPENDENCY_MISSING` warning |
| `base` | Project setting, newline-separated | Client and server mod list | Mod loads alone; class paths break |
| `server_only` | Project setting, newline-separated | Server mod list only | Client leaks a server-only mod, or server misses one |
| Parent PBO | Other addons in this project | Cross-addon resource and class paths | Included in package but not requested by consumer |

`requiredAddons` is a **contract between PBOs**; `base` and `server_only` are
**launch arguments** Studio builds from settings. Neither replaces the other:
declaring an addon does not load it, and listing `base` does not satisfy config.

## Entry forms

A `base` or `server_only` line is one of:

- A folder name relative to the server or client root, e.g. `@CF` or
  `@MyDependency`; the server root is tried first, then the client root.
- A Workshop ID, `123456789` or `workshop:123456789`, resolved under
  `steamapps/workshop/content/221100/<id>` for each Steam library.

A resolved folder must contain at least one `Addons/*.pbo`. A folder that
exists but is empty of PBOs is not a usable dependency.

## What Studio reports

`validate` emits `DEPENDENCY_MISSING` twice, with different severity:

- `error` for a configured `base`/`server_only` row that is missing or has no
  `Addons/*.pbo`; `details` carries `entry`, `kind`, `available`, `path`.
- `warning` for a `requiredAddons` name that is neither vanilla-looking nor
  available through `addons`, `base` or `server_only`; `details` lists the
  available names.

`doctor` checks the environment, not dependency internals: project config, the
DayZ Tools marker, server/client executables, the config file, disk, Blender
and Steam libraries. Use it to prove roots are real before blaming an entry.

## Detect conflicts

- **Missing PBO**: folder present, no `Addons/*.pbo`; point at the installed mod.
- **Name or prefix collision**: two checked addons produce the same PBO name or
  `$PBOPREFIX$`. `validate` reports `PBO_INVALID`.
- **Key conflict**: two dependencies ship a `Keys/*.bikey` with the same name
  but different content. The local test refuses to run; never average them out.
- **Workshop for local test**: a test mods folder inside Steam Workshop is
  rejected. Steam owns that content.
- **Semicolon or overlap**: a path with `;` or an install target inside the
  source project is rejected.

## Fix order

1. Subscribe/download the Workshop item or install the mod folder.
2. Verify the folder contains `Addons/*.pbo` and, if signed, `Keys/*.bikey`.
3. Add the correct `requiredAddons` value on the addon that declares or uses
   the class.
4. Add `base` or `server_only` only if the mod must be loaded by the server.
5. Rerun `validate`, then `doctor`, then a local test.

Never silence `DEPENDENCY_MISSING` by deleting a real entry or copying a key.

## Check a list offline

```powershell
python scripts/deps_check.py --server "D:\Steam\steamapps\common\DayZServer" --entry "@CF"
python scripts/deps_check.py --server "D:\DayZServer" --client "D:\DayZ" --entry 1559212036 --workshop "D:\Steam\steamapps\workshop\content\221100" --require-keys
```

The helper verifies existence, `Addons/*.pbo`, optional keys, and duplicate key
names with different content. Exit `0` usable, `1` problem, `2` bad arguments.

Read the full matrix in
[references/dependency-resolution-matrix.md](references/dependency-resolution-matrix.md).

## Source anchors

- `backend/mod_validator.py` — dependency rows, `requiredAddons`, collisions.
- `backend/diagnostics.py` — `doctor` environment checks.
- `backend/test_workflow.py` — Workshop lookup, key conflicts, rejected paths.
- `backend/pipeline.py` — `base`/`server_only` defaults and install detection.
