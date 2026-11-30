---
name: dayz-mod-studio-validate
description: "Use when a DayZ mod must be checked before build or test: run `validate`, read the valid/errors/warnings/issues report, and repair config.cpp structure, CfgPatches, classes, requiredAddons, $PBOPREFIX$ and resource paths. Covers strict mode, single-addon scope, and why a clean validation is not a game test."
compatibility: "DayZ Mod Studio 2.4.x with dayz-backend.exe. Read-only and offline; no DayZ Tools, Steam, server or network needed. Python 3.10+ only for the optional report helper."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Validate a mod before build and test

## Purpose

`validate` catches failures that otherwise surface only after a slow
AddonBuilder/game cycle: unbalanced or missing `config.cpp`, absent
`CfgPatches`, duplicate classes, broken `#include`, unknown `requiredAddons`,
missing `.p3d/.paa/.rvmat/.ogg` resources and invalid `$PBOPREFIX$` values.
It is a **structural** check, not a DayZ config interpreter; it does not prove
the mod works in game.

## Activate when

- The user asks to validate, lint, or pre-check a mod before a build.
- A build or server start failed on config, class, dependency, or resource paths.
- A release gate needs a deterministic pass/fail before packaging or publishing.
- Dependency strategy routes to `dayz-mod-studio-dependencies`; runtime failures
  to `dayz-mod-studio-debugging`.

## Run the check

Global flags go before the command. `--project` is optional only when the
current directory is the project.

```powershell
& $backend --project "D:\Mods\MyMod" --json validate
& $backend --project "D:\Mods\MyMod" --json validate --strict
& $backend --project "D:\Mods\MyMod" --json validate --addon addons/Core
& $backend --project "D:\Mods\MyMod" --json validate --addon addons/Core --addon addons/Weapons
```

Read-only, no DayZ Tools. Exit `0` means valid, `1` invalid, `2` argument syntax.
`--addon PATH` is repeatable and limits the run to those addons; collisions are
then checked only among them, so finish with a full-project validation.

## Read the report

With `--json`, keep the last `result` event and read its `value`:

```json
{"valid": false, "strict": false,
 "summary": {"addons": 1, "errors": 1, "warnings": 2, "checks": 3},
 "issues": [{"errorCode": "CONFIG_INVALID", "severity": "error", "stage": "validation",
             "file": "addons/core/config.cpp", "line": 12, "message": "Unbalanced '}'",
             "suggestedAction": "Fix the reported config.cpp line, then run validate again."}]}
```

`valid` is `true` only when there are no `error` issues and, under `--strict`,
no `warning` issues. `summary.checks` counts every issue, and `dependencies[]`
lists the `base`/`server_only` entries the run resolved.

## Fix the first error

Sort issues by file then line, fix the first `error`, rerun, repeat. Do not
rewrite several unrelated files between runs.

| Code | Typical cause | Correct action |
|---|---|---|
| `CONFIG_INVALID` | Unbalanced braces, missing `CfgPatches`, bad `#include`, duplicate class | Fix the reported line; add `CfgPatches`; correct the include; keep one declaration. |
| `PBO_INVALID` | Invalid or conflicting `$PBOPREFIX$`, duplicate PBO name/prefix | One valid prefix per addon; unique names, case-insensitive. |
| `DEPENDENCY_MISSING` | `requiredAddons` or configured dependency unavailable | Add or subscribe to the dependency, or remove the entry. |
| `RESOURCE_MISSING` | `.p3d/.paa/.rvmat` path not found locally | Add the file or fix the path; a dependency may provide it. |

Several checks are intentionally `warning`: duplicate class, unknown
`CfgPatches` list entry, unavailable vanilla-looking `requiredAddons`, missing
resources. `SOURCES_INVALID` means no addon; `PROJECT_NOT_FOUND` a bad path.

## Strict mode policy

- Default: `error` blocks, `warning` is advisory.
- `--strict`: any warning also makes `valid=false` and exits `1`; use it for
  release, publish, and remote-deploy gates.
- Never silence a warning by deleting a correct declaration; fix it, or record
  the decision and keep non-strict only for exploratory runs.
- A strict pass is still structural only; it is not a functional test.

## Check a saved report

```powershell
python scripts/validate_report.py validate.json --strict
```

Accepts a report object or the `validate --json` stream, prints the first
actionable issue with its `suggestedAction`, exits `0`/`1`/`2`. Offline.

## Why a pass is not a game test

- The package still must be built and signed, and a dependency on disk may not
  be loaded by the server.
- Script compile errors, CE/Hive startup and gameplay need a real server test.
- Only a manual in-game check proves behavior.

Read the rubric in [references/validation-rubric.md](references/validation-rubric.md)
before changing validator-specific assumptions.

## Source anchors

- `backend/mod_validator.py` — structural checks, severities, report schema.
- `backend/errors.py` — error catalog, stages, `suggestedAction` text.
- `backend/sidecar.py` — `validate` dispatch, `--strict`/`--addon`, exit code.
