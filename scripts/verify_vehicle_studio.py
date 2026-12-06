import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from vehicle_studio import dispatch, sha


def smoke(args, root):
    def cmd(verb, **values):
        return dispatch(dict(command=verb, workspace=str(root), **values))

    def run(action, **values):
        state = cmd("vehicleRun", action=action, **values)
        print(action, len(state["scene"]["components"]), flush=True)
        return state

    source_hash = sha(args.source)
    settings = {key: str(val) for key, val in vars(args).items()
                if val and key not in ("source", "donor", "mlod", "workspace", "assembly")}
    cmd("vehicleSettings", settings=settings)
    if args.catalog:
        rows = cmd("vehicleCatalog")
        assert rows and cmd("vehicleCard", id=rows[0]["id"])
        assert cmd("vehicleDonors", role="seat", dimensions=[0.5, 0.5, 0.7])
        print("catalog", len(rows), flush=True)
    assert cmd("vehiclePlan", text="перевір геометрію")["action"] == "validate"
    state = run("import", source=str(args.source))
    part = max(state["scene"]["components"], key=lambda row: row["faces"])["name"]
    assert len(cmd("vehiclePreview")) > 100
    assert run("validate", selected=part)["revision"] == state["revision"]
    split = run("split", selected=part)
    print("islands", split["scene"]["result"]["split"]["parts"], flush=True)
    run("transform", selected=part, scale=[1.02, 1, 1], offset=[0, 0, 0.001])
    run("material", selected=part, color="#213444", roughness=0.5, metallic=0.3)
    if args.donor:
        added = run("add", source=str(args.donor))
        donor = next(o["name"] for o in added["scene"]["components"] if o["source"] == args.donor.name)
        run("fit", selected=donor, source=str(args.donor), fitMode="uniform")
    for extension in ("glb", "blend"):
        destination = root / ("roundtrip." + extension)
        cmd("vehicleExport", destination=str(destination))
        assert destination.stat().st_size > 250
    assert cmd("vehicleUndo")["canUndo"]
    run("import", source=str(root / "roundtrip.blend"))
    if args.mlod:
        run("import", source=str(args.mlod))
    if args.assembly:
        state = run("import", catalogId=args.assembly)
        assert len(state["scene"]["components"]) > 1
    assert sha(args.source) == source_hash


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Exercise local DDM jobs with user-provided fixtures.")
    for field in ("source", "blender", "catalog", "parts", "assets", "research", "reference", "addon", "donor", "mlod", "workspace"):
        parser.add_argument("--" + field, required=field in ("source", "blender"),
                            type=lambda value: Path(value).resolve())
    parser.add_argument("--assembly")
    args = parser.parse_args()
    if args.workspace:
        args.workspace.mkdir(exist_ok=True)
        smoke(args, args.workspace)
    else:
        with TemporaryDirectory() as directory:
            smoke(args, Path(directory))
