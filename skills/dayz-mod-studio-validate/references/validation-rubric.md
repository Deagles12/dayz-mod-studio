# Validation rubric

Deterministic reference for reading a `validate` report and deciding the next
action. The report is produced by `backend/mod_validator.py`; severities and
`suggestedAction` strings come from `backend/errors.py`.

## Report contract

```text
schemaVersion  "1.0.0"
root           absolute project path
valid          boolean, errors==0 and (not strict or warnings==0)
strict         boolean copied from the invocation
summary        addons, errors, warnings, checks
addons[]       per-addon facts: path, config, prefix, classes, requiredAddons,
               resources, files[], issues[]
dependencies[] entry, kind (base|server_only), available, path, error
issues[]       errorCode, stage, severity, message, file, line, suggestedAction
```

`line` may be `null` when the issue is file-wide. `details` is optional and
carries validator-specific context such as `requiredAddon`, `resource`, or
`firstLine`.

## Severity rules

| Severity | Blocks default run | Blocks strict run | Meaning |
|---|---|---|---|
| `error` | yes | yes | The package cannot be trusted as-is. |
| `warning` | no | yes | Real risk or incomplete check that needs a decision. |

Strict mode exists so a release gate can refuse advisory issues without
changing the underlying validator.

## Per-code rubric

### CONFIG_INVALID

- Unbalanced `{}`, `()` or `[]`: the reported line is the opener that was never
  closed, or the closer that does not match. Fix structure first.
- Missing `CfgPatches`: the addon has no class named `CfgPatches` anywhere in
  the `#include` graph.
- Missing include: the `#include` path resolves relative to the including file.
  Fix the path or add the file; do not invent a sibling.
- Duplicate class: emitted as `warning`, keyed case-insensitively, in the same
  file or between parent and included file. Keep exactly one declaration.
- Include depth above 8: the validator stops descending. Flatten the graph.
- Unknown `CfgPatches` list entry: `units`, `weapons`, `magazines` or `worlds`
  names a class the addon never declares. Remove or add the class deliberately.

### SOURCES_INVALID

- Addon folder does not exist, or no `config.cpp` inside it.
- No addon was discovered and `addons` is empty. Discovery walks a bounded depth
  and skips build, backup, asset and `@` directories.

### PBO_INVALID

- Prefix must match `[A-Za-z0-9_\-]+`, must not start or end with a backslash.
- Configured `prefix` must match `$PBOPREFIX$` case-insensitively.
- PBO names and prefixes must be unique across the checked addons.
- Fix the source name or prefix. Never rename generated output to hide a clash.

### DEPENDENCY_MISSING

- `requiredAddons` entries are accepted when vanilla-looking (`DZ_`, `DayZ`,
  `dayz`) or when the name or prefix is available through `addons`, `base` or
  `server_only`. Otherwise it is a warning.
- A configured `base`/`server_only` row that is missing, or that has no
  `Addons/*.pbo`, is an `error` with `details` describing the row.
- Fix by adding the dependency, subscribing to its Workshop item, or removing a
  stale `requiredAddons` entry. See `dependency-resolution-matrix.md` in the
  dependencies skill.

### RESOURCE_MISSING

- Only suffixes `.p3d .paa .rvmat .ogg .wav .ptc .emat .layout .fxy .lip .rtm
  .bikb .anm` are checked.
- An absolute `\prefix\...` path is resolved against the addon and the project
  root, with the addon name and `$PBOPREFIX$` as candidate prefixes.
- Vanilla paths are expected to be absent from a mod project. Treat absence as a
  warning to verify at runtime, not automatic proof of breakage.
- `.rvmat` files that do resolve are scanned for `texture`/`stageN`/`tex`
  entries; missing referenced textures are reported at the `.rvmat` line.

### PROJECT_NOT_FOUND

- The `--project` path is wrong or relative from an unexpected directory. Use an
  absolute path and confirm with `doctor --project`.

## Ordering the fixes

1. `PROJECT_NOT_FOUND` and `SOURCES_INVALID` first: nothing else is meaningful
   until the project and addons resolve.
2. `CONFIG_INVALID` structure errors next: a broken brace corrupts later checks.
3. `PBO_INVALID` naming and prefix errors.
4. `DEPENDENCY_MISSING` errors for `base`/`server_only`, then warnings for
   `requiredAddons`.
5. `RESOURCE_MISSING` last, because dependencies and prefixes influence paths.

Within a step, sort by `file`, then `line`, then `errorCode`, then `message`.
This is the same order `scripts/validate_report.py` prints.
