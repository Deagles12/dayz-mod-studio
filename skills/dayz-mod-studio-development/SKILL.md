---
name: dayz-mod-studio-development
description: "Use when contributing to DayZ Mod Studio itself: adding or changing a CLI command, editing the Python sidecar, contract, errors or Tauri shell, or preparing a release. Covers the Tauri-plus-sidecar architecture, the single-source version contract, end-to-end command checklist, test gates and Definition of Done."
compatibility: "DayZ Mod Studio 2.4.x repository checkout on Windows 10/11. Python 3.10+ for the backend and helpers, Node/npm for the UI, Rust/cargo for src-tauri. No DayZ Tools, Steam or network needed for the contract and unit gates."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Change DayZ Mod Studio itself

## Purpose

Studio is three layers with one contract. A change is shippable only when
backend behavior, the versioned contract, the checked-in contract JSON, the docs
and the skills agree. This is the contributor path; to operate the app, use the
router `dayz-mod-studio`.

## Activate when

- Adding, renaming, or changing a CLI command, flag, or JSON field.
- Touching `backend/sidecar.py`, `contract.py`, `errors.py`, `diagnostics.py`,
  the validators, or the Tauri forwarding layer.
- Touching the UI for behavior the CLI also exposes.
- Preparing a release, bumping a version, or reviewing a claimed-complete change.

## Architecture map

| Layer | Path | Owns |
|---|---|---|
| Desktop shell | `src-tauri/src/` | Window, argv forwarding with `--cli`, ODOL reader |
| UI | `src/` | React/TypeScript screens calling Tauri commands |
| Sidecar | `backend/sidecar.py` | argparse CLI, JSONL events, dispatch |
| Product logic | `backend/pipeline.py`, `test_workflow.py`, `remote.py`, `workshop.py` | Build, test, deploy, publish |
| Validation | `backend/mod_validator.py`, `model_validation.py`, `diagnostics.py` | Offline checks |
| Contract | `backend/contract.py`, `backend/version.py` | Command/MCP schema and versions |
| Errors | `backend/errors.py` | `StudioError`, classification, catalog |

Logic belongs in a focused backend module, never inline in `sidecar.py`; the GUI
must keep working, so changes are additive unless the task says otherwise.

## Version contract

- `backend/version.py` is the single source for Studio, contract and schema versions.
- `package.json`, `src-tauri/tauri.conf.json`, `src-tauri/Cargo.toml` and
  `package-lock.json` move together with `STUDIO_VERSION`; a test enforces it.
- A breaking CLI change needs a new `cli-vN.json`/`mcp-vN.json`, not a silent edit.
- The skills pack has its own `skills/VERSION`; bump it for any skill change.

## Add a command end to end

1. Implement behavior in a focused backend module; return a JSON mapping with
   `schemaVersion` when the shape is new.
2. Raise `errors.StudioError` for expected failures, call `set_stage()`, and let
   `classify()` map standard exceptions.
3. Add the command, flags, capability and optional MCP tool in `contract.py`.
4. Register the argparse parser and dispatch branch in `sidecar.py`.
5. Add happy-path and failure-path tests in `test_agent_interface.py`; a test
   must fail for the bug it describes.
6. Regenerate `backend/contracts` with `--write backend/contracts`.
7. Update `_shared/studio-facts.md`, the router, the owning skill, and
   `README.md` for user-visible changes.
8. Do not document a command that does not exist, or add one without coverage.

The detailed checklist is in
[references/command-add-checklist.md](references/command-add-checklist.md).

## Test gates

```powershell
python -m unittest discover -s backend
python skills/tests/validate_skills.py
npm run build
cargo test --manifest-path src-tauri/Cargo.toml --locked
python backend/contract.py --write backend/contracts
```

- `cargo test` is required only when Rust or Tauri code changed.
- Tests must not need DayZ Tools, Steam, Blender, a game server, or network.
  Mock external tools; record real-environment gaps in the report.
- Run `python skills/tests/test_skills.py` when the pack changed; never weaken
  a test to make a build pass.

## Definition of Done

- Behavior matches the goal and existing commands, JSON fields, state files and
  GUI calls still work.
- Every new failure path emits `errorCode`, `stage`, `file`, `line`, `severity`
  and `suggestedAction`.
- Contract, checked-in JSON, README and skills are consistent.
- Backend tests, skills validator, and gates for touched layers pass.
- No secrets, absolute machine paths, or environment-specific values added.
- The report lists what changed, commands run with results, and unverified gaps.

## Compare two contracts

```powershell
python scripts/contract_diff.py --old old/cli-v1.json --new backend/contracts/cli-v1.json
```

It reports added, removed and changed commands and error codes, and exits `1`
when a command, flag, subcommand, alias or error code was removed (breaking).

## Source anchors

- `AGENTS.md` — repository rules, testing and Definition of Done.
- `backend/contract.py` — generated contract, commands, capabilities, MCP tools.
- `backend/version.py` — version source of truth.
- `backend/errors.py` — structured error catalog and classification.
- `backend/sidecar.py` — parser, dispatch, JSONL emitter.
