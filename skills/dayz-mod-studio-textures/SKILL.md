---
name: dayz-mod-studio-textures
description: "Use when batch-converting PNG/JPG/TGA images to DayZ PAA, decoding PAA to PNG for inspection, or diagnosing partial texture conversion failures. Covers output folders, name sanitization, per-file errors, magic-byte checks and the no-compression-flags limit."
compatibility: "Windows 10/11. Studio 2.4.0. DayZ Tools with Bin/ImageToPAA/ImageToPAA.exe. 1-100 files per invocation. A project is optional when --tools is supplied."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Texture conversion

## Purpose

Convert textures in bulk with the same ImageToPAA executable Studio uses:

- `.png`, `.jpg`, `.jpeg`, `.tga` -> `.paa`;
- `.paa` -> `.png`.

Every success is copied into a fresh output folder; failures are recorded per
file. This is not PBR authoring, channel packing or the 3D-Generator workflow.

Shared constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user asks to convert textures to PAA or decode PAA for inspection.
- A CI or pipeline step needs a deterministic batch conversion.
- A conversion partially failed and successful outputs must be kept.
- The user asks where converted textures are written.

## Dependencies

- DayZ Tools containing `Bin/ImageToPAA/ImageToPAA.exe`.
- 1–100 input files; readable sources; a writable output directory.
- 60 s per-file converter timeout.
- With `--project`, `tools` can come from project settings; otherwise pass
  `--tools`.

## Procedure

### 1. Verify tools and the command

```powershell
& $backend --project "D:\Mods\MyMod" --json doctor
& $backend --project "D:\Mods\MyMod" --json config --get tools
& $backend --json textures --help
```

`doctor` reports a missing or wrong Tools path without converting. Global flags
such as `--json` go before `textures`.

### 2. Choose output behavior

- Default root: `<install>\output\textures`.
- With `--output DIR`: the directory must already exist; the app creates a new
  `export-*` child inside it.
- Every invocation gets a new folder; existing files are not overwritten.
- Collisions inside a batch become `<stem>_02`, `<stem>_03`, and so on.
- Stems are sanitized to `[a-zA-Z0-9_-]`, trimmed, max 80 characters, fallback
  `texture`.
- A batch with no successes removes its empty folder and returns the root.

`--show-output` prints or returns the output root and must be used without files.

### 3. Convert

```powershell
& $backend --project "D:\Mods\MyMod" --json textures "D:\Art\camouflage.png" "D:\Art\vest.jpg" --output "D:\Mods\MyMod\addons\Core\data"
& $backend --json textures --tools "F:\Steam\steamapps\common\DayZ Tools" "D:\Mods\MyMod\addons\Core\data\vest.paa"
```

The JSON result has `folder`, `files[]` with `source`/`output`, and `errors[]`
with `source`/`error`. Use the returned `files[].output`; sanitization can change
the name.

### 4. Handle partial success

- Exit 0: every requested file converted.
- Exit 1: at least one file failed, or the call failed. A result can still carry
  successful `files` and per-file `errors`.
- Read each `errors[]` entry and keep successful outputs. Exit code alone does not
  say how many files succeeded.
- A total failure reports a `TEXTURE_FAILED` diagnostic; a per-file failure is
  inside the result, not always a terminal `error` event.

### 5. Verify

- `folder` exists under the selected root (or is the root when nothing converted).
- Every `files[].output` exists and is non-zero with the right extension.
- Magic bytes were validated: PNG signature or a known PAA header. A corrupt file
  is rejected; a PAA header check does not prove dimensions or shader compatibility.
- To use a PAA in a mod, rebuild the PBO and test the mod. Conversion success is
  not proof the texture displays correctly.

Show the default output root with `textures --show-output`; open the result
folder with `--open` only in an interactive session. Sources are never modified.

## Common errors

| Message | Fix |
|---|---|
| `Choose 1 to 100 files.` | Pass 1–100. |
| `ImageToPAA was not found in DayZ Tools.` | Set `tools`/`--tools` to the real root. |
| `Supported formats are PNG, JPG, TGA and PAA.` | Convert or pass a supported file. |
| `Conversion failed.` plus tool stderr | Open the image; fix format/dimensions; retry one file. |
| `The converter returned an invalid format.` | Treat as failure; check input and tool version. |
| `Use --show-output without files.` | Use `--show-output` alone. |
| `Choose an existing output folder.` / directory error | Create `--output` first. |
| `Cannot create <default>. Choose another folder.` | Use a writable `--output`. |
| Permission/access error | Close the lock holder; choose a writable target. |
| Timeout | Isolate the >60 s file; inspect size/format. |

## Safety and limitations

- Sources are never modified; output always goes to a new folder.
- Do not bulk-delete old exports; they may be the only copy.
- The CLI exposes **no** compression, mipmap or resolution flags. Do not invent
  DXT/BC options.
- PAA -> PNG is for inspection, not a guaranteed lossless round-trip.
- Max 100 inputs per call; split larger batches deliberately.
- Conversion does not validate DayZ material setup, UVs or in-game appearance.
- Do not print private keys while handling texture folders.

Anchors: `backend/texture_export.py`, `sidecar.py`, `export_folders.py`;
[`references/texture-conversion.md`](references/texture-conversion.md).
