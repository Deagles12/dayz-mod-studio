---
name: dayz-mod-studio-debugging
description: "Use when a Studio command fails, exits non-zero, or a local test never becomes ready. Triage by the structured fields errorCode, stage, file, line, severity and suggestedAction, read operation and profile logs, and route the minimal fix to the owning skill."
compatibility: "Windows 10/11. Studio 2.4.0. Read-only triage; reproducing a failure may run build, test or doctor commands. Logs can contain secrets and player data."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Debugging and structured error triage

## Purpose

Find the **first** failing stage and fix it there. Studio 2.4.0 turns every
failure into data: `errorCode`, `stage`, `file`, `line`, `severity`,
`suggestedAction`. Start from those fields, not the last human line. Shared
constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- A command exits non-zero, reports `status=failed`, or emits `event=error`.
- A test server never becomes ready or dies after starting.
- The user shares a log/error and asks what to fix.

Code fixes belong to the owning skill; this skill locates and classifies only.

## Triage order

1. **Structured fields first.** `stage` names the layer; `file`/`line` name the
   source; `suggestedAction` is the product's next step.
2. **Operation report.** `history` returns up to 20 reports: `action`, `status`,
   `phase`, `built`, `signed`, `installed`, `serverReady`, `clientLaunched`.
3. **Operation log.** `logs --list`, then `logs --operation ID --tail N`.
4. **Engine evidence.** RPT, `script*.log`, `error*.log`; only lines appended
   after the test baseline count for readiness.
5. **Exit code.** Exit 1 can carry a useful `result`; exit 2 is argument syntax.

Codes, stages and readiness map: [`references/error-catalog.md`](references/error-catalog.md).

## Procedure

### 1. Capture the failing command

```powershell
& $backend --project "D:\Mods\MyMod" --json logs --list
```

Global flags go before the command. Reproduce once with `--json` and keep the JSONL.

### 2. Read the structured failure

- `errorCode` is the stable key; look it up before reading prose.
- `stage` selects the layer and owning skill; the catalog lists every value.
- `file`/`line` point at config.cpp, a PBO input, a model or a log source.
- `severity=warning` may not fail the command; `error` does.
- Do not call a late client error a build failure if `built=true` and
  `serverReady=true`.

### 3. Read the matching log

```powershell
& $backend --project "D:\Mods\MyMod" --json logs --operation 20261130-120000-aaaaaaaa --tail 200
python scripts/triage_logs.py --profile-dir "D:\DayZServer\profiles" --json
```

The helper is read-only, prints line numbers, recognizes structured `errorCode`
events and exits 1 on error-like findings. It is a filter, not proof.

### 4. Fix at the right layer

- `SOURCES_INVALID`/`CONFIG_INVALID`/`DEPENDENCY_MISSING`: fix layout,
  `config.cpp`, `CfgPatches` and `requiredAddons`, not load order.
- `TOOLS_MISSING`/`SIGNING_FAILED`: real Tools root, matching key pair; never
  disable signing to hide a source error.
- `BUILD_FAILED`/`PBO_INVALID`/`PACKAGE_STALE`: first AddonBuilder error; rebuild.
- `TEST_NOT_READY`: fix the first fatal line; raising `timeout` is not a fix.
- `SERVER_STOP_UNSAFE`/`OPERATION_BUSY`: stop only Studio PIDs; never `taskkill`
  or delete the lock. `PUBLICATION_BLOCKED`: respect the veto; inspect Steam.

### 5. Verify

Rerun the smallest proving command: `doctor`/`status` for config, `validate` for
source, `build` for package, `deploy` for install, `update` for startup, and
`model validate` for a model. A fix is verified only when that stage passes.

## High-frequency signatures

| Field | Pattern | First move |
|---|---|---|
| `BUILD_FAILED` | AddonBuilder error, empty PBO | Open log; fix first build error. |
| `PACKAGE_STALE` | sources changed after build | Rebuild, then deploy. |
| `TEST_NOT_READY` | no CE/Hive init, timeout, UDP busy | Read RPT/script tail; fix startup. |
| `MODEL_INVALID` | bad P3D LOD/texture | Re-export; run `model validate`. |
| `TEXTURE_FAILED` | ImageToPAA error | Retry failed files after fixing input. |
| `REMOTE_UNKNOWN` | SSH timeout, exit 255 | Inspect the host before retrying. |

## Safety

- Logs may contain passwords, Steam IDs, IPs and player data; redact when sharing.
- Do not disable signing, skip validation or delete targets to mask a failure.
- `server stop` only stops Studio-owned PIDs. Never kill unrelated DayZ processes.
- Do not publish or deploy to production without explicit approval.
- Do not claim a root cause without evidence from the failing stage.

## Source anchors

- `backend/errors.py` — codes, stages, severity, suggested actions.
- `backend/sidecar.py`, `backend/pipeline.py`, `backend/test_workflow.py`;
  [`references/error-catalog.md`](references/error-catalog.md), `scripts/triage_logs.py`.
