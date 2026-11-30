---
name: dayz-mod-studio
description: "Use when an agent must route a DayZ Mod Studio task: build, sign, install, test, deploy, publish, validate, diagnose, or automate a mod on Windows. Establishes the real 2.4.0 CLI contract and safety gates, then selects exactly one focused skill."
compatibility: "Agent Skills host. Studio 2.4.0 is a Windows 10/11 app with a bundled Python CLI. Build/sign needs DayZ Tools; tests need DayZ Server and client; remote deploy needs OpenSSH; model export needs Blender."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# DayZ Mod Studio

## Purpose

Route an agent to the smallest procedure for operating **DayZ Mod Studio 2.4.0**.
This pack covers operating Studio, not DayZ modding. For config.cpp, model.cfg,
LODs, Enforce Script, animations, persistence or UI, use the external DayZ
Modding Knowledge Pack.

Constants (paths, commands, result fields, safety) live in
[`../_shared/studio-facts.md`](../_shared/studio-facts.md). Load it once; do not
repeat its tables in later steps. The installed build and `contract --json` win
over any prose.

## Activate when

- The user names DayZ Mod Studio, `dayz-backend.exe`, or `dayz-mod-studio.exe --cli`.
- The task is to discover the installation, build/sign, install, test, deploy,
  publish, validate, convert, diagnose, roll back, or run a bounded loop.
- The correct focused skill is not yet known.

## First decisions

1. **Which copy?** Portable copies are normal; run the environment finder first.
2. **CLI or GUI?** Prefer the CLI. P3D preview stays GUI-only; export and
   structural validation now have CLI commands.
3. **Which project?** Resolve an absolute root, then confirm with `status`.
4. **Which command?** `quick` installs but does not test; `deploy` installs the
   last package; `update` builds/installs/tests; `launch` starts an installed build.
5. **Which gate?** Local install is reversible. Publication, production deploy,
   key changes, source deletion and killing unrelated processes need approval.

## Route table

| Situation | Load |
|---|---|
| Find app, tools, server/client, project, state, settings | `dayz-mod-studio-environment` |
| Build, sign, verify, inspect manifest | `dayz-mod-studio-build` |
| Install locally, launch, roll back, stop the Studio server | `dayz-mod-studio-deploy` |
| Local server, CE/UDP readiness, retries | `dayz-mod-studio-testing` |
| Logs, stages, structured errors, minimal fix | `dayz-mod-studio-debugging` |
| Linux SSH/SFTP deployment | `dayz-mod-studio-remote` |
| Workshop ownership, create, publish, retry | `dayz-mod-studio-workshop` |
| PNG/JPG/TGA to PAA, PAA to PNG | `dayz-mod-studio-textures` |
| GLB to P3D, P3D validation, viewer boundaries | `dayz-mod-studio-models` |
| Validate config/classes/dependencies/resources before a build | `dayz-mod-studio-validate` |
| Confirm vanilla classes, config keys and inheritance | `dayz-mod-studio-vanilla-api` |
| Resolve requiredAddons, base/server_only, keys, Workshop IDs | `dayz-mod-studio-dependencies` |
| Change Studio's own backend, CLI, GUI or tests | `dayz-mod-studio-development` |
| Add, update or audit this skills pack | `dayz-mod-studio-skills-maintenance` |
| Bounded autonomous loop, evidence and report | `dayz-mod-studio-automation` |

Choose by the outcome the user asked for. A build followed by an install is one
skill only when both steps need explanation; a full loop belongs in automation.

## Bootstrap

1. Locate the backend (`find_studio.py` or the user's path).
2. Verify the CLI and the contract:
   ```powershell
   .\dayz-backend.exe --help
   .\dayz-backend.exe --json contract
   ```
3. Resolve the project and read evidence:
   ```powershell
   .\dayz-backend.exe --project "D:\Mods\MyMod" --json doctor
   .\dayz-backend.exe --project "D:\Mods\MyMod" --json status
   ```
4. Treat failed checks as blockers for the matching operation.
5. Run one operation at a time. Parse every JSONL event and the exit code.
6. Report build ID, targets, readiness evidence and the verification performed.

## Commands in 2.4.0

`contract`, `doctor`, `validate`, `model`, `server`, `logs`, `status`,
`history`, `config`, `keys`, `build`, `quick`, `update` (alias `test`),
`deploy`, `launch`, `retry`, `rollback`, `remote`, `remote-check`,
`steam-owner`, `workshop-check`, `publish`, `create-workshop`,
`retry-publish`, `textures`.

Detailed semantics are in
[`references/cli-contract.md`](references/cli-contract.md). `model` has
`export` and `validate`; `server` has `status`, `stop`, `force-stop`.

## Safety gates

Ask before publishing, updating visibility, accepting the Workshop agreement,
deploying to production, changing keys, deleting sources, or killing a DayZ
process. Use `--no-publish` for every automated test. `server stop` only touches
processes recorded by this Studio; never use `taskkill`.

Never expose keys, passwords, tokens, or Steam credentials.

## What counts as success

Distinguish packaging, install, server readiness (`serverReady: true`) and
functional gameplay. Studio cannot prove gameplay; say so. Never call a package
"working" because AddonBuilder produced a PBO.

## Progressive disclosure

Load the router, then one focused `SKILL.md`; open `references/` only for edge
cases. Helpers are assistants, not a second source of truth.

## Limitations

- The app is Windows-only; Linux hosts can hold the skills but cannot run it.
- ODOL validation in the CLI is header-only; use the GUI viewer for geometry.
- Readiness is startup evidence, not gameplay correctness.
- Workshop results can be uncertain; do not blindly retry them.
- This pack does not grant approval for destructive or public actions.
- Upstream: <https://github.com/Deagles12/dayz-mod-studio>. Anchors:
  `backend/sidecar.py`, `pipeline.py`, `test_workflow.py`, `contract.py`, `errors.py`.
