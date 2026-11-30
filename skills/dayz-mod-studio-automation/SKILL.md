---
name: dayz-mod-studio-automation
description: "Use when running a bounded autonomous DayZ Mod Studio loop: discover the environment, reproduce a failure, edit source, build/sign, deploy, test readiness, triage structured errors, fix and report evidence. Includes approval gates, stop rules and rollback policy."
compatibility: "Windows 10/11. Studio 2.4.0 with DayZ Tools, DayZ client/server and a configured project. Publication and production deployment require explicit approval. Functional gameplay verification remains manual."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Bounded build-test-fix loop

## Purpose

Coordinate the focused skills into one evidence-driven loop without overstating
success. Keep five levels separate:

1. **Packed** — PBOs, signatures and manifest valid.
2. **Installed** — local deployment transaction completed.
3. **Server started** — Studio-owned process running.
4. **Ready** — CE/Hive, mission, UDP PID and 15 s stability.
5. **Functional** — the intended gameplay works (not proven by Studio).

Shared constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user asks to autonomously find, build, test and fix a mod.
- A change must be validated end-to-end on the local machine.
- A failed test needs bounded diagnosis and another attempt.
- A deployment must be rolled back or a run summarized with evidence.

## Preconditions

- Load `dayz-mod-studio` and `dayz-mod-studio-environment` first.
- Resolve an absolute project root; never infer it from the current directory.
- Check source control before editing; do not overwrite uncommitted user work.
- Treat `publish_workshop=false` as the default. Run every agent test with
  `--no-publish`.
- Know the approval gates: production remote, Workshop, key changes, source
  deletion, unrelated process kills.

## Phase 0 — Discover and snapshot (read-only)

```powershell
python dayz-mod-studio-environment/scripts/find_studio.py --json --project "D:\Mods\MyMod"
& $backend --project "D:\Mods\MyMod" --json doctor
& $backend --project "D:\Mods\MyMod" --json status
```

Record versions, tool/server/client paths, addons, prefix, signing mode,
`checks`, dependencies, freshness flags, `buildId`, publication and remote
settings. Stop if project, config or tools are invalid.

## Phase 1 — Reproduce and localize

Reproduce once with `update --json`, or `build` + `deploy` + `launch` to isolate
stages. Triage from `errorCode`, `stage`, `file`, `line`, `severity`,
`suggestedAction`, then `logs --operation ID --tail N`. Identify the first
failing layer and record evidence before editing.

## Phase 2 — Edit source

Change only files under the configured addons with a minimal diff. Preserve
encoding/line endings/syntax, keep `$PBOPREFIX$` paths consistent, and never add
private keys, links or duplicate PBO names. Ask before a broad refactor.

## Phase 3 — Build and verify the package

Run `build --json` with the normal global `--project` flag. Require exit 0,
`status=complete`, `built=true`, `signed=true`, a new `buildId`, no
`error`/`attention`, a manifest and `package-checkpoint.json`, unchanged inputs,
and a passed signature check. Packing success is not runtime success.

## Phase 4 — Deploy locally and test

Run `deploy --json`, then `update --no-publish --json`, then `server status`.
Require `installed=true`, `serverReady=true`, a CE/Hive init line, a loaded
mission, the UDP listener owned by the server PID, 15 s stability, no fatal
patterns, and `tested.json`. `clientLaunched` proves process start only.

If not ready, collect `server-console.log`, profile logs and the operation log
before changing code. `server stop` safely stops Studio-owned PIDs; never
`taskkill`.

## Phase 5 — Diagnose and retry

- Classify by `errorCode`/`stage`; apply one minimal fix per cycle.
- Re-run from the earliest affected stage; rebuild after source changes.
- Bound: 3 attempts per failure signature, 5 cycles total. Stop earlier when two
  consecutive cycles add no evidence.
- If the same error returns unchanged twice, stop and report; do not random-walk
  settings.

## Phase 6 — Verify functional behavior

Use only available evidence: clean readiness logs, the expected class/config/asset
in the packed PBO, client/connection logs if present, and a user-visible check for
gameplay, visuals, sounds, UI, damage and spawns. Never claim gameplay works from
`serverReady=true`; mark it **not verified** and name the manual check.

## Phase 7 — Roll back on regression

```powershell
& $backend --project "D:\Mods\MyMod" --json rollback
```

Rollback restores only the first install recorded in `previous.json`. It is not
source control; source edits remain. Re-check readiness after rollback and report
the restored build ID. If rollback fails, preserve logs; never force-delete targets.

## Phase 8 — Report

Use [`references/loop-and-report.md`](references/loop-and-report.md). Include
commands, exit codes, build IDs, evidence per level, changes, failures/fixes,
limitations and the next action. State levels 1–4 precisely; level 5 is manual.

## Approval gates

Reads and local build/test within the request are allowed. Source deletion, key
rotation, global settings, killing unrelated processes, production deploy and
Workshop create/publish/retry need explicit approval every time.

## Stop conditions

Stop when the app/tools/server/project is missing, changes are out of scope, a
secret or approval is missing, 3 attempts on one signature or 5 cycles are
reached, two runs add no evidence, or only manual gameplay verification remains.

## Safety and limitations

- Backups cover installation, not source; use version control for code.
- Do not publish or deploy to production as part of "testing"; use `--no-publish`.
- Do not print secrets or kill all `DayZ*.exe`.
- A JSON `result` can coexist with per-file texture errors; inspect it.
- P3D preview and GUI edits have no CLI; `server stop` and `model export` do.
- Readiness is startup evidence, not gameplay correctness.

Anchors: `backend/sidecar.py`, `pipeline.py`, `test_workflow.py`, `errors.py`,
`remote.py`, `workshop.py`; [`references/loop-and-report.md`](references/loop-and-report.md).
