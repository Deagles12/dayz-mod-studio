# Model export and validation pipeline

## CLI surface (2.4.0)

```text
dayz-backend.exe [--project DIR] --json model export GLB [--output DIR]
dayz-backend.exe [--project DIR] --json model validate P3D
```

- Global flags go before `model`; `--output` belongs to `export`.
- `export` reads project settings when `--project` is supplied, otherwise prefix
  defaults to `dayz_models` and Tools come from environment settings.
- `validate` uses an optional project root to detect missing local textures.
- Exit 0 is valid/success; exit 1 is invalid/failure; exit 2 is argument syntax.
- GUI-only: P3D preview. Internal GUI commands remain `exportModel`,
  `previewModel`, `previewP3d` and `revealModel`; Tauri exposes `preview_odol`.

## Input contract

`read_glb` accepts:

- path exists, file, suffix `.glb`, size <= 64 MiB;
- at least 20 bytes;
- header `<4sIII4s>` equals magic `glTF`, version 2, size equal to file length,
  chunk `JSON`;
- JSON chunk fits inside the declared size;
- no `uri` entries in top-level `buffers` or `images`.

It does not fully validate glTF semantics; Blender is the deeper parser.

## Tool discovery

Blender candidates in order:

1. `DAYZ_BLENDER`;
2. `shutil.which("blender")`;
3. `C:/`, `D:/`, `E:/`, `F:/` root glob `blender-*/blender.exe` (reverse-sorted);
4. Steam library shared root `Blender/blender.exe`;
5. `%ProgramFiles%/Blender Foundation/Blender */blender.exe`;
6. `~/Documents/Codex/*/*/outputs/DayZPipeline/tools/blender-*/blender.exe`.

ImageToPAA is resolved from effective `tools` via `detect_installs`.

## Export behavior

- Sanitized lowercase stem `[^a-z0-9_]+ -> _`, max 60, fallback `model`.
- New destination: `root/stem`, then `stem_02`, ...; never overwrite.
- Blender: `-b -t 4 --python-exit-code 1 --python model_blender.py -- <glb> <scratch> <converter> <prefix> <name>`.
- Timeout 3 minutes; on timeout the process is killed.
- Progress 1..4.
- Outputs copied from scratch: P3D, `data/*.paa`, `validation.json`. The source
  GLB/BLEND is not copied.
- Return: `folder`, `model`, primary `texture`, `textures`, `prefix`, `validation`.

## Prefix rules

- Only when exactly one addon path and a project root: derive from the addon.
- Configured prefix vs `$PBOPREFIX$` mismatch -> error.
- Slashes become backslashes.
- Pattern: one or more segments of `[A-Za-z0-9_-]+` separated by backslash.

The prefix is embedded in PAA texture references, so it must match the future
addon mount path.

## Blender mesh rules

- Every material used by a polygon needs a Principled BSDF and an image in Base Color.
- Base Color image is packed/saved as PNG, converted to PAA, and referenced as
  `<prefix>\<name>\data\<stem>_co.paa`.
- Distinct image data gets `_02` suffixes.
- Visual LOD budgets: L1 10000, L2 4500, L3 1800 triangles; decimate modifier.
- Hard limit after triangulation: 10922 triangles.
- Points/normals max 32767; removed vertices are reported.
- P3D writes `MLOD 257 3`, each `P3DM 28 256`, resolution 1/2/3.

## Strict export gate (`p3d_validation.py`)

Rejects:

- not exactly `MLOD 257 3`;
- bad LOD header/flags;
- points/normals <=0 or >32767;
- faces <=0 or >10922;
- non-finite positions/normals/UVs;
- non-triangle face marker;
- out-of-range indices;
- any unused vertex;
- non-`.paa` texture;
- non-empty material string;
- bad tags/end marker;
- nonzero length or wrong resolution;
- trailing byte.

It returns `collision=false`, `uv=true`, `materials` count and sorted textures.

## CLI validator (`model_validation.py`)

- MLOD: full structural parse of 1–1024 LODs, `P3DM 28.256`, finite data,
  triangular/quad faces, tags, trailing bytes. Unused vertices and non-`.paa`
  textures are warnings here (`MODEL_INVALID`), not a hard reject.
- ODOL: header only (`ODOL` version 53–56, LOD count 1–1024) plus a warning.
  Geometry inspection belongs to the GUI viewer.
- With `--project`, missing textures produce `RESOURCE_MISSING` warnings by
  checking the project root, model folder and prefix-stripped tail.
- Result: `schemaVersion`, `path`, `valid`, `size`, `format`, `validationLevel`,
  `lodCount`, `lods`, `textures`, `summary`, `issues` (`errorCode`, `stage`,
  `severity`, `message`, `file`, `line`, `suggestedAction`).

## Preview

- Input `.p3d` <=64 MB.
- Python parser accepts `MLOD 257`, each `P3DM 28 256`; supports triangles and
  quads, converts clockwise to counterclockwise; returns base64 positions/indices.
- Rejects `ODOL` with a "binarized" message.
- Rust `preview_odol` is tried first by the UI; if it returns null, the UI falls
  back to `previewP3d`.
- Preview does not enforce export budgets or validate gameplay.

## Source anchors

- `backend/model_export.py`, `backend/model_blender.py`.
- `backend/p3d_validation.py`, `backend/model_validation.py`.
- `backend/p3d_preview.py`, `src-tauri/src/odol.rs`.
