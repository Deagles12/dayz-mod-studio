---
name: dayz-mod-studio-deploy
description: "Use when installing a verified DayZ Mod Studio package into local server/client folders, launching it, inspecting deployment evidence, stopping the Studio-owned test server, or rolling back the previous install. Covers refreshes after a build and reverting a regression."
compatibility: "Windows 10/11. Studio 2.4.0. Local targets must be real directories outside the project and outside Steam Workshop."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Local deployment and rollback

## Purpose

Move a verified package into local DayZ folders transactionally, prove the copy
matches the manifest, and restore the previous install if needed. Every target
is backed up before replacement.

Shared constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user asks to install, deploy locally, launch, stop the test server, or roll back.
- A build succeeded and the local copy must be refreshed.
- A regression must be reverted without rebuilding.

## Dependencies

- A verified package: `build` (`package-checkpoint.json`) or `quick`.
- Configured `server`, `client`, `mod`, `shared`/`separate`, `copy_server`/`copy_client`.
- Writable target folders that are not links and not inside Steam Workshop.

## Choose the command

`deploy` installs the last built package; `quick` builds and installs; `launch`
starts an installed package; `rollback` restores the previous install;
`server stop` stops the Studio-owned server; `status` and `logs` inspect without
changing. None publishes to Workshop.

## Procedure

### 1. Confirm package freshness

```powershell
& $backend --project "D:\Mods\MyMod" --json status
& $backend --project "D:\Mods\MyMod" --json config --get mod
```

`status.sourcesChanged` and `olderBuild` mean the package predates source edits.
Rebuild unless the user explicitly wants the older verified build.

### 2. Review targets before writing

Normal targets: `server/@Mod`, plus `client/@Mod` when `shared`, `separate` and
client differs from server. Quick targets follow `copy_server`/`copy_client`.

Refuse to proceed if a target:

- overlaps the source project;
- contains a `workshop` or `!workshop` path component;
- is a symlink/junction or not a directory;
- duplicates or nests another target.

Target resolution detail: [`references/local-deploy.md`](references/local-deploy.md).

### 3. Deploy

```powershell
& $backend --project "D:\Mods\MyMod" --json deploy
```

The app backs up existing targets and keys, writes `recovery.json`, stages,
renames into place, then verifies the tree and keys. On failure it restores all
targets automatically. A locked file is a fixable environment error, not a
reason to disable verification.

### 4. Launch

```powershell
& $backend --project "D:\Mods\MyMod" --json launch
```

`launch` requires `deployment.json` with `installed: true`. It starts the server
and attempts the client. Server readiness is not implied by process start; see
the testing skill if you need the readiness gate.

### 5. Stop the Studio-owned server

```powershell
& $backend --project "D:\Mods\MyMod" --json server status
& $backend --project "D:\Mods\MyMod" --json server stop
```

`server stop` stops only the matching configured test session. If ownership is
ambiguous it fails with `SERVER_STOP_UNSAFE`; do not escalate to `taskkill`.

`server force-stop --yes` is a last resort for a session recorded in
`session.json`; it revalidates PID creation time before stopping. Never use it
for another user's DayZ server.

### 6. Roll back

```powershell
& $backend --project "D:\Mods\MyMod" --json rollback
```

Normal rollback stops matching sessions first. Quick rollback does not start or
stop game processes. Success clears the previous-install record; keep the
backup until rollback is no longer needed.

### 7. Verify

`deployment.json` points at the expected build ID, installed hashes match the
manifest, keys match, and `server status` shows the expected state. Report the
build ID, targets, and whether rollback remains available.

`quick` writes `quick-ready.json`; do not run `deploy` afterward unless you need
the normal path to stop a matching session first.

## Common errors

| Code / message | Fix |
|---|---|
| Package missing | Run `build`. |
| `PACKAGE_STALE` | Rebuild; sources or settings changed. |
| Target overlaps project / Workshop path | Choose a different install folder. |
| File in use / permission | Close the owning process; retry once. |
| `SERVER_STOP_UNSAFE` | Stop from the GUI or close the unrelated session. |
| No previous install | Nothing to roll back; rebuild/reinstall. |

## Safety and limitations

- Never delete backups or `previous.json` while a rollback may be needed.
- Never install into Steam Workshop-managed folders.
- Do not force-kill a DayZ process; ownership ambiguity is intentional.
- Installation proves file placement, not gameplay correctness.

Anchors: `backend/pipeline.py`, `quick_build.py`, `sidecar.py`;
`references/local-deploy.md`.
