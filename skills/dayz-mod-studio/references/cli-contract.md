# CLI contract (Studio 2.4.0)

This reference explains semantics; the canonical command list, flags, error
codes and versions come from `dayz-backend.exe --json contract`. If this file
and the installed build disagree, the installed build wins for that machine.

## Invocation rules

```text
dayz-backend.exe [GLOBAL] COMMAND [FLAGS]
dayz-mod-studio.exe --cli [GLOBAL] COMMAND [FLAGS]
```

Global flags: `--project DIR`, `--recent`, `--language en|uk`, `--json`,
`--verbose`, `--no-publish`.

- `argparse` uses `allow_abbrev=False`: flags and commands must be exact.
- Put global flags before the command. The one exception is `--no-publish`,
  which is stripped anywhere in argv and also honours
  `DAYZ_STUDIO_NO_PUBLISH=1`.
- `dayz-mod-studio.exe` with no arguments opens the GUI; `--cli` is removed and
  the remaining argv is forwarded to the bundled backend.
- Without `--project` or `--recent`, project commands use the current directory.

## JSONL events

```json
{"event":"progress","stage":2,"label":"Building PBO files"}
{"event":"log","text":"AddonBuilder ..."}
{"event":"result","value":{...}}
{"event":"error","errorCode":"BUILD_FAILED","stage":"build","file":"config.cpp",
 "line":42,"severity":"error","suggestedAction":"...","message":"...","text":"..."}
```

- Exactly one terminal `result` or `error` is expected, except partial texture
  conversion, which returns `result` with `errors` and exits 1.
- `log` text containing "error" is not automatically fatal; use the terminal
  event and exit code.
- Do not discard malformed lines; preserve them as diagnostics.
- Human mode (without `--json`) prints translated messages and a `Next` hint.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Read-only success, `status: complete`, or textures with no per-file errors. |
| `1` | Structured failure or incomplete operation; a useful result may still exist. |
| `2` | Argument syntax error from argparse. |

## Command semantics

| Command | Does | Evidence | Does not |
|---|---|---|---|
| `contract` | Prints version, commands, capabilities, error codes, MCP manifest (`--mcp`, `--write DIR`) | stdout / JSON files | Change anything |
| `doctor` | Read-only checks of Python, state, tools, server/client, config, Blender, disk, project | JSON checks | Fix anything |
| `validate` | Structural config/class/CfgPatches/requiredAddons/resource/prefix checks | JSON issues | Replace a game test |
| `model` | `export` GLB to visual P3D; `validate` MLOD/ODOL structure | export folder / JSON | Author collision LODs |
| `server` | `status`, `stop`, `force-stop` for Studio-owned processes | process state | Touch unrelated DayZ sessions |
| `logs` | Latest log, `--list`, `--operation ID`, `--tail N` | text/JSON rows | Aggregate arbitrary files |
| `status` | Readiness, selected build, checks, publications, logs | JSON | Build or install |
| `history` | Last 20 operation records | JSON | Show log bodies |
| `config` | List keys, `--get KEY`, `--set KEY VALUE` (repeatable) | `project.json` | Set unknown keys |
| `keys` | Create a `.bikey`/`.biprivatekey` pair in state | key paths | Configure the pair |
| `build` | Build, sign, verify, write manifest and checkpoint | `builds/<id>/manifest.json` | Install or test |
| `quick` | Build, sign, install into configured local folders | `quick-ready.json` | Start a test server |
| `update` | Build, install, start server, wait for readiness, optional publish | `tested.json` after readiness | Prove gameplay |
| `deploy` | Install the last verified package; stops the matching test server first | `deployment.json` | Build or start a server |
| `launch` | Start the locally installed package and try to launch the client | session state | Build or install |
| `retry` | Resume an interrupted update from `retry.json` | checkpoints | Retry changed sources |
| `rollback` | Restore the previous local installation | restored targets | Roll back remote/Workshop |
| `remote` | Deploy the selected verified build over SSH/SFTP | `remote-ready.json` | Build or deploy unbuilt sources |
| `remote-check` | Verify SSH/systemd/sudo/remote tools | checks | Upload or restart |
| `steam-owner` | Read the active SteamID64 | account | Validate an item |
| `workshop-check` | Confirm the item is DayZ and owned by the active user | item status | Create or publish |
| `publish` | Publish the verified package | `workshop-confirmed.json` | Publish an untested package |
| `create-workshop` | Create the first item, then publish unless the agreement blocks it | draft and item ID | Skip metadata or approval |
| `retry-publish` | Retry a failed publication of the same package | status record | Repackage changed sources |
| `textures` | Convert 1-100 images, or `--show-output` | `export-*` folder | Modify sources in place |

## Flags that are easy to misuse

- `--build-id` belongs only to `remote`.
- `--get` / `--set` belong only to `config`; each `--set` takes exactly two
  values. Existing booleans accept only `true`/`false`.
- `--list`, `--operation`, `--tail` belong only to `logs`.
- `--strict` belongs to `doctor` and `validate`.
- `--addon` belongs only to `validate` and may repeat.
- `--yes` is required for `server force-stop`.
- `--output`, `--tools`, `--show-output`, `--open` belong only to `textures`.
- `model export PATH [--output DIR]`; `model validate PATH`.
- `--no-publish` is valid for `update`, `publish`, `create-workshop`,
  `retry-publish` and `remote`; on operations it overrides saved settings.

## Structured errors

Fields: `errorCode`, `stage`, `file`, `line`, `severity`, `suggestedAction`,
`message`; legacy `text` is kept. An operation report flattens the same fields.
Frequent codes:

| Code | Typical cause | First action |
|---|---|---|
| `PROJECT_NOT_FOUND` / `PROJECT_NOT_CONFIGURED` | wrong root or no setup | fix `--project` or configure `addons` |
| `SETTING_UNKNOWN` / `SETTING_INVALID` | guessed key or bad type | read `config` keys and the contract |
| `SOURCES_INVALID` / `CONFIG_INVALID` | no CfgPatches, bad braces/classes | run `validate`, fix the first line |
| `DEPENDENCY_MISSING` | unavailable `requiredAddons` / base/server_only | install/subscribe or remove the entry |
| `RESOURCE_MISSING` | `.p3d/.paa/.rvmat` not found locally | add the file or fix the path |
| `TOOLS_MISSING` / `SIGNING_REQUIRED` | DayZ Tools or key pair missing | configure tools/keys |
| `BUILD_FAILED` / `PBO_INVALID` | AddonBuilder or prefix failure | read the first log error, rebuild |
| `PACKAGE_STALE` | sources changed after build | rebuild |
| `TEST_NOT_READY` | server/CE/UDP gate failed | inspect readiness and RPT |
| `SERVER_STOP_UNSAFE` | process ownership mismatch | stop from the GUI or close the session |
| `OPERATION_BUSY` / `OPERATION_TIMEOUT` | lock or slow host | wait, inspect log, retry once |
| `PUBLICATION_BLOCKED` | `--no-publish` veto | get explicit approval first |
| `PUBLICATION_UNCERTAIN` / `WORKSHOP_INVALID` | Steam timeout, ownership/tag | inspect Steam before retrying |
| `REMOTE_ERROR` / `REMOTE_UNKNOWN` | SSH/systemd/unknown result | run `remote-check`, inspect server |
| `MODEL_INVALID` / `P3D_INVALID` / `MODEL_NOT_FOUND` | structural model issue | fix or re-export; ODOL is header-only |
| `BLENDER_MISSING` / `MODEL_EXPORT_FAILED` | Blender/export failure | install Blender or fix the GLB |
| `LOG_NOT_FOUND` | missing operation/log | `logs --list`, choose an existing ID |
| `INTERNAL_ERROR` | unexpected exception | rerun with `--json --verbose`, attach log |

## Common invocation mistakes

| Symptom | Cause | Fix |
|---|---|---|
| `unrecognized arguments: --json` | flag after the command | put globals before it |
| Exit 1 with a result | partial textures or uncertain remote/Workshop | inspect the result before retrying |
| `Another instance ... operation` | operation lock held | wait or close the other Studio operation |
| Published unexpectedly | saved `publish_workshop: true` | use `--no-publish` |
| `No recent project` | portable/new install | pass `--project` |

## Help is authoritative

Run `dayz-backend.exe --help` and `<COMMAND> --help` before using an unfamiliar
command. Do not invent flags by analogy.
