# Maintenance checklist

Long-form procedure for changing the Agent Skills pack. Work top to bottom and
record the result of each gate.

## 1. Frame the change

- Which outcome changes: discovery, build, deploy, test, debug, remote,
  Workshop, textures, models, automation, validate, vanilla API, dependencies,
  development, maintenance?
- Is this a new skill, an edit, a rename, or a deletion?
- Which `_shared/studio-facts.md` constants are affected? A CLI change must be
  reflected there once, not in every skill.

Verification: one sentence naming the single owning skill and the router rows
that must change.

## 2. Structural gate

For each touched skill directory:

| Check | Pass condition |
|---|---|
| Directory | `dayz-mod-studio-<kebab>` with `SKILL.md` |
| `name` | equals directory, lowercase kebab-case, no double hyphen |
| `description` | starts `Use when`/`Use for`, 1 to 1024 characters |
| `metadata` | `version`, `upstream`, `audited`, all string values |
| `license` | absent |
| Body | non-empty, at most about 110 lines in `SKILL.md` |
| `references/` | exists with at least one `.md` and real content |
| `scripts/` | each helper compiles and supports `--help` |
| Links | relative and resolvable, no absolute paths |
| Headings | no duplicate `##` heading in a file |
| Blocks | no repeated 3+ line fenced code block in a file |

## 3. Shared-fact deduplication

- Command list, global flags, exit codes, state paths and safety gates live in
  `_shared/studio-facts.md`.
- A skill may restate one line of behavior it owns, but must not reproduce the
  command table or the state layout.
- When the facts file changes, search the pack for the old value and update or
  remove it.

Verification: `grep` the old constant across `skills/` and explain each hit.

## 4. Link and heading audit

- Strip code fences and inline code before judging links, exactly like the
  validator does.
- Use backticked relative paths in prose; when a real markdown link is needed,
  make the label the same relative path so every link target resolves.
- References must be reachable from `SKILL.md`; a reference no file points to is
  dead weight.

## 5. Run the gates

```powershell
python skills/tests/validate_skills.py
python skills/tests/test_skills.py
```

Then, without PyYAML:

```powershell
python dayz-mod-studio-skills-maintenance/scripts/pack_audit.py --root .
```

All three must exit 0. A validator failure is a real defect, not a formatting
preference. Do not edit the validator to accept a broken file.

## 6. Version and changelog

- `skills/VERSION` is the pack version.
- `CHANGELOG.md` gets a dated section: what changed, which Studio version it
  was audited against, and any behavior an agent will notice.
- `metadata.version` changes per skill; `metadata.audited` changes when
  re-verified against a new Studio build.
- The install manifest version is updated through `install_manifest.py version`,
  not by editing JSON.

## 7. Install and uninstall

- Installers record every copied or linked skill path in the manifest.
- Uninstall removes only paths recorded for this pack and this agent.
- A copy install must not clobber a file the manifest does not own.
- After install, run the validator against the installed root; a broken link is
  usually a forgotten reference file.

## 8. Review questions

- Does the router send the reader to the smallest correct skill?
- Does the description state an outcome a user would ask for?
- Is any DayZ API, class, or Studio command invented?
- Does a script need the network, a game install, or PyYAML? It must not.
- Are safety gates (publication, remote production, keys) still explicit?
- Is the skill still true for the current Studio contract version?
