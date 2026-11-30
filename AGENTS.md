# AGENTS.md — rules for AI agents working on DayZ Mod Studio

This file governs changes to **Studio itself** (this repository). For operating
Studio to build a DayZ mod, use the skills in [`skills/`](skills/README.md), not
this file.

## 1. Architecture

```
src-tauri/            Rust shell, window, ODOL reader, CLI forwarding
  src/main.rs         Tauri commands; strips --cli and forwards argv
  src/odol.rs         read-only ODOL v53..56 geometry parser
src/                  React/TypeScript UI
backend/              Python sidecar and CLI (the product logic)
  sidecar.py          JSONL adapter + argparse CLI (single entry point)
  pipeline.py         build/sign/verify/install primitives
  test_workflow.py    local server lifecycle and readiness
  quick_build.py      F5 fast path
  remote.py           SSH/SFTP transactional deployment
  workshop.py         Steam Workshop adapter
  model_export.py     GLB -> visual P3D via Blender
  model_validation.py CLI structural P3D validation
  mod_validator.py    config/class/dependency/resource validation
  diagnostics.py      doctor checks
  errors.py           structured error catalog and classification
  contract.py         versioned CLI + MCP contract (generated, not prose)
  version.py          single source of truth for versions
  contracts/          checked-in cli-v1.json and mcp-v1.json
tools/3D-Generator/   bundled Blender batch pipeline
skills/               Agent Skills pack (separate product surface)
```

Rules:

- **One source of truth.** Versions live in `backend/version.py`. Change
  `package.json`, `src-tauri/tauri.conf.json`, `src-tauri/Cargo.toml` and
  `package-lock.json` together; `test_agent_interface` enforces it.
- **The CLI is a contract.** Add a command to `backend/contract.py` *and*
  `backend/sidecar.py`, then test both. Never document a command that does not
  exist; never add a command without contract coverage.
- **Errors are data.** Raise `errors.StudioError` for expected failures or let
  `classify()` map standard exceptions. Every user-visible failure must expose
  `errorCode`, `stage`, `file`, `line`, `severity`, `suggestedAction`.
- **No invented DayZ API.** Validate class/config assumptions against vanilla
  data or the external DayZ Modding Knowledge Pack. The validator is structural,
  not a DayZ config interpreter.
- **Safety is non-negotiable.** Publication and production deployment require
  explicit approval. `--no-publish` must veto saved settings. Server shutdown
  must only target processes recorded by this Studio; never `taskkill`.
- **Preserve compatibility.** Keep existing CLI commands, JSON fields, state
  file names and GUI calls working. Additive changes only unless the task says
  otherwise.

## 2. Adding a CLI command (checklist)

1. Implement logic in a focused backend module (not in `sidecar.py`).
2. Add the command and flags to `contract.py` (`COMMANDS`, capabilities, MCP
   tool if it should be agent-visible).
3. Register the argparse parser in `sidecar.py::terminal` and dispatch it.
4. Return a JSON-serializable dictionary with a `schemaVersion` when new.
5. Use `errors.set_stage()` so failures report the right stage.
6. Add tests in `backend/test_agent_interface.py` (happy path + failure path).
7. Run `python backend/contract.py --write backend/contracts`.
8. Update `skills/_shared/studio-facts.md`, the router, and the owning skill.
9. Update `README.md` only for user-visible behavior.

## 3. Testing

Required before calling a change done:

```powershell
python -m unittest discover -s backend -v
python skills/tests/test_skills.py
python skills/tests/validate_skills.py
npm run build
cargo test --manifest-path src-tauri/Cargo.toml --locked   # if Rust changed
```

Rules:

- Tests must not require DayZ Tools, Steam, Blender, a game server, or network.
  Mock them; record real-environment gaps in the report.
- A test must fail for the bug it describes. Do not test implementation details
  that the contract does not promise.
- New CLI behavior needs a contract test; new skills need a validator run.
- Never weaken a test to make a build pass.

## 4. Skills pack rules

- Progressive disclosure: `SKILL.md` <= ~110 lines, detail in `references/`,
  deterministic helpers in `scripts/`.
- Shared constants live in `skills/_shared/studio-facts.md`; do not duplicate.
- `name` equals the directory; `description` starts with "Use when/for".
- Every link must resolve; no duplicate headings or code blocks.
- Skills that need DayZ domain knowledge route to the DayZ Modding Knowledge
  Pack instead of copying it.

## 5. Definition of Done

A change is done only when all are true:

- [ ] Behavior matches the stated goal and preserves existing commands.
- [ ] Structured errors are emitted for every new failure path.
- [ ] Contract, checked-in JSON, README and skills are consistent.
- [ ] Backend tests pass; skills validator passes; build/tests for touched
      layers pass.
- [ ] No secrets, absolute machine paths, or environment-specific values are
      committed.
- [ ] The final report lists: what changed, commands run with results, and
      limitations that could not be verified in this environment.

## 6. Versioning

- Studio `MAJOR.MINOR.PATCH` in `backend/version.py`.
- CLI/MCP contract `contractVersion`; breaking changes require a new
  `cli-vN.json` / `mcp-vN.json`.
- Skills pack version in `skills/VERSION`; bump on any behavior change.
