---
name: dayz-mod-studio-workshop
description: "Use when publishing or updating a DayZ Mod Studio package on Steam Workshop, checking item ownership, creating the first item, handling the Workshop agreement, or recovering a failed, pending or uncertain publication. Never publish without explicit approval and --no-publish testing."
compatibility: "Windows 10/11 with signed-in Steam and steam_api64.dll in the DayZ client folder. Studio 2.4.0. Requires a locally tested package (tested.json). Publication is external and effectively irreversible."
metadata:
  version: "2.0.0"
  upstream: "https://github.com/Deagles12/dayz-mod-studio"
  audited: "2.4.0"
---

# Steam Workshop publication

## Purpose
Publish the exact locally verified package to a Steam Workshop item through the
Steam client API, then record a confirmed outcome. Publication is an external
side effect, not a build step. Shared constants:
[`../_shared/studio-facts.md`](../_shared/studio-facts.md).

## Activate when
- The user asks to check a Workshop item or owner.
- The user asks to create the first item or update an existing one.
- Publication failed, is `pending`/`uncertain`, or needs `retry-publish`.
- Title, description, preview or visibility is being set.

**Do not publish without explicit permission.** "Test it" is not permission. Use
`--no-publish` for every automated run; it vetoes publication even when
`publish_workshop` is saved true.

## Dependencies
- Signed-in Steam on this machine and DayZ's `steam_api64.dll`.
- A `tested.json` package whose inputs still match current sources.
- `steam_owner` exactly 17 digits, equal to the active Steam user.
- A configured `workshop` item and an accepted Workshop agreement.
- First item: title, description, PNG/JPEG preview, visibility
  `public|friends|private|unlisted`.

## 1. Confirm permission and target
Ask which item (existing ID/URL or new), first publication or update, intended
visibility, and whether title/description/preview/notes are approved. Never
publish to a public item as a side effect of build or test.

## 2. Preflight ownership and package
```powershell
& $backend --project "D:\Mods\MyMod" --json steam-owner
& $backend --project "D:\Mods\MyMod" --json workshop-check
& $backend --project "D:\Mods\MyMod" --json status
```

`steam-owner` returns the active SteamID64 and fails if Steam is signed out.
`workshop-check` returns `id`, `title`, `owner`, `status`: `owner` means DayZ app
221100 and the active account, `mismatch` means wrong app/owner, `unknown` means
not found/private/unavailable. Confirm `status.tested=true`, the intended
`localBuild.buildId`, and `sourcesChanged=false`. Do not publish on
`mismatch`/`unknown`.

## 3. Create the first item
```powershell
& $backend --project "D:\Mods\MyMod" --json config --set workshop_title "My Mod" --set workshop_description "What it does." --set workshop_preview "preview.png" --set workshop_visibility private --set steam_owner "76561198000000000"
& $backend --project "D:\Mods\MyMod" --json create-workshop
```

The app verifies the tests, creates the item for app 221100, saves the ID to
config and `workshop-draft.json`, then uploads or fails with the item URL when the
Steam agreement is required. If required, accept it on the item page and run
`publish`; do not create again. If creation timed out as `uncertain`, inspect
Steam items first; never create a duplicate.

## 4. Update an existing item
```powershell
& $backend --project "D:\Mods\MyMod" --json publish
```

Requires a tested current package, a numeric item ID/URL, a 17-digit matching
owner, and no prior `pending`/`uncertain` attempt for this build/item. The update
uploads content and `notes` as the changelog. Title, description, preview and
visibility apply only in the first-item flow; later metadata changes need
Steam's site, so do not promise them.

## 5. Handle the result
| Status | Meaning | Next |
|---|---|---|
| `confirmed` | Steam confirmed; records written. | Report the item URL only. |
| `failed` | Steam errored before confirmation. | Fix cause; `retry-publish`. |
| `pending` | In progress/interrupted. | Inspect Steam; do not retry blindly. |
| `uncertain` | Timeout/no confirmed result. | Check the item page; assume nothing. |
| `created` | Item exists; upload may be pending. | Accept agreement, then `publish`. |

## 6. Retry only a known failure
```powershell
& $backend --project "D:\Mods\MyMod" --json retry-publish
```

Reuses `tested.json` and does not rebuild. It refuses unless the prior attempt is
exactly `failed`. `pending`/`uncertain` stay blocked by design.

## 7. Never publish by accident
Before any `update`/`test`, confirm `publish_workshop` is false unless publication
is authorized. `--no-publish` or `DAYZ_STUDIO_NO_PUBLISH=1` returns
`PUBLICATION_BLOCKED` and uploads nothing; remove it only with explicit approval.

## Common errors
| Message or code | Fix |
|---|---|
| `The Steam API is unavailable. Sign in to Steam on this PC.` | Start/sign in Steam; verify the client path. |
| `The active Steam account differs from the configured SteamID64.` | Switch account or correct `steam_owner`. |
| `The selected item differs from the Steam draft.` | Resolve the conflict; do not overwrite another item. |
| `Accept the Steam Workshop agreement ...` | Accept it, then `publish`. |
| `Steam rejected item creation/update. EResult: N` | Look up EResult; fix cause; do not loop. |
| `No failed publication can be retried for this build.` | Use normal `publish` after checking state. |
| `PUBLICATION_BLOCKED` / `PUBLICATION_UNCERTAIN` | Respect the veto; inspect Steam first. |

## Safety and limitations
- Publication is public and may be irreversible. Require approval of item and visibility.
- Never ask for or print Steam passwords, tokens or 2FA.
- Never publish an unsigned/unverified package; `publish` requires `tested.json`.
- Do not create duplicate items to work around an uncertain result.
- Do not claim subscribers received an update; Steam propagation is external.
- `workshop-check` verifies app/owner, not content correctness.
- Private keys are never uploaded; the package contains only public keys.

## Source anchors
- `backend/workshop.py` — Steam init, item details, create/update, agreement.
- `backend/sidecar.py` — ID parsing, publish/create/retry, metadata.
- [`references/workshop-workflow.md`](references/workshop-workflow.md) — records,
  states, message fixes and failure matrix.
