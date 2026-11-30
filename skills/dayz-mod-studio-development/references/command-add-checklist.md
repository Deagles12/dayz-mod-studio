# Command-add checklist

Detailed path for adding or changing one CLI command without breaking the
contract. Follow the order; each step has a verification.

## 1. Choose the module and the shape

- Put logic in a focused module, not `backend/sidecar.py`.
- Return a plain mapping. New report shapes carry `schemaVersion`.
- Long operations emit `progress` and `log` events through the existing
  emitter; the terminal event is exactly one `result` or `error`.
- Read files you need; do not start a server, publish, or deploy from a
  read-only command.

Verification: import the module in a REPL and call the function with a fixture
project. It must not print to stdout itself.

## 2. Emit structured errors

- Expected failure: raise `errors.StudioError(code, message, stage=..., file=...,
  line=...)`. The code must exist in `errors.ERROR_CODES`.
- Unexpected exception: let it propagate through the dispatcher so
  `errors.classify()` maps it.
- New recurring failure: add the code to `ERROR_CODES` and
  `STAGE_FOR_CODE`; the catalog powers the contract automatically.

Verification: a test asserts the error event or `StudioError` fields
`errorCode`, `stage`, `file`, `line`, `severity`, `suggestedAction`.

## 3. Extend the contract

In `backend/contract.py`:

- add the command to `COMMANDS` with `summary`, `capabilities`,
  `requiresProject`, `mutates`, `flags` and `subcommands`/`aliases` if needed;
- add a capability id and description to `CAPABILITIES` if the command
  introduces one;
- add an entry to `MCP_TOOLS` only if an agent should reach it; the MCP tool's
  `cli` list must be a real invocation.

Verification: `python backend/contract.py --write backend/contracts` runs and
the diff is limited to the intended command.

## 4. Register the parser

In `backend/sidecar.py::terminal`:

- add the subparser with `allow_abbrev=False`;
- declare repeatable flags with `action="append"`;
- keep global flags before the command;
- add the dispatch branch and return the process exit code.

Verification: `dayz-backend.exe --help` lists it; `dayz-backend.exe COMMAND
--help` shows only supported flags.

## 5. Test both paths

In `backend/test_agent_interface.py`:

- happy path: exit code, terminal event, key fields, any state file;
- failure path: the specific error code and `suggestedAction` for the bug;
- contract test: the command and flags appear in `contract --json`.

Rules: no DayZ Tools, Steam, Blender, server, or network in the test. Mock the
external binary. A test that passes with the old behavior is not a regression
test.

## 6. Regenerate and inspect artifacts

```powershell
python backend/contract.py --write backend/contracts
python -m unittest discover -s backend
```

Review `backend/contracts/cli-v1.json` and `mcp-v1.json`. Commit them with the
code. A contract change without the JSON is an incomplete change.

## 7. Update documentation surfaces

- `skills/_shared/studio-facts.md`: command table, flags, safety.
- Router `skills/dayz-mod-studio/SKILL.md`: mention new capabilities.
- Owning skill: procedure and error rows.
- `README.md`: only user-visible behavior and examples.

## 8. Release notes and versions

- `STUDIO_VERSION` patch/minor/major per impact.
- `CONTRACT_VERSION` only for contract shape changes; a breaking change needs a
  new `cli-vN.json`.
- Keep `package.json`, `src-tauri/tauri.conf.json`, `src-tauri/Cargo.toml` and
  `package-lock.json` aligned.

## Review questions

- Does an existing GUI call still work?
- Does the command mutate files without saying so in `mutates`?
- Does a failure still print a useful `suggestedAction`?
- Is `--no-publish` honored where publication could occur?
- Is any machine-specific path, key, or credential committed?
