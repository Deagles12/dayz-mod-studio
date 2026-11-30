# Error catalog and evidence map

Use with `triage_logs.py` and the operation report. A matching line is a lead,
not a diagnosis. Codes are stable; human messages are localized.

## Structured fields (first triage axis)

| Field | Meaning | Use |
|---|---|---|
| `errorCode` | Stable machine code from `backend/errors.py`. | Look up the row below before reading prose. |
| `stage` | Layer that failed. | Selects the owning skill and the proving command. |
| `file` / `line` | Offending source or log location. | Open exactly there; the log may normalize text. |
| `severity` | `error` or `warning`. | Warnings do not necessarily fail the command. |
| `suggestedAction` | Product next step. | Follow unless evidence contradicts it. |

Failed operation reports repeat the fields flat (`errorCode`, `stage`, `file`,
`line`, `severity`, `suggestedAction`). `event=error` also carries `error`.

## Stage map

| Stage | Evidence | Proving command |
|---|---|---|
| `arguments` | argparse text, exit 2 | Correct flags; global flags before command. |
| `project` / `settings` | missing project, empty setting | `doctor`, `status`. |
| `sources` / `validation` | addon layout, config.cpp, classes | `validate`. |
| `dependencies` | requiredAddons, base/server_only | `validate`, `status`. |
| `build` / `sign` / `package` | AddonBuilder/DSSign output, manifest | `build`. |
| `install` | target paths, keys, locks, backup | `deploy`. |
| `test` / `server` / `client` | RPT, script log, UDP PID, exit code | `update`, `server status`. |
| `publish` | Steam owner, agreement, EResult | `workshop-check`, `status`. |
| `remote` | SSH/SFTP/systemd checks, staging | `remote-check`, `remote`. |
| `model` | GLB/P3D header, Blender, LOD/texture | `model export`, `model validate`. |
| `texture` | ImageToPAA, format, output magic | `textures`. |
| `logs` | missing or invalid operation log | `logs --list`. |
| `internal` | lock, timeout, permission, I/O | inspect and retry deliberately. |

## Code catalog

| Code | Severity | First check |
|---|---|---|
| `ARGUMENT_INVALID` | error | Flag placement/name; use `--help`. Global flags before command. |
| `PROJECT_NOT_FOUND` | error | `--project` path; resolve absolute. |
| `PROJECT_NOT_CONFIGURED` | error | GUI setup or `config --set addons`. |
| `SETTING_UNKNOWN` | error | `config` key list; do not invent keys. |
| `SETTING_INVALID` | error | Value type/range in `contract --json`. |
| `SOURCES_INVALID` | error | Addon with `config.cpp` and `CfgPatches`. |
| `CONFIG_INVALID` | error | First `file:line` in config.cpp; class/include. |
| `DEPENDENCY_MISSING` | error | `requiredAddons`, installed mod, Workshop ID. |
| `RESOURCE_MISSING` | warning | Referenced file in addon; correct path. |
| `TOOLS_MISSING` | error | `tools` root, AddonBuilder, DsUtils. |
| `SIGNING_REQUIRED` | error | Enable signing; select pair when server verifies. |
| `SIGNING_FAILED` | error | Pair stem, DSSignFile/DSCheckSignatures, Keys folder. |
| `BUILD_FAILED` | error | First AddonBuilder error (see detection below). |
| `PBO_INVALID` | error | Prefix, PBO name, staged inputs, empty output. |
| `PACKAGE_STALE` | error | Sources/settings changed after build; rebuild. |
| `TEST_NOT_READY` | error | Readiness fatal patterns and startup config. |
| `SERVER_NOT_RUNNING` | error | Start with `update`; check server paths. |
| `SERVER_STOP_UNSAFE` | error | Use `server stop`; never force-kill unrelated PIDs. |
| `OPERATION_BUSY` | error | Another operation holds the lock; wait, do not delete. |
| `OPERATION_TIMEOUT` | error | Inspect log; raise timeout only for a slow machine. |
| `PUBLICATION_BLOCKED` | error | `--no-publish`/`DAYZ_STUDIO_NO_PUBLISH` veto; obtain approval. |
| `PUBLICATION_UNCERTAIN` | error | Check Steam item before any retry. |
| `WORKSHOP_INVALID` | error | Item ID, owner SteamID64, DayZ app 221100. |
| `REMOTE_ERROR` | error | `remote-check`: host key, tools, unit, sudo, paths. |
| `REMOTE_UNKNOWN` | error | Inspect remote target/service/staging before retry. |
| `MODEL_INVALID` | error | Re-export or fix the reported LOD/texture in `model validate`. |
| `MODEL_NOT_FOUND` | error | Existing `.p3d`/`.glb` with the right extension. |
| `MODEL_EXPORT_FAILED` | error | Blender log excerpt; fix GLB/material. |
| `BLENDER_MISSING` | error | Install Blender or set `DAYZ_BLENDER`. |
| `P3D_INVALID` | error | MLOD 257, three LODs, P3DM 28.256, limits. |
| `TEXTURE_FAILED` | error | ImageToPAA output; retry failed files only. |
| `LOG_NOT_FOUND` | error | `logs --list`; use an existing operation/build ID. |
| `FILE_NOT_FOUND` | error | Path exists and is inside project/state. |
| `PATH_INVALID` | error | Absolute, not symlink/junction, no overlap. |
| `PERMISSION_DENIED` | error | Close lock holder; writable folder; do not change user. |
| `JSON_INVALID` | error | Fix the first invalid token at `file:line`. |
| `ENCODING_INVALID` | error | Save UTF-8. |
| `DEPENDENCY_PYTHON_MISSING` | error | Install the package in the running interpreter. |
| `INTERNAL_ERROR` | error | Retry with `--json --verbose`; attach log/contract. |

## Readiness fatal patterns

The app fails readiness on newly appended game logs containing:

- `[Server] :: termination in:`;
- `Virtual Machine Exception`;
- can't/cannot compile, compilation failed, error compiling;
- missing addons, requires addon;
- cannot load mission;
- corrupt/damaged/failed storage, persistence or save.

Open the exact file/line. Engineering console, RPT and script logs differ.

## AddonBuilder exit-zero errors

Build failure is not only a non-zero exit. The gate also scans output for
`[ERROR]`, `error:`/`error!`, `error 123`, `build failed` (case-insensitive).

## Log precedence

1. Operation report `errorCode`/`stage`.
2. Operation log around that point.
3. Server console.
4. RPT (engine).
5. `script*.log` / `error*.log` (Enforce).

Only logs appended after the test baseline count for readiness. A fresh profile
directory is stronger evidence than a reused one.

## triage_logs.py

- Read-only; caps the read window at 2 MiB of the newest bytes.
- Recognizes structured `errorCode` JSON lines plus text patterns.
- Prints file, line, category, redacted text and advice; exits 1 on error-like
  findings, 2 when no readable input exists.
- Treat line numbers relative to the read window as hints.

Source anchors: `backend/errors.py`, `backend/pipeline.py`,
`backend/test_workflow.py`, `scripts/triage_logs.py`.
