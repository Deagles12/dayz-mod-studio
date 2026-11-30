# Dependency resolution matrix

Reference for deciding where a dependency is declared, where Studio looks for
it, and which code reports a failure.

## Declaration matrix

| Where | Syntax | Scope | Compiled into | Loaded by |
|---|---|---|---|---|
| `requiredAddons[]` | array of addon names in `config.cpp` | One PBO | Yes, in the PBO config | Engine, after the PBO is present |
| `base` setting | one entry per line | Project | No | Client and server mod list |
| `server_only` setting | one entry per line | Project | No | Server mod list only |
| `addons` setting | one addon folder per line | Project | Yes, this build | This project's package |
| Parent PBO | another addon in `addons` | Project | Yes, this build | Engine, if requested |

`requiredAddons` names refer to the **addon name**, which usually matches the
PBO stem and the folder name. The PBO prefix in `$PBOPREFIX$` is what resource
paths use; the two are related but not interchangeable.

## Resolution matrix

| Entry form | Looked up in | Accepted when |
|---|---|---|
| `@Mod` / `Mod` | `<server>/<entry>`, then `<client>/<entry>` | Folder exists and has `Addons/*.pbo` |
| `123456789` | `<steam>/steamapps/workshop/content/221100/123456789` | Folder exists and has `Addons/*.pbo` |
| `workshop:123456789` | same as above | same |
| `requiredAddons` name | project `addons`, `base`, `server_only` names and prefixes; otherwise vanilla prefix heuristic | Name matches, or starts with `DZ_`, `dz_`, `DayZ`, `dayz` |

The Workshop content root is derived per Steam library from
`steam_installs()`; the numeric id is the item id, not the app id (`221100` is
the DayZ app that owns the workshop content folder).

## Report mapping

| Symptom | Code | Severity | Reported by | Fix |
|---|---|---|---|---|
| `base`/`server_only` folder missing | `DEPENDENCY_MISSING` | error | `validate` `dependencies[]` + `issues[]` | Install the mod or fix the entry |
| Dependency has no PBO | `DEPENDENCY_MISSING` | error | `validate` row `error` | Point at the installed folder |
| `requiredAddons` name unavailable and not vanilla-like | `DEPENDENCY_MISSING` | warning | `validate` | Subscribe/install, or correct the name |
| Duplicate PBO name | `PBO_INVALID` | error | `validate` cross-addon pass | Rename the addon or override its name |
| Duplicate PBO prefix | `PBO_INVALID` | error | `validate` cross-addon pass | Give each addon a unique prefix |
| Server or client root missing | check `server`/`client` | error | `doctor` | Configure real DayZ folders |
| Tools marker missing | `TOOLS_MISSING` action | error | `doctor` | Point `tools` at DayZ Tools |
| Same bikey name, different bytes | runtime refusal | error | local test (`dependency_keys`) | Choose one authoritative key |

`doctor` never resolves individual dependency entries; it proves the
environment. Use `validate` for entry-level truth.

## Key conflict detail

The local test collects `Keys/*.bikey` from every `base` and `server_only`
folder. Two rules apply:

1. A dependency key must not be a symlink or junction.
2. If two dependencies provide a key with the same file name, the bytes must be
   identical. Different bytes are a hard failure, because signed PBOs would
   verify against the wrong trust root.

There is no merge and no "last wins". Fix by removing or replacing the stale
dependency; never edit a `.bikey` to match.

## Safe ordering for a fix

1. Read `validate --json` and collect every `DEPENDENCY_MISSING` with its
   `details.entry` and `details.kind`.
2. Read `doctor --project` and confirm the server and client roots.
3. Resolve each entry with `deps_check.py` before editing settings.
4. Edit one declaration at a time: `requiredAddons` in `config.cpp`, or the
   matching settings key through `config --set`.
5. Rerun `validate`, then `doctor`, then the local test.

## Anti-patterns

- Adding an entry to both `base` and `server_only`: duplicate load, ambiguous
  ownership.
- Listing a dependency that nothing references: slower startup, extra key.
- Deleting `requiredAddons` to make the validator quiet: the class still fails.
- Using a Workshop folder as the local test mods destination.
- Copying another server's `.bikey` into a dependency to pass verification.
