---
name: dayz-mod-studio-testing
description: "Use when running or diagnosing the DayZ Mod Studio local test: build, install, start the server, evaluate mission, Central Economy and UDP readiness, read logs, retry an interrupted test, and stop the Studio-owned server. Proves local startup, not merely packing."
compatibility: "Windows 10/11. Studio 2.4.0. Requires DayZ Server and client; the client is optional for a server-only readiness test."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Local testing and readiness

## Purpose

Prove that a built package installs and the local server reaches a stable
readiness gate. Readiness is startup evidence, not gameplay proof.

Shared constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user asks to test, run the server, check readiness, or inspect why the
  server exits.
- A build succeeds but the mod must be loaded by the engine.
- A test was interrupted and can be resumed.

## Dependencies

- A configured project with `server`, `server_exe`, `config`, `profiles`, `port`.
- Matching dependency folders and keys.
- Signing enabled when the server config verifies signatures and the mod is shared.
- Optional `client`/`client_exe` and `open_dayz` for a client launch.

## Procedure

### 1. Preflight

```powershell
& $backend --project "D:\Mods\MyMod" --json doctor
& $backend --project "D:\Mods\MyMod" --json validate
& $backend --project "D:\Mods\MyMod" --json status
```

Resolve `errorCode` failures first. A test that starts from a broken package only
produces a slower failure.

### 2. Run the test with publication vetoed

```powershell
& $backend --project "D:\Mods\MyMod" --no-publish --json update
```

`--no-publish` overrides a saved `publish_workshop: true`. It is the default
safety choice for agents. Use `retry` only for an interrupted test.

### 3. Interpret the result

- Exit `0`, `status: "complete"`, `serverReady: true`: readiness gate passed.
- `serverReady: false` or an `errorCode`: inspect `stage`, the first fatal log
  line, and `logs`.
- `attention: true` with `clientLaunched`: the client launch timed out; the
  server readiness result is separate.
- Do not infer a client connection from `clientLaunched`; `connected` is not
  positively set by this path.

### 4. Inspect readiness evidence

The gate requires, in newly appended profile logs:

1. mission initialized;
2. Central Economy/Hive initialization;
3. no fatal pattern (compile, missing addon, mission load, VM exception,
   corrupt storage, server termination);
4. UDP port owned by the server PID;
5. 15 seconds of continuous hold.

Any loss resets the timer. Full algorithm:
[`references/readiness-and-logs.md`](references/readiness-and-logs.md).

### 5. Read logs deterministically

```powershell
& $backend --project "D:\Mods\MyMod" --json logs --list
& $backend --project "D:\Mods\MyMod" --json logs --operation 20261130-120000-aaaaaaaa --tail 120
```

For engine logs, read `profiles/*.rpt`, `script*.log`, `error*.log`. Redact
passwords and player data before sharing. For structured triage use the
debugging skill and `triage_logs.py`.

### 6. Retry or stop

```powershell
& $backend --project "D:\Mods\MyMod" --no-publish --json retry
& $backend --project "D:\Mods\MyMod" --json server status
& $backend --project "D:\Mods\MyMod" --json server stop
```

`retry` refuses changed sources or settings; rerun `update` instead. The server
is left running after success; `server stop` only stops the matching
Studio-owned session.

Report `buildId`, install/readiness results, CE/mission/UDP evidence, the log
path, and what remains manual (connection and gameplay).

## Common failures

| Code / symptom | Cause | Fix |
|---|---|---|
| `TEST_NOT_READY` | no CE/mission or no UDP owner | inspect the first fatal RPT line |
| `UDP port ... busy` | another process owns the port | close it or change `port` |
| `SIGNING_REQUIRED` | server verifies signatures | enable signing and keys |
| `DEPENDENCY_MISSING` | missing PBO/key | install or subscribe to the dependency |
| `OPERATION_TIMEOUT` | slow startup | increase `timeout` (5-1800 s) and retry |
| Another DayZ session | unrelated process | close it; do not taskkill |
| Server starts then exits | config/addon failure | read the last RPT/script lines |

## Safety and limitations

- Use `--no-publish` for automated tests; one test at a time.
- Do not delete state, profiles or keys to bypass a check.
- Readiness does not prove connection, playability, or gameplay correctness.
- Never force-kill an unrelated DayZ process.

## Source anchors

`backend/test_workflow.py`, `backend/pipeline.py`, `backend/sidecar.py`,
`references/readiness-and-logs.md`.
