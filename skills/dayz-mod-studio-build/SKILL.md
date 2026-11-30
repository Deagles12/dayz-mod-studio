---
name: dayz-mod-studio-build
description: "Use when building, signing or verifying DayZ PBOs with DayZ Mod Studio, including addon discovery, PBO names and prefixes, signing pairs, manifests and the quick build path. Covers AddonBuilder failures and signature or prefix checks before install or deploy."
compatibility: "Windows 10/11. Studio 2.4.0. Requires DayZ Tools with AddonBuilder and, for signing, DsUtils."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Build and sign

## Purpose

Produce a verified `@Mod` package. A build is successful only when
AddonBuilder exits cleanly, every expected PBO exists and is non-empty,
signatures verify when enabled, and the manifest matches the package tree.

Shared constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user asks to build, pack, sign or verify a mod.
- AddonBuilder, signature or prefix errors appear.
- A package must be produced for `deploy`, `remote` or Workshop.

## Dependencies

- `tools` pointing at DayZ Tools (`Bin/AddonBuilder/AddonBuilder.exe`).
- `addons` with at least one `config.cpp` containing `CfgPatches` or `#include`.
- For signing: matching `private`/`public` pair and `DSSignFile`/`DSCheckSignatures`.

## Choose the command

| Need | Command |
|---|---|
| Verify settings, tools, sources first | `doctor --strict`, `validate` |
| Build/sign/verify only | `build` |
| Build/sign/install locally (F5) | `quick` |
| Build/install/start server/readiness | `update` (testing skill) |

`quick` does not test. `build` does not install. Neither publishes.

## Procedure

### 1. Preflight

```powershell
& $backend --project "D:\Mods\MyMod" --json doctor
& $backend --project "D:\Mods\MyMod" --json validate
& $backend --project "D:\Mods\MyMod" --json config --get addons
```

Fix `errorCode` issues before building. `validate` is fast and structural; it
does not replace AddonBuilder or a game test.

### 2. Apply the source rules

- Each addon is inside the project; no duplicate folders or paths outside it.
- PBO name matches `[\w-]+`, is unique, and is not a reserved filename.
- Prefix comes from `addon_options`, then single-addon `addon_name`/`prefix`,
  then `$PBOPREFIX$`, then the folder name. It must not contain CR/LF/NUL.
- `.biprivatekey`, `.pem`, `.pfx`, `.p12`, `.key`, `.env*`, `.git`,
  `__pycache__` and `.venv` are excluded from staging.
- Package extras are limited to `.cpp`, `.md`, `.txt`, `.paa`, `.png`, `.jpg`,
  `.jpeg`, `.xml`; private keys are never allowed.

Details and edge cases: [`references/addon-rules.md`](references/addon-rules.md).

### 3. Signing

Signing is enabled by `sign: true`. It requires a `.biprivatekey` and `.bikey`
with the same stem plus both DsUtils tools. If the server config has
`verifySignatures=1|2` and the mod is shared with the client, signing must stay on.

Never print, copy or commit the private key. Never overwrite an existing pair.

### 4. Build

```powershell
& $backend --project "D:\Mods\MyMod" --json build
& $backend --project "D:\Mods\MyMod" --json build --verbose
```

The result includes `buildId`, `built`, `signed`, `files`, `package` and `log`.
`build` also writes `package-checkpoint.json` for a later `deploy`.

### 5. Verify the artifact

Check, in order:

1. Exit code `0` and `status: "complete"`.
2. Every expected `<Name>.pbo` exists and is non-empty.
3. When signed, each `.bisign` exists and `DSCheckSignatures` reported no error.
4. Manifest `files` hashes equal the package tree.

Deterministic check of a saved build:

```powershell
python scripts/verify_manifest.py --state "%LOCALAPPDATA%\DayZ Mod Studio" --build-id 20261130-120000-aaaaaaaa
```

It recomputes hashes and reports missing/changed files without touching the build.
See [`references/build-pipeline.md`](references/build-pipeline.md) for the full gate.

### 6. Hand off

For a local install use `deploy`; for a server use `remote` with the build ID;
for a test use `update`. Do not claim gameplay correctness from a PBO.

## Common errors

| Code / message | Fix |
|---|---|
| `TOOLS_MISSING` | Correct `tools`; AddonBuilder must exist. |
| `SIGNING_REQUIRED` / `SIGNING_FAILED` | Select a matching pair; check DsUtils output. |
| `BUILD_FAILED` | Read the first AddonBuilder error in the log. |
| `PBO_INVALID` | Fix the PBO name, prefix or empty output. |
| `PACKAGE_STALE` | Rebuild; the checkpoint no longer matches. |

A prefix mismatch reported by `validate` is `PBO_INVALID`; resolve it, never
silence it.

## Safety and limitations

- Never add private keys to extras or addon sources, and never bypass signatures.
- A PBO is packaging evidence, not proof the mod works in game.
- AddonBuilder may print "error" and exit 0; the build gate scans output too.

## Source anchors

`backend/pipeline.py` (build/sign/manifests), `backend/quick_build.py` (quick),
`backend/mod_validator.py` (preflight), `references/addon-rules.md`,
`references/build-pipeline.md`.
