"""Bounded launcher for the user's optional local VehicleSeg inference runtime."""
import json
from pathlib import Path
import subprocess


def suggest(settings, stage, version,cancel=None,emit=lambda *args,**kwargs:None):
    from vehicle_studio import capability,CREATE_HIDDEN,wait_local
    if version not in ("v2","v5","v6") or not capability(settings)["vehicleSeg"].get(version):
        raise ValueError("Configure the matching VehicleSeg research runtime and reference library first.")
    root=Path(settings["research"])
    python=root/"work/vehicleseg_env/Scripts/python.exe"
    script=Path(__file__).with_name("vehicle_tools")/"research_bridge.py"
    output=stage/"suggestions.json"
    log=stage/"vehicleseg.log"
    with log.open("wb") as file:
        child=subprocess.Popen([str(python),str(script),version,settings["reference"],
            str(stage/"sample.npz"),str(output)],cwd=root,stdin=subprocess.DEVNULL,stdout=file,stderr=subprocess.STDOUT,
            creationflags=CREATE_HIDDEN)
        code=wait_local(child,cancel,emit,"VehicleSeg · "+version,200)
    if code or not output.is_file():
        lines=log.read_bytes()[-6000:].decode("utf8",errors="replace").splitlines()
        raise RuntimeError("VehicleSeg inference did not complete: "+" ".join(lines[-6:])[-800:])
    return json.loads(output.read_text(encoding="utf8"))
