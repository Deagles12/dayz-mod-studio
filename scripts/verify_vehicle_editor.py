"""Integration checks for revision behavior, library reuse and authored body sections."""
from argparse import ArgumentParser
import base64
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from vehicle_studio import dispatch, inspect_glb, sha, PREVIEW_BLOCK


def validate_large_transport(root):
    """Use a legal embedded GLB above the old cap without shipping geometry."""
    scene=b'{"asset":{"version":"2.0"},"scenes":[{}],"scene":0}'
    scene+=b" "*(-len(scene)%4)
    size=66*1024**2
    identifier="a"*32
    folder=root/".ddm-vehicle"
    internal=folder/identifier
    internal.mkdir(parents=True)
    glb=internal/"preview.glb"
    with glb.open("wb") as stream:
        stream.write(struct.pack("<4sIIII",b"glTF",2,28+len(scene)+size,len(scene),0x4E4F534A))
        stream.write(scene)
        stream.write(struct.pack("<II",size,0x004E4942))
        stream.truncate(28+len(scene)+size)
    (folder/"project.json").write_text(json.dumps(dict(active=identifier,revisions=[identifier],settings={},journal=[],discovered=True)))
    expected=inspect_glb(glb)
    request=dict(workspace=str(root),revision=identifier)
    assert expected==dispatch(dict(command="vehiclePreviewSize",**request))
    import hashlib
    digest=hashlib.sha256()
    for offset in range(0,expected,PREVIEW_BLOCK):
        digest.update(base64.b64decode(dispatch(dict(command="vehiclePreviewChunk",offset=offset,**request))))
    assert digest.hexdigest()==sha(glb)
    print("GLB 66 MiB: chunked transport preserved SHA-256",flush=True)


def exercise(root, blender):
    subprocess.run([blender,"-b","--disable-autoexec","--python-exit-code","1","--python",
        str(Path(__file__).with_name("vehicle_editor_fixture.py")),"--",str(root)],check=True,stdout=subprocess.DEVNULL)
    def request(command,**args):
        return dispatch(dict(command="vehicle"+command,workspace=str(root),**args))
    def run(action,**args):
        return request("Run",action=action,**args)
    request("Settings",settings={"blender":blender})
    source=root/"section.blend"
    original=sha(source)
    base=run("import",source=str(source))
    assert len(base["scene"]["components"])==5
    for mode,zone,delta in [
        ("wheelbase",[-.63,-.25,0.],.12),("front",[1.46,1.8,0.],.10),("rear",[-1.8,-1.46,0.],.10),
        ("roof",[1.1,1.52,0.],.15),("width",[.72,1.05,0.],.12),("arch",[-1.2,.35,.29],.02),
    ]:
        preview=run("body",targets=["Body shell"],preview=True,bodyMode=mode,zone=zone,amount=delta)
        assert preview["revision"]==base["revision"]
        result=preview["candidate"]["scene"]["result"]["body"]
        assert result["vertices"]>0 and result["movedRigid"]==(2 if mode=="wheelbase" else 0)
        if mode=="wheelbase":assert result["mounts"]==1
        print(mode,result["vertices"],result["movedRigid"],flush=True)
        request("DiscardCandidate")
    try:run("body",targets=["Body shell"],preview=True,bodyMode="wheelbase",zone=[-1.35,-1.05,0.],amount=.12)
    except RuntimeError as exc:assert "Transition" in str(exc)
    else:raise AssertionError("Unsafe axle cut accepted")
    wheels=["wheel rear left","wheel rear right"]
    preview=run("fit",targets=wheels,source=str(root/"donor.blend"),fitMode="socket",preview=True)
    assert len(preview["candidate"]["scene"]["result"]["fit"]["placements"])==2
    fitted=request("ApplyCandidate")
    assert request("Undo")["revision"]==base["revision"]
    assert request("Redo")["revision"]==fitted["revision"]
    run("visibility",targets=["wheel rear left · donor"],visible=False)
    active=request("Status")
    hidden=next(o for o in active["scene"]["components"] if o["name"]=="wheel rear left · donor")
    assert hidden["hidden"]
    run("visibility",targets=[hidden["name"]],visible=True)
    run("savePart",targets=[hidden["name"]],partName="Verified test module",role="wheel")
    entries=[x for x in request("Catalog") if x["kind"]=="local"]
    assert len(entries)==1
    assert request("Thumbnails",ids=[entries[0]["id"]])[entries[0]["id"]]
    imported=run("import",catalogId=entries[0]["id"])
    assert len(imported["scene"]["components"])==1
    assert sha(source)==original
    print("Socket fit, apply/undo/redo, visibility, module save/preview/reuse: passed",flush=True)
    validate_large_transport(root/"transport")


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("--blender",required=True)
    parser.add_argument("--workspace")
    args=parser.parse_args()
    if args.workspace:
        root=Path(args.workspace).resolve()
        root.mkdir(exist_ok=False)
        exercise(root,args.blender)
    else:
        with TemporaryDirectory() as work:
            exercise(Path(work),args.blender)
