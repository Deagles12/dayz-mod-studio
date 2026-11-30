---
name: dayz-mod-studio-skills-maintenance
description: "Use when adding, editing, auditing, versioning or installing skills in this DayZ Mod Studio Agent Skills pack. Covers progressive disclosure budgets, the frontmatter contract, the validator and tests, the version bump procedure, the install manifest, and how to add a skill without duplicating shared facts."
compatibility: "Any OS for editing the pack. Python 3.10+ for tests, helpers and the manifest tool; PyYAML only for the shipped validator. Installing into agent folders is per-agent and reversible. No DayZ Tools, Studio build or network required."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Maintain the Agent Skills pack

## Purpose

This pack is a product surface of its own: it must stay small, link-safe, and
consistent with the shipped Studio contract. Maintenance means editing
`SKILL.md` files, `references/`, `scripts/`, the shared facts, the version and
the changelog, then proving the pack still validates and installs.

## Activate when

- Adding, renaming, or deleting a skill.
- Editing a `SKILL.md` body, description, or metadata.
- Updating `_shared/studio-facts.md` after a CLI change.
- Running the validator, tests, or install manifest.
- Preparing a pack version bump or changelog entry.
- Reviewing a pull request that touches `skills/`.

## Progressive disclosure rules

- `SKILL.md` is the entry point: aim for 110 lines or fewer.
- Put error catalogs, edge cases and long procedures in `references/*.md`.
- Put deterministic, offline helpers in `scripts/*.py`; they support `--help`,
  use only the standard library, and never touch the network.
- Do not repeat constants from `_shared/studio-facts.md`; link to them instead.
- One skill owns one outcome. Route adjacent outcomes to the owning skill.

## Frontmatter contract

```yaml
---
name: dayz-mod-studio-example
description: "Use when ... one sentence of intent and scope."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---
```

- `name` is lowercase kebab-case and exactly equals the directory name.
- `description` starts with "Use when" or "Use for", stays at or under 1024
  characters, and states the outcome, not the implementation.
- `metadata` maps strings to strings; `audited` names the Studio version the
  skill was checked against.
- Do not add a `license` key; the pack has none.
- Every skill directory needs a non-empty `references/` directory.

## Validate and test

```powershell
python skills/tests/validate_skills.py
python skills/tests/test_skills.py
```

The validator needs PyYAML and checks names, descriptions, metadata types,
links, duplicate H2 headings and duplicate code blocks. It also requires the
router to mention every skill name. The tests add expected-skill-set, helper
`--help` and manifest round-trip checks.

`pack_audit.py` performs the same structural checks without PyYAML, which is
useful in a bare agent environment:

```powershell
python scripts/pack_audit.py --root ..
```

## Add a skill

1. Create `dayz-mod-studio-<outcome>/` with `SKILL.md`, `references/`, `scripts/`.
2. Write the frontmatter; set `audited` to the current Studio version.
3. Keep the body to Purpose, Activate when, Procedure, Errors, Safety, Source
   anchors. Move long detail to references.
4. Add one deterministic helper and prove `python <script> --help` exits 0.
5. Add the skill name to the router's route table in
   `skills/dayz-mod-studio/SKILL.md`.
6. Run the validator and both test suites.
7. Bump `skills/VERSION` and add a `CHANGELOG.md` entry.

## Version bump procedure

- Change behavior: bump `skills/VERSION` (semantic version).
- Update `CHANGELOG.md` with what changed and which Studio version it was
  audited against.
- Update `metadata.version` only when the individual skill changed; update
  `metadata.audited` whenever it was re-verified against a new Studio build.
- Update `README.md` when the skill list or install flow changes.
- Do not bump the Studio version here; that lives in `backend/version.py`.

## Install manifest

`skills/install_manifest.py` owns the JSON record of installed copies:

| Subcommand | Use |
|---|---|
| `add` | Record one installed skill path with agent, scope, mode, version |
| `get` | Read one record by path; exit 1 when absent |
| `list` | Print all records, optionally `--tsv` |
| `version` | Read or replace the manifest pack version |
| `remove` | Drop one record by path |

The manifest carries `pack: dayz-mod-studio-agent-skills`, a schema number, the
pack version and a sorted `installs` list. It is written atomically, and it
refuses to modify a manifest owned by another pack. Never hand-edit it to fake
an install.

## Audit before release

- Validator and tests pass with no `FAIL` lines.
- Every markdown link resolves relative to its file.
- No placeholder markers or unfinished-note markers remain.
- Helpers compile and print `--help`.
- Router mentions every skill; no duplicate skill names.
- `CHANGELOG.md`, `VERSION` and the manifest version agree.

The long-form checklist is in
[references/maintenance-checklist.md](references/maintenance-checklist.md).

## Source anchors

- `skills/tests/validate_skills.py` — pack validator.
- `skills/tests/test_skills.py` — pack tests and helper smoke checks.
- `skills/install_manifest.py` — install record helper.
- `skills/_shared/studio-facts.md` — shared, authoritative constants.
