---
name: dayz-mod-studio-vanilla-api
description: "Use when a config.cpp or Enforce script needs a vanilla DayZ class, config key, or requiredAddons value and it must be verified instead of guessed. Locates unpacked vanilla source, searches config and script files, confirms inheritance, and routes deeper DayZ knowledge to the external DayZ Modding Knowledge Pack."
compatibility: "DayZ Mod Studio 2.4.x with dayz-backend.exe. Read-only. Needs a local unpacked vanilla source tree (Workbench-mapped P: drive or an extracted copy); no network and no game launch. Python 3.10+ only for the lookup helper."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Verify the vanilla DayZ API before using it

## Purpose

Every class name, config key and `requiredAddons` value in a mod must come from
real DayZ data. Studio's validator is structural: it cannot tell you whether
`CfgVehicles SomeClass` exists, which base class it inherits, or whether an
addon name is real. Answer those questions from local source and record the
evidence as `file:line`.

This skill does not teach DayZ internals. For mechanic-level knowledge use the
external **DayZ Modding Knowledge Pack**, installed separately; do not restate
it here.

## Activate when

- A config.cpp declares a class, key, or `requiredAddons` entry whose spelling
  is uncertain.
- A build or server start reports an unknown class, missing base class, or
  missing addon.
- The user asks "does this exist in vanilla", "what base class does X use", or
  "which addon ships Y".
- An agent is about to invent a symbol from memory.

## Rule zero

Never write a symbol not backed by a `file:line` match in vanilla source or an
explicit user instruction. If it cannot be found, say it is unverified and use
the external DayZ Modding Knowledge Pack or ask the user; guessing fails late.

## Where the source lives

| Source | What it is | Use for |
|---|---|---|
| Workbench `P:` drive | Vanilla tree mapped by DayZ Tools Workbench | Primary evidence: addons, config, scripts. |
| Extracted PBO copy | Vanilla PBOs unpacked into a local folder | Primary evidence when `P:` is unavailable. |
| Configured server/client folders | Installed binarized PBOs | Weak evidence only: names survive, comments and macros do not. |
| `requiredAddons` in the project | Declared dependency names | Cross-check only, never proof. |

`P:` exists only after DayZ Tools Workbench has mounted it. Confirm the folder;
if nothing is unpacked, say so and stop rather than substituting memory.

## Verification workflow

1. Write the exact symbol you need, e.g. `CfgVehicles SurvivorBase`.
2. Choose the narrowest root that contains it: `P:\` or the extracted copy.
3. Search for the declaration, not just the name, and read it in context: base
   class, enclosing `class`, file path.
4. Check whether the base class is declared in the same addon or a parent
   addon, and record that addon's `requiredAddons`.
5. Record `file:line` for every fact you will rely on.
6. Only then edit config.cpp or script.

## What evidence looks like

- A class declaration with its base: `class X : Y { ... };` plus file and line.
  A bare string in a binarized PBO does not prove inheritance.
- A config key defined in the correct scope, e.g. inside `CfgVehicles` rather
  than inside a random sibling class.
- A `requiredAddons[]` list on the addon that actually declares the class, not
  on the consumer.

Macros expand: `#define` and include chains can hide the real declaration.
Search for the base class as well as the derived name.

## Inheritance and requiredAddons

- Confirm the chain `derived -> base -> grandbase` by reading each declaration.
- The addon that **declares** the base class must be present, directly or
  transitively, in `requiredAddons`.
- Vanilla names commonly start with `DZ_` or `DayZ`; Studio's validator treats
  those prefixes as vanilla for dependency warnings. That is a heuristic for
  warnings, not proof the class exists.
- Do not add a `requiredAddons` entry for an addon the server does not load.

## Route deeper questions

- "How do I make X wearable / attachable / damageable" -> DayZ Modding
  Knowledge Pack, then the relevant Studio skill for packaging and testing.
- "Which class is the right base" -> Knowledge Pack, then verify the chosen
  name here before writing it.
- "Why did the server fail at runtime" -> `dayz-mod-studio-debugging`.

## Look up a symbol locally

```powershell
python scripts/api_lookup.py --root "P:\" --symbol CfgVehicles --kind class
python scripts/api_lookup.py --root "D:\Vanilla" --symbol requiredAddons --kind key --limit 20
```

The helper searches bounded text files, prints `file:line: kind: declaration`,
and stops at the limit. Exit `0` means matches found, `1` none, `2` a bad root
or arguments. Offline and read-only; open the file before quoting it.

## Source anchors

- `backend/mod_validator.py` — class/dependency checks and the vanilla-prefix
  heuristic.
- `backend/diagnostics.py` — `doctor` tool/server/client path checks.
- Workflow detail: [references/api-verification-workflow.md](references/api-verification-workflow.md)
