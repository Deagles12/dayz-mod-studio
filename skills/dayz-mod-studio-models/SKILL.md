---
name: dayz-mod-studio-models
description: "Use when exporting a textured GLB to DayZ visual P3D with PAA textures, validating an MLOD or ODOL P3D, diagnosing LOD/triangle/vertex/texture failures, or running the repo's 3D-Generator batch. Covers CLI export and validation, GUI-only preview, and the visual-geometry boundary."
compatibility: "Windows 10/11. Studio 2.4.0. Model export needs Blender and DayZ Tools ImageToPAA. Input GLB must be <=64 MB with embedded images. P3D preview remains GUI-only."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Models: GLB to P3D, validation and preview

## Purpose

Produce and check a **visual** DayZ model:

- `model export` turns a textured GLB into an MLOD P3D with three visual LODs,
  PAA textures and `validation.json`;
- `model validate` structurally checks any MLOD P3D, or the header of an ODOL.

Neither command authors collision/fire geometry, memory points, proxies,
animations or a complete config.

Shared constants: [`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when

- The user asks to convert GLB to P3D/PAA.
- Export fails on GLB, materials, Blender, triangles, points or textures.
- A P3D must be checked before install or delivery.
- The user asks about the repo's `tools/3D-Generator` batch.

P3D visualization still needs the GUI viewer. There is no CLI preview command.

## Dependencies

- Blender, discovered via `DAYZ_BLENDER`, `blender` on `PATH`, common drives,
  Steam, Program Files or the Codex output path.
- DayZ Tools `ImageToPAA`.
- A GLB <=64 MB, glTF 2.0, JSON chunk, all buffers/images embedded.
- A Principled Base Color texture on every mesh surface.
- A writable existing `--output` directory, or the default output root.
- For prefix derivation: a project with exactly one addon and `config.cpp`.

## 1. Preflight the GLB

- Extension `.glb`, size <=64 MB, header magic `glTF`, version 2, declared size
  equal to file size, first chunk `JSON`.
- No `uri` entries in `buffers` or `images`; embedded textures only.
- Every face has a Principled BSDF with a Base Color image.
- Target LOD budgets: 10000 / 4500 / 1800 triangles. Hard caps after
  triangulation are 10922 triangles and 32767 points/normals per LOD.

## 2. Export

```powershell
& $backend --project "D:\Mods\MyMod" --json model export "D:\Art\crate.glb" --output "D:\Mods\MyMod\addons\Core\data"
```

`--output` must already exist. Without `--project`, the prefix defaults to
`dayz_models`. With one addon, the prefix is resolved from configured `prefix`,
then `$PBOPREFIX$`, then `addon_name`, then the folder name; a configured value
that differs from `$PBOPREFIX$` fails. Prefix segments use `[A-Za-z0-9_-]+`
separated by backslashes.

The app validates inputs, runs Blender headless (4 threads, 3-minute timeout),
bakes Base Color to PNG then PAA, decimates three LODs, writes MLOD P3D, PAA and
`validation.json`, validates the emitted P3D, and copies results into a **new**
folder `<stem>`, `<stem>_02`, and so on. It never overwrites.

Result fields: `folder`, `model`, `texture`, `textures`, `prefix`, `validation`.
Expected on disk: `<name>.p3d`, `data/<texture>_co.paa`, `validation.json`.

## 3. Validate a P3D

```powershell
& $backend --project "D:\Mods\MyMod" --json model validate "D:\Mods\MyMod\addons\Core\data\crate.p3d"
```

MLOD is checked fully: exactly three `MLOD 257` LODs, `P3DM 28.256` flags 0,
0 < points/normals <= 32767, 0 < faces <= 10922, finite positions/normals/UVs,
triangular faces, valid indices, every vertex used, `.paa` textures, empty
material string, `TAGG`/`#EndOfFile#`, zero LOD length, resolutions 1/2/3, and
no trailing bytes. Missing local textures become `RESOURCE_MISSING` warnings.

ODOL is header-only: signature `ODOL`, version 53–56, LOD count 1–1024, plus a
`MODEL_INVALID` warning telling you to use the GUI viewer for geometry.

Result: `valid`, `format`, `validationLevel`, `lodCount`, `lods`, `textures`,
`summary.errors/warnings`, and `issues[]` with `errorCode`, `severity`, `file`,
`line`, `suggestedAction`. Exit 0 means valid; exit 1 means invalid or missing.

## 4. Preview

- The GUI parses MLOD/P3DM for its viewer and previews binarized ODOL through the
  Rust `preview_odol` path before the Python fallback.
- The Python parser rejects ODOL as binarized; that is expected.
- Preview is visualization, not a gameplay gate.

## Common errors

| Code or message | Fix |
|---|---|
| `MODEL_NOT_FOUND` | Pass an existing `.glb` or `.p3d`. |
| `Choose a GLB of up to 64 MB.` | Export a valid `.glb` under 64 MB. |
| `The GLB must embed its texture.` | Re-export with embedded images. |
| `Invalid GLB header` / `Incomplete GLB` | Re-export glTF 2.0 binary. |
| `BLENDER_MISSING` / `Blender was not found...` | Install Blender or set `DAYZ_BLENDER`. |
| `Blender exceeded three minutes.` | Reduce meshes/textures; split the model. |
| `Every mesh surface needs a textured Base Color material.` | Assign a Base Color image to every face. |
| `The visual LOD exceeds its triangle budget.` | Reduce/decimate; remove n-gons. |
| `The visual LOD exceeds the 32767 point/normal budget.` | Merge/clean the mesh; reduce splits. |
| `The addon prefix is unsupported.` | Use letters/digits/_/- segments. |
| `The configured prefix differs from $PBOPREFIX$.` | Align config and marker. |
| `Missing PAA output for a P3D texture reference` | Check ImageToPAA output and material image. |
| `P3D_INVALID` / `Expected three visual MLOD LODs` | Re-export; do not hand-edit the P3D. |
| `MODEL_EXPORT_FAILED` | Read the Blender log excerpt, fix the GLB, retry. |

The separate 3D-Generator batch is documented in
[`references/3d-generator.md`](references/3d-generator.md); never run untrusted
archive scripts.

## Safety and limitations

- Export is visual geometry only; collision, fire geometry, memory points,
  proxies, animations and config remain manual.
- Do not hand-edit generated P3D or `validation.json` to pass checks.
- The 3-minute Blender timeout and 64 MB input limit are hard limits.
- A passing validator proves structure, not appearance or gameplay.
- Let the app create a new output folder; do not overwrite.
- P3D preview has no CLI; do not fabricate one.
- 3D-Generator executes archive-provided Python; require trust and sandboxing.

Anchors: `backend/model_export.py`, `model_blender.py`, `model_validation.py`,
`p3d_validation.py`, `src-tauri/src/odol.rs`; [`references/model-pipeline.md`](references/model-pipeline.md).
