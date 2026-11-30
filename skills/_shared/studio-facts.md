# Studio facts (2.4.0)

Authoritative constants for this pack. Do not repeat them in every skill.
The installed build and `dayz-backend.exe --json contract` win over this file.

## Invocation

```text
dayz-backend.exe [GLOBAL FLAGS] COMMAND [COMMAND FLAGS]
dayz-mod-studio.exe --cli [GLOBAL FLAGS] COMMAND [COMMAND FLAGS]
```

Global flags: `--project DIR`, `--recent`, `--language en|uk`, `--json`,
`--verbose`, `--no-publish`. Put global flags before the command;
`--no-publish` is accepted before or after it. Use `--json` for agents.

## Commands

| Command | Purpose |
|---|---|
| `contract` | Versioned CLI/MCP contract (`--mcp`, `--write DIR`). |
| `doctor` | Read-only environment/project diagnostics (`--strict`). |
| `validate` | Config/class/dependency/resource validation (`--strict`, `--addon`). |
| `model` | `export` GLB to visual P3D via Blender (`--output`); `validate` P3D/MLOD (ODOL is header-only). |
| `status`, `history` | Readiness, selected build, recent operations. |
| `logs` | Latest log, or `--list`, `--operation ID`, `--tail N`. |
| `config` | List keys, `--get KEY`, `--set KEY VALUE` (repeatable). |
| `keys` | Create a `.bikey`/`.biprivatekey` pair (`keys NAME`). |
| `build` | Build, sign and verify; no install/test/publish. |
| `quick` | Build, sign, install locally (F5). |
| `update` / `test` | Build, install, local server, readiness, optional publish. |
| `deploy`, `launch`, `retry`, `rollback` | Local lifecycle. |
| `server` | `status`, `stop`, `force-stop`; only Studio-owned processes. `force-stop` needs `--yes`. |
| `remote`, `remote-check` | Linux SSH/SFTP deploy and preflight. |
| `steam-owner`, `workshop-check` | Steam account and item ownership. |
| `publish`, `create-workshop`, `retry-publish` | Workshop publication. |
| `textures` | 1-100 PNG/JPG/TGA to PAA, or PAA to PNG. |

## State

- Root: `%LOCALAPPDATA%\DayZ Mod Studio`.
- Project state: `projects/<sha256(project path)>`.
- Reports: `operations/<timestamp>.json`; logs: `logs/<timestamp>.log`.
- Builds: `builds/<buildId>/manifest.json`; checkpoints: `tested.json`,
  `deployment.json`, `retry.json`, `package-checkpoint.json`.
- Publication: `workshop-attempt.json`, `workshop-confirmed.json`,
  `workshop-draft.json`; remote: `remote-ready.json`.
- Session ownership: `session.json` (PIDs + creation times).

## Result contract

With `--json`, each line is one event: `progress`, `log`, `result`, `error`.
Terminal events:

```json
{"event":"result","value":{...}}
{"event":"error","errorCode":"BUILD_FAILED","stage":"build","file":"...","line":12,
 "severity":"error","suggestedAction":"...","message":"...","text":"..."}
```

`status=complete` and exit 0 are necessary, not sufficient. Inspect
`serverReady`, `workshopStatus`, `remote.status`, `errorCode` and the log.
Exit 1 can still carry a useful `result`. Exit 2 means argument syntax.

## Safety

- `--no-publish` (or `DAYZ_STUDIO_NO_PUBLISH=1`) vetoes publication even when
  `publish_workshop` is saved true. Use it for every agent test.
- Never publish or deploy to production without explicit user approval.
- `server stop` only stops processes recorded for this Studio; never taskkill.
- Never print keys, passwords, tokens, or Steam credentials.
- `operation_lock` means another Studio operation is running; wait, do not delete it.
