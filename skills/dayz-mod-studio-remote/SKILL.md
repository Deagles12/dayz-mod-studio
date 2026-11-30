---
name: dayz-mod-studio-remote
description: "Use when deploying a verified DayZ Mod Studio package to a Linux DayZ server over Windows OpenSSH/SFTP, or when a remote deploy rolled back, returned unknown, or needs files-only staging. Covers preflight, build selection, atomic activation, health checks and rollback."
compatibility: "Windows 10/11 with OpenSSH ssh/sftp. Linux server with DayZ, systemd, flock, sha256sum, timeout and passwordless sudo for the service. Studio 2.4.0. Production deploy stops the live service."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Remote Linux deployment

## Purpose
Install a verified package on a remote Linux DayZ server:

```text
SSH checks -> SFTP staging -> sha256 verify -> atomic swap -> systemd start -> health -> rollback
```

Files-only mode uploads to staging and leaves the live mod untouched. Shared
constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when
- The user asks to deploy to a Linux server, VPS or remote DayZ host.
- SSH/SFTP/systemd preflight fails.
- A deploy returned `rolled_back`, `rollback_failed`, `rejected` or `unknown`.
- Files-only staging is requested.

Local installs belong to deploy; Workshop publication to the workshop skill.

## Dependencies
- `ssh`/`sftp` on `PATH`; key/agent auth; strict host keys and `BatchMode=yes`.
- Canonical absolute `root` and `keys`, writable; no spaces or symlinks.
- `remote_mod` matching `^@[A-Za-z0-9_-]+$`; keys outside `<root>/<remote_mod>`.
- `.service` unit, passwordless `sudo -n systemctl stop/start`, health command.
- Windows servers, Docker and non-systemd services are unsupported.

## 1. Configure and preflight
```powershell
& $backend --project "D:\Mods\MyMod" --json config --get remote_root
& $backend --project "D:\Mods\MyMod" --json config --get remote_mod
& $backend --project "D:\Mods\MyMod" --json remote-check
```

Rules: host letters/digits/dots/hyphens (max 253); POSIX user; port 1–65535;
canonical absolute root/keys with `[A-Za-z0-9_.@-]` components; unit matching
`[A-Za-z0-9][A-Za-z0-9_.@-]*\.service`. `remote-check` verifies host key/auth,
directories, tools, loaded unit, sudo and health syntax. It uploads nothing and
reports generic errors on purpose; diagnose with `ssh`, never weaken checks.

## 2. Choose the build
`remote` never rebuilds. With `publish_workshop=true` it takes the confirmed
Workshop build for the item; otherwise the newer of `quick-ready.json` and
`local-ready.json`, which may never have started locally. It requires a
`YYYYMMDD-HHMMSS-[a-f0-9]{8}` ID and manifest. Pin one:

```powershell
& $backend --project "D:\Mods\MyMod" --json remote --build-id 20261115-112233-aaaabbbb
```

If the selected build changed, the app refuses. Confirm `sourcesChanged=false`.

## 3. Deploy
```powershell
& $backend --project "D:\Mods\MyMod" --json remote
```

1. Re-check prerequisites and verify local package hashes.
2. Upload to `<root>/.dmc-stage.XXXXXXXX` with a checksums file; verify remotely.
3. Lock `<root>`, reject a symlink target, reject a differing same-name key.
4. Stop the unit, move the old target aside, move staged files in, install keys.
5. Start the unit; poll up to 30 times (2 s) for active plus health exit 0.
6. On failure after swap: restore the previous target, remove new keys, restart
   if it was running, then report. If local inputs changed, the app installs the
   previous verified build (`olderBuild=true`); rebuild if current source matters.

## 4. Interpret status
| Status | Meaning | Action |
|---|---|---|
| `ready` | Service active + health passed; files installed. | Report deployment, not gameplay. |
| `uploaded` | Files-only staging; no install/restart. | User installs manually. |
| `rolled_back` | New version failed; previous target restored. | Read remote logs; fix; redeploy. |
| `rollback_failed` | Recovery failed. | Stop; manual recovery. Do not redeploy. |
| `rejected` | Rejected before/during activation. | Verify live state before retry. |
| `unknown` | SSH timeout/exit 255. | Inspect before any retry. |

The CLI maps every non-`ready` status to a failed operation (`REMOTE_ERROR` or
`REMOTE_UNKNOWN`); treat `unknown` and `rollback_failed` as incidents.

## 5. Files-only staging
```powershell
& $backend --project "D:\Mods\MyMod" --json config --set remote_files_only true
& $backend --project "D:\Mods\MyMod" --json remote
```

Requires root and `remote_mod`; skips service/health/keys/sudo; uploads with
checksums; returns `uploaded` and the staging path. The live mod is untouched.

## Safety
- **Production deployment requires explicit approval every time**; it stops the live service.
- No password support. Never ask for, store or print SSH passwords or tokens.
- Do not disable `StrictHostKeyChecking`, `BatchMode` or sudo checks.
- Do not retry `unknown`/`rollback_failed` blindly; keep staging until status is understood.
- Health success is defined by the user's command, not by in-game playability.

## Source anchors
- `backend/remote.py` — transport, check, activate, rollback, statuses.
- `backend/sidecar.py` — remote and remote-check handlers.
- [`references/remote-workflow.md`](references/remote-workflow.md) — transport,
  script markers, key handling, message fixes and recovery matrix.
