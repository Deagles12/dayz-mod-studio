# DDM Vehicle Studio

DDM Vehicle Studio is the vehicle workspace in the Windows DayZ Mod Studio application. The viewport uses the existing Three.js preview. Blender runs locally in the background and applies typed jobs through the packaged Python sidecar.

## Start on Windows

1. Keep the application and `dayz-backend.exe` in the same folder. Launch **DDM Vehicle Studio.exe**. Windows requires the Microsoft Edge WebView2 runtime.
2. Choose or create a writable **Workspace**. In **Settings**, choose **Blender executable** if Blender was not detected. This build is exercised with Blender 4.5 LTS.
3. Import a GLB with embedded media, a local BLEND, or a native MLOD P3D. For MLOD, choose the folder that contains the installed `DZObjectBuilder` add-on. Direct MLOD opens one visual LOD. To load cached proxy placements for a catalogue vehicle, also choose the research workspace holding the indexed assembly manifest.
4. For the library, connect the donor `catalog.json`, the source asset root, and optionally the VehicleParts `manifest.json` beside `VehicleParts_Reviewed.blend`. Paths and media remain local. Catalogue metadata records the local rights, provenance and review notes. Confirm reuse rights with the asset owner before distributing derivatives.
5. Choose a component. The inspector can show candidate donors ranked by role and dimensions, add one, replace an existing component with a uniform or per-axis fit, or apply bounded scale and translation. **Split loose parts** follows disconnected topology. Review the resulting objects before treating them as physical parts.
6. Use **Surface** to set base color, roughness and metallic, with an optional PNG, JPG or TGA base-color map on existing UVs. Use **Inspect** to find invalid UVs, degenerate triangles, missing materials and surface contacts with the selected object. Check the cockpit and moving parts visually before using the result in DayZ.
7. Export to a new **BLEND** or **GLB** file. Use the history arrow to return to the preceding revision. The editable BLEND contains packed media where available. GLB includes the visible assembly. Both outputs reflect the imported or reconstructed visual scene.

## Review features

- VehicleSeg v2 gives coarse hints. v5 Dice seed 4276 offers fine proposals. v6 is scoped to the locally supported seat and steering-wheel classes. Set the research workspace and reference root to enable models for which compatible local runtime and weights exist. Inference uses the checkpoint fingerprint and appears in the journal. Review the outputs before assigning semantic labels.
- Dashboard lattice fitting is experimental. It needs a prepared JSON profile and named reference, liner and shell meshes. Compare pillar and cowl gaps and contacts with moving doors before keeping the revision.
- The **Commands** tab works with built-in text matching. Optionally type an installed Ollama model name to classify text locally. Supported commands request geometry validation, loose-part split or VehicleSeg. The UI confirms the action before running it.
- MLOD support is for authored MLOD only. Textures and assembly proxies depend on the local paths and manifests. ODOL inspection uses the existing Model Viewer. Physics, animation clearance over time, DayZ LOD authoring and PBO export are separate validation stages. Current GLB viewport transport is limited to 64 MiB.

## Local data and build

The project keeps Blender logs, job inputs, exports and revision metadata under `.ddm-vehicle` in the workspace. Keep that directory with the project to reopen previous work. It can contain paths to your private asset libraries. Copy only exported files that you intend to share.

Install Node.js, Python with PyInstaller, Rust with the MSVC desktop tooling, and WebView2. From a Windows developer shell:

```powershell
npm.cmd ci
npm.cmd run sidecar
npm.cmd exec -- tauri build --no-bundle
```

The portable Windows application is the release executable plus its sibling `dayz-backend.exe`. Build with `npm.cmd run desktop` if an NSIS installer is required. To exercise the integration with local test fixtures, run `python scripts/verify_vehicle_studio.py --help`. Keep checkpoint, library, renders, private asset paths and workspace revisions outside Git.
