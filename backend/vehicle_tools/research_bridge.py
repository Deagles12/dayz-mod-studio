"""Run only frozen VehicleSeg reference checkpoints in the installed research runtime."""
import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
import torch

version,reference,sample,output=sys.argv[1:]
research=Path.cwd()
sys.path.insert(0,str(research/"work"))
from vehicle_pose import canonical_frame,apply_frame
from vehicleseg_pointnext import VehicleSeg

refs=Path(reference)
checkpoint,expected={
 "v2":(refs/"vehicleseg/iteration2/C_normalized4096_no_rotation/best.pt",
       "20bbbf40fb4d8243d6fd9fc41210d0dc4c9d676fe032cb9be0cbcdd75333b3d7"),
 "v5":(refs/"vehicleseg/v5/runs/loss/dice/4276/best.pt",
       "10a2c7930eada1475d6068518be946d2d71c8423161e28cf894a4a9af6e9f856"),
 "v6":(research/"outputs/vehicleseg/v6/final_pilot/D_b4_s4275/best.pt",
       "2dddbb9a94cba66379c709ac777cee369f75ced366811dd724dbd7061eb34b3e")
}[version]
with checkpoint.open("rb") as stream:
    if hashlib.file_digest(stream,"sha256").hexdigest()!=expected:
        raise ValueError("Checkpoint differs from the frozen reference.")
if not torch.cuda.is_available():
    raise RuntimeError("The installed reference inference backend needs CUDA.")
os.environ["VEHICLESEG_CUDA_FPS"]="1"
state=torch.load(checkpoint,map_location="cpu",weights_only=False)
if version=="v6":
    import vehicleseg_v6_features as adapter
    adapter.CHECKPOINT=refs/"vehicleseg/v5/runs/loss/dice/4276/best.pt"
    model=adapter.TextureAwareVehicleSeg("D")
else:
    model=VehicleSeg()
model.load_state_dict(state["model"],strict=True)
model.eval().cuda()
with np.load(sample,allow_pickle=False) as z:
    frame=canonical_frame(z["vertices"],z["triangles"])
    xyz=apply_frame(z["xyz"],frame)
    norms=np.asarray(z["normals"]@np.asarray(frame["axes"]),np.float32)
    predictions=[]
    with torch.inference_mode(),torch.autocast("cuda",dtype=torch.float16):
        for start in range(0,len(xyz),4096):
            end=start+4096
            x=torch.from_numpy(xyz[start:end][None].copy()).cuda()
            if version=="v6":
                y=model(x,torch.from_numpy(norms[start:end][None]).cuda(),torch.from_numpy(z["rgb"][start:end][None]).cuda(),
                        torch.from_numpy(z["texture_mask"][start:end][None]).cuda())[1]
            else:
                y=model(x)[0 if version=="v2" else 1]
            predictions.append(y[0].float().T.softmax(1).cpu().numpy())
    prob=np.concatenate(predictions)
    fine=["body","chassis","door","hood","trunk","wheel","seat","dashboard","steering_wheel","pedal","gear_shifter",
          "instrument","door_panel","interior_trim","glass","engine","suspension"]
    labels=["body_assembly","wheel_assembly","door_assembly"] if version=="v2" else fine
    result=[]
    for i,o in enumerate(z["names"]):
        pick=z["source"][:,0]==i
        n=int(pick.sum())
        if n<8:continue
        p=prob[pick].mean(0)
        accepted=[int(k) for k in np.argsort(p)[-3:][::-1]]
        if version=="v6":accepted=[k for k in accepted if k in (6,8)]
        if accepted:result.append({"object":str(o),"samples":n,
                            "roles":[{"role":labels[k],"score":round(float(p[k]),4)} for k in accepted]})
    info={"version":version,"ambiguousPose":bool(frame["ambiguous"]),"textureCoverage":round(float(z["texture_mask"].mean()),4),
          "suggestions":result,"detail":"Uncalibrated semantic suggestions. No mesh edits or physical instances. v6 reports only seat and steering candidates."}
    Path(output).write_text(json.dumps(info,ensure_ascii=False),encoding="utf8")
