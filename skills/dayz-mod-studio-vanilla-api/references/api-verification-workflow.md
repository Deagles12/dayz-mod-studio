# API verification workflow

Playbook for proving that a DayZ class, config key, or addon name is real
before it is written into a mod. Read-only, offline, reproducible.

## 1. State the question precisely

Bad: "does CfgVehicles work".
Good: "is `class CarScript` declared in vanilla, and which addon declares it".
Write the symbol, the config scope, and what you intend to do with it. This
decides the search pattern.

## 2. Choose the narrowest root

Prefer, in order:

1. A user-supplied vanilla source folder.
2. `P:\` if DayZ Tools Workbench has mounted it and the folder exists.
3. An extracted PBO copy with `config.cpp` files, not binarized `config.bin`.

Avoid searching the live server or client install for inheritance evidence.
Binarized configs preserve class names but strip comments, macros and include
boundaries, so a match there cannot prove which addon declares a base class.

## 3. Search for declarations, not mentions

| Need | Pattern |
|---|---|
| Class declaration | `class <Symbol>` optionally followed by `: <Base>` |
| Config key | `<Symbol> =` inside the expected class |
| Required addon | the addon name inside a `requiredAddons[]` block |
| Include hidden by macro | the macro name, then the file it expands to |

A mention in a comment, a string, or a `CfgPatches units[]` list is not a
declaration. Open the file and read it.

## 4. Read the declaration in context

For a class, capture:

- the exact name and case (DayZ class lookup is effectively case-sensitive in
  config path logs; Script identifiers are case-sensitive);
- the base class after `:`;
- the file and line;
- the enclosing addon folder, which usually indicates the owning PBO.

For a config key, capture:

- the class scope it sits in;
- whether it is an array, scalar, or nested class;
- any default that changes behavior when omitted.

## 5. Walk the inheritance chain

Repeat for the base class until you reach a class with no base. Record each
`file:line`. The addon that declares the base is the addon a consumer must
request in `requiredAddons`.

Rules:

- A base class in the same addon needs no extra `requiredAddons` entry.
- A base class in another addon needs that addon, directly or transitively.
- A class name that appears only inside a binarized PBO is unverified for
  inheritance until the source is available.

## 6. Cross-check dependencies

The `requiredAddons[]` list belongs on the addon that **declares** the symbol,
not on the addon that uses it. Studio's validator accepts an entry when the
name or PBO prefix is available through the project `addons`, `base`, or
`server_only` settings, or when it looks vanilla (`DZ_`, `DayZ`, `dayz`
prefixes). That heuristic suppresses a warning; it does not verify the class.

## 7. Record the evidence

Use a short block in the task report:

```text
Symbol:  CfgVehicles MyVehicleBase
Found:   P:\DZ\vehicles\config.cpp:412
Base:    CarScript -> P:\DZ\characters\config.cpp:88
Addon:   DZ_Vehicles (requiredAddons: DZ_Data, DZ_Scripts)
Checked: api_lookup.py --root P:\ --symbol MyVehicleBase --kind class
```

Negative result:

```text
Symbol:  CfgVehicles MyVehicleBase
Found:   none under P:\ (bounded search, limit 40)
Action:  treat as unverified; ask the user or use the DayZ Modding Knowledge Pack
```

## 8. Hand off what is not an existence question

Existence and inheritance are verifiable locally. Behavior, required slots,
damage zones, animation names and engine quirks are not; route them to the
external DayZ Modding Knowledge Pack and then verify the concrete symbol names
back in source.

## Common traps

- Searching only one addon subtree and concluding "does not exist".
- Quoting a class name from a `CfgPatches units[]` list as a declaration.
- Assuming a Workshop mod's PBO shows the same base class as its source: the
  binarizer can inline or rename intermediate classes.
- Ignoring macro includes, so the real declaration is in a `.hpp` file.
- Confusing a config class with a Script class of the same name.
