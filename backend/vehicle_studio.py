"""DDM Vehicle Studio local workspace and typed Blender job dispatch."""
from contextlib import contextmanager
from functools import lru_cache
import base64
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from uuid import uuid4

from model_export import blender_path, read_glb

TOOLS=Path(__file__).with_name("vehicle_tools")
ACTIONS={"import","split","fit","add","transform","material","validate","adaptive","sample","visibility","group","savePart","body"}
SAFE_PLANS={"validate","split","segment"}
SOURCE_EXT={".glb",".blend",".p3d"}
CREATE_HIDDEN=getattr(subprocess,"CREATE_NO_WINDOW",0)
GLB_LIMIT=512*1024**2
PREVIEW_BLOCK=2*1024**2


class Cancelled(RuntimeError):
    pass


def inspect_glb(path):
    length=path.stat().st_size
    if length<20 or length>GLB_LIMIT:
        raise ValueError("The editor supports embedded GLB files up to 512 MiB.")
    with path.open("rb") as stream:
        magic,version,size,header,tag=struct.unpack("<4sIII4s",stream.read(20))
        if (magic,version,size,tag)!=(b"glTF",2,length,b"JSON") or not 0<header<=min(length-20,32*1024**2):
            raise ValueError("Invalid GLB header.")
        model=json.loads(stream.read(header))
    if any("uri" in entry for key in ("buffers","images") for entry in model.get(key,[])):
        raise ValueError("GLB must contain its media.")
    return length


def timestamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def read_json(path,limit=12*1024**2):
    if not path.is_file() or path.stat().st_size>limit:
        raise ValueError("JSON file unavailable or too large")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path,value):
    temp=path.with_name(path.name+".pending")
    temp.write_text(json.dumps(value,ensure_ascii=True,indent=2,allow_nan=False),encoding="utf-8")
    os.replace(temp,path)


def path_under(root,value):
    p=(root/value).resolve(strict=True)
    if not p.is_relative_to(root.resolve()):
        raise ValueError("Path is outside its local library root")
    return p


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest() if hasattr(hashlib,"file_digest") else _sha(f)


def _sha(handle):
    digest=hashlib.sha256()
    for chunk in iter(lambda:handle.read(1024**2),b""):
        digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def lock(folder):
    with (folder/"session.lock").open("a+b") as file:
        if os.name=="nt":
            import msvcrt
            file.seek(0)
            try:msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:raise RuntimeError("This vehicle workspace is running another job.") from exc
            try:yield
            finally:
                file.seek(0);msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX)
            yield


def workspace(request):
    if not request.get("workspace"):
        raise ValueError("Choose a local vehicle workspace.")
    root=Path(request["workspace"]).resolve(strict=True)
    if not root.is_dir():raise ValueError("Workspace must be a directory")
    folder=root/".ddm-vehicle"
    folder.mkdir(exist_ok=True)
    return root,folder


def empty():
    return {"schema":1,"active":None,"revisions":[],"redo":[],"journal":[],"settings":{}}


def inventory(raw,settings):
    result=[]
    materials=set()
    references=[]
    for vehicle_no,row in enumerate(raw):
        result.append({"id":f"vehicle:{vehicle_no}","kind":"vehicle","label":row["label"],
            "family":row["model"],"role":"body","style":row.get("style",""),"bodyType":row.get("body_type",row.get("style","")),
            "dimensions":row.get("assembly_size_m"),"preview":row.get("previews",[None])[0],
            "rights":row.get("rights",""),"source":row["components"]["body"]["source"],
            "sha256":row["components"]["body"].get("sha256"),
            "qa":row["components"]["body"].get("qa",{}),"review":"Indexed full assembly; import all readable authored proxies" if settings.get("research") else "Body only unless a research index is configured."})
        for role,part in row["components"].items():
            result.append({"id":f"part:{vehicle_no}:{role}","kind":"part","label":row["label"]+" · "+role.replace("_"," "),
               "family":row["model"],"role":role,"style":row.get("style",""),"bodyType":row.get("body_type",row.get("style","")),"dimensions":part.get("size_m"),
               "preview":part.get("detail_preview") or row.get("previews",[None,None,None])[0 if role=="body" else 1 if role in {"seat","steering","trim","dashboard_group","cabin_assembly"} else 2],
               "rights":row.get("rights",""),"source":part["source"],"sha256":part.get("sha256"),
               "textures":part.get("textures",[]),"materials":part.get("rvmats",[]),"review":part.get("visual_decision",part.get("evidence","")),
               "qa":part.get("qa",{}),"warnings":part.get("admission",{}).get("review_reasons",[])})
            for resource in part.get("rvmats",[]):
                if not isinstance(resource,str) or resource in materials:continue
                materials.add(resource)
                references.append({"id":f"material:{len(materials)}","kind":"material","role":"material",
                    "label":Path(resource.replace("\\","/")).name,"family":row["model"],"style":row.get("style",""),
                    "review":f"RVMAT reference: {resource}. Use the Surface panel for local material edits.",
                    "rights":row.get("rights",""),"preview":part.get("detail_preview")})
    return result+references


@lru_cache(maxsize=12)
def indexed_json(path,modified,size):
    return read_json(path)


def cached_index(path):
    info=path.stat()
    return indexed_json(path,info.st_mtime_ns,info.st_size)


def catalog(settings):
    entries=[]
    if settings.get("catalog"):
        raw=cached_index(Path(settings["catalog"]))
        if not isinstance(raw,list) or len(raw)>256:raise ValueError("Unsupported catalog structure")
        entries=inventory(raw,settings)
    if settings.get("parts"):
        path=Path(settings["parts"])
        raw=cached_index(path)
        for index,part in enumerate(raw.get("reviewed_parts",[])+raw.get("reviewed_regions",[])):
            source=part["source"]
            family=source.split("/")[0]
            suffix=f"_island{part['island_id']}" if "island_id" in part else ""
            name=f"{part['slot']:02d}_{part['role']}_{family}{suffix}"
            info=part.get("preview",{})
            preview=part.get("preview_directory")
            if not preview and "page" in info:
                preview="interior_island_reviews" if suffix else "priority_proxy_reviews"
            preview=(preview+"/page_%02d.png"%info.get("page",0)) if preview else None
            rights=part.get("permissions",{}).get("reuse") or part.get("source_info",{}).get("approval",{}).get("component_reuse")
            entries.append({"id":f"library:{index}","kind":"library","label":family+" · "+part["role"].replace("_"," "),
                "family":family,"role":part["role"],"dimensions":part.get("dimensions_m"),
                "preview":preview,"previewTile":info,"rights":rights or "",
                "source":source,"object":name,"sha256":part.get("source_sha256"),"review":part.get("granularity","")})
    if settings.get("localLibrary"):
        root=Path(settings["localLibrary"]).resolve()
        for index in sorted(root.glob("*/entry.json")):
            if not index.resolve().is_relative_to(root) or not re.fullmatch("[a-f0-9]{32}",index.parent.name):continue
            try:
                entry=cached_index(index)
                entries.append(dict(entry,id="local:"+index.parent.name,kind="local",
                    source=index.parent.name+"/part.blend",preview=index.parent.name+"/preview.png"))
            except (ValueError,OSError,TypeError):continue
    return sorted(entries,key=lambda entry:entry["kind"]=="material")


def selected_catalog(settings,ident):
    row=next((e for e in catalog(settings) if e["id"]==ident),None)
    if row is None:raise ValueError("Choose a current catalog entry.")
    return row


def preview_for(settings,row):
    if not row.get("preview"):return None
    if row["kind"]=="local":
        base=Path(settings["localLibrary"])
    else:
        base=Path(settings["parts"] if row["kind"]=="library" else settings["catalog"]).parent
    if row["kind"]=="library":
        # Indexed review images intentionally sit alongside the library folder.
        base=base.parent
        value=Path(row["preview"])
        if value.parts and value.parts[0]=="..": value=Path(*value.parts[1:])
    else:
        value=Path(row["preview"])
    try:path=path_under(base,value)
    except (OSError,ValueError):return None
    if path.suffix.lower() not in (".jpg",".jpeg",".png") or path.stat().st_size>6*1024**2:return None
    return cached_image(path,path.stat().st_mtime_ns)


@lru_cache(maxsize=64)
def cached_image(path,modified):
    mime="png" if path.suffix.lower()==".png" else "jpeg"
    return f"data:image/{mime};base64,"+base64.b64encode(path.read_bytes()).decode("ascii")


def discover_settings(root,folder):
    options={}
    library=folder/"library"
    library.mkdir(exist_ok=True)
    options["localLibrary"]=str(library)
    known=Path.home()/"Documents/Codex"
    catalog_path=next((p for p in (
        *(parent/"outputs/vehicle_asset_catalog/catalog.json" for parent in (root,*root.parents)),
        *sorted(known.glob("*/*/outputs/vehicle_asset_catalog/catalog.json"),key=lambda p:p.stat().st_mtime_ns,reverse=True),
    ) if p.is_file()),None)
    if catalog_path:
        research=catalog_path.parents[2]
        options.update(catalog=str(catalog_path),research=str(research))
        parts=research/"outputs/vehicleseg/v6/vehicle_parts_library/manifest.json"
        if parts.is_file():options["parts"]=str(parts)
    for name,env,fallback in (
        ("assets","DDM_VEHICLE_ASSETS","E:/deagles-free-cars"),
        ("reference","DDM_VEHICLE_REFERENCES","D:/DayZ_Vehicle_References")):
        path=Path(os.environ.get(env,fallback))
        if path.is_dir():options[name]=str(path.resolve())
    if options.get("reference"):
        addon=Path(options["reference"])/"tools/DayZObjectBuilder"
        if (addon/"DZObjectBuilder/__init__.py").is_file():options["addon"]=str(addon)
    try:
        blender=blender_path()
    except OSError:
        blender=next(iter(sorted(Path("E:/SteamLibrary/steamapps/common").glob("Blender-*/blender-*/blender.exe"),reverse=True)),None)
    if blender:options["blender"]=str(blender)
    return options


def suggestion(settings,target,role):
    def score(row):
        d=row["dimensions"]
        if not d or not target or len(d)!=3 or len(target)!=3:return 10.
        if not all(isinstance(x,(float,int)) and x>0 and math.isfinite(x) for x in [*d,*target]):return 10.
        return round(sum(abs(math.log(a/b)) for a,b in zip(d,target))/3,3)
    candidates=[dict(r,fitDistance=score(r)) for r in catalog(settings)
                if r["kind"]!="vehicle" and r.get("role")==role and r.get("rights")]
    return sorted(candidates,key=lambda r:(r["fitDistance"],len(r.get("warnings",[])),r["label"]))[:8]


def capability(settings):
    try:
        found=Path(settings["blender"]).resolve(strict=True) if settings.get("blender") else blender_path()
        blender=str(found) if found.is_file() and found.name.lower()=="blender.exe" else None
    except OSError:blender=None
    addon=Path(settings.get("addon",""))/"DZObjectBuilder"/"__init__.py"
    research=Path(settings.get("research",""))
    library=Path(settings.get("reference",""))
    models={
      "v2":library/"vehicleseg/iteration2/C_normalized4096_no_rotation/best.pt",
      "v5":library/"vehicleseg/v5/runs/loss/dice/4276/best.pt",
      "v6":research/"outputs/vehicleseg/v6/final_pilot/D_b4_s4275/best.pt",
    }
    python=research/"work/vehicleseg_env/Scripts/python.exe"
    executable=bool(settings.get("research") and settings.get("reference") and python.is_file() and
                    (research/"work/vehicleseg_pointnext.py").is_file())
    return {"blender":blender,"mlod":bool(settings.get("addon") and addon.is_file()),
            "vehicleSeg":{k:executable and p.is_file() for k,p in models.items()}}


def revision_of(folder,state):
    rev=state.get("active")
    if rev is None:return None
    if not re.fullmatch(r"[a-f0-9]{32}",rev):raise ValueError("Invalid revision ID")
    return folder/rev


def snapshot(root,folder,state,event=None):
    active=revision_of(folder,state)
    summary=read_json(active/"scene.json") if active else None
    return {"workspace":str(root),"revision":state["active"],"settings":state["settings"],
            "capability":capability(state["settings"]),"scene":summary,"journal":state["journal"][-30:],
            "canUndo":len(state["revisions"])>1,"canRedo":bool(state.get("redo")),
            "candidate":state.get("candidate"),"event":event}


def valid_source(path):
    p=Path(path).resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in SOURCE_EXT:raise ValueError("Select a local GLB, BLEND or MLOD P3D")
    if p.suffix.lower()==".glb":
        inspect_glb(p)
    if p.suffix.lower()==".p3d":
        with p.open("rb") as f:
            if f.read(4)!=b"MLOD":raise ValueError("This importer accepts authored MLOD. Use the existing viewer for ODOL.")
    return p


def source_from_request(settings,request):
    if request.get("catalogId"):
        row=selected_catalog(settings,request["catalogId"])
        if row["kind"]=="material":raise ValueError("Use the Surface editor for a material reference.")
        if row["kind"]=="local":
            path=valid_source(path_under(Path(settings["localLibrary"]),row["source"]))
            if sha(path)!=row.get("sha256"):raise ValueError("Local module fingerprint differs.")
            return {"source":str(path),"provenance":row["label"]}
        if row["kind"]=="library":
            p=valid_source(Path(settings["parts"]).with_name("VehicleParts_Reviewed.blend"))
            return {"source":str(p),"sourceObject":row["object"],"provenance":row["source"]}
        if not settings.get("assets"):raise ValueError("Select the local asset root in Settings.")
        root=Path(settings["assets"])
        p=valid_source(path_under(root,row["source"]))
        if row.get("sha256") and sha(p)!=row["sha256"]:raise ValueError("Asset fingerprint differs from the catalog.")
        payload={"source":str(p),"provenance":row["source"],"textures":row.get("textures",[])}
        if row["kind"]=="vehicle" and request["action"]=="import" and settings.get("research"):
            index=Path(settings["research"])/"outputs/vehicleseg/v6/review_samples"/row["family"]/"manifest.json"
            if index.is_file():
                assets=[]
                for i,a in enumerate(read_json(index)["assets"]):
                    proxy=valid_source(path_under(root,a["asset"]))
                    if sha(proxy)!=a["sha256"]:raise ValueError("Indexed assembly fingerprint differs.")
                    assets.append({"source":str(proxy),"matrix":a["matrix"],"offset":a["offset"],"slot":i})
                payload["assembly"]=assets
        return payload
    return {"source":str(valid_source(request["source"]))}


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self,*_args,**_kwargs):
        raise ValueError("Local language-model request was redirected")


def plan(request):
    text=str(request.get("text","")).strip()
    if len(text)>900 or not text:raise ValueError("Enter a short operation request.")
    local=str(request.get("model","")).strip()
    if local:
        if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,90}",local):raise ValueError("Invalid local Ollama model name")
        data={"model":local,"stream":False,"format":"json","options":{"temperature":0},
              "messages":[{"role":"system","content":"Classify into one JSON action only: validate, split, segment, unsupported. No arguments."},
                          {"role":"user","content":text}]}
        req=Request("http://127.0.0.1:11434/api/chat",data=json.dumps(data).encode(),
                    headers={"Content-Type":"application/json"})
        try:
            with build_opener(ProxyHandler({}),DirectOnly()).open(req,timeout=25) as response:
                ans=json.loads(response.read(65536))
            action=json.loads(ans["message"]["content"])["action"]
        except (OSError,KeyError,ValueError) as exc:raise ValueError("The selected local Ollama model did not return a valid plan.") from exc
        origin="Ollama · localhost"
    else:
        lowered=text.casefold()
        action=next((a for a,terms in [
          ("validate",("перевір","check","validate")),("split",("розділ","розбир","split")),("segment",("vehicleseg","segment","підказ"))]
          if any(t in lowered for t in terms)),"unsupported")
        origin="Local command matching"
    return {"action":action if isinstance(action,str) and action in SAFE_PLANS else "unsupported","source":origin}


def run_in_blender(folder,state,req,emit,cancel=None):
    action=req.get("action")
    if action not in ACTIONS:raise ValueError("Unsupported vehicle operation")
    opts=state["settings"]
    caps=capability(opts)
    if not caps["blender"]:raise ValueError("Blender is unavailable. Set its executable in Settings.")
    active=revision_of(folder,state)
    if action!="import" and active is None:raise ValueError("Import a vehicle first.")
    ident=uuid4().hex
    stage=folder/ident
    stage.mkdir()
    incoming={k:req[k] for k in ("selected","targets","matrix","visible","group","color","roughness","metallic","surface","opacity","scale","offset","role","fitMode","profile","referenceObject","linerObject","shellObject","texture","bodyMode","amount","zone","heading","orientation","partName") if k in req}
    if action in ("import","fit","add"):
        incoming.update(source_from_request(opts,req))
        if Path(incoming["source"]).suffix.lower()==".p3d" and not caps["mlod"]:
            raise ValueError("Set the parent folder of the installed DZObjectBuilder add-on.")
    job={"action":action,"sourceBlend":str(active/"vehicle.blend") if active else None,
         "sourceWarnings":read_json(active/"scene.json").get("warnings",[]) if active and action!="import" else [],
         "stage":str(stage),"addon":opts.get("addon"),"assetRoot":opts.get("assets"),**incoming}
    write_json(stage/"job.json",job)
    emit("progress",text="Blender · "+action,stage=1,seconds=0)
    log=stage/"blender.log"
    with log.open("wb") as handle:
        child=subprocess.Popen([caps["blender"],"-b","--disable-autoexec","--python-exit-code","11",
            "--python",str(TOOLS/"worker.py"),"--",str(stage/"job.json")],
            cwd=stage,stdin=subprocess.DEVNULL,stdout=handle,stderr=subprocess.STDOUT,creationflags=CREATE_HIDDEN)
        wait_local(child,cancel,emit,"Blender · "+action,600)
    if child.returncode or not (stage/"scene.json").is_file():
        lines=log.read_bytes()[-7500:].decode("utf-8",errors="replace").splitlines()
        raise RuntimeError("Blender could not complete the job. "+ " ".join(lines[-10:])[-1350:])
    return ident,stage,read_json(stage/"scene.json")


def wait_local(child,cancel,emit,label,timeout):
    start=time.monotonic()
    try:
        while child.poll() is None:
            if cancel and cancel.is_set():raise Cancelled("Operation cancelled. Current revision preserved.")
            seconds=int(time.monotonic()-start)
            if seconds>=timeout:raise TimeoutError(f"{label} timed out after {timeout} seconds.")
            emit("progress",text=label,stage=1,seconds=seconds)
            if cancel:cancel.wait(1)
            else:time.sleep(1)
        if cancel and cancel.is_set():raise Cancelled("Operation cancelled. Current revision preserved.")
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    return child.returncode


def dispatch(request,emit=lambda *args,**kwargs:None,cancel=None):
    verb=request["command"]
    if verb=="vehiclePlan":return plan(request)
    root,folder=workspace(request)
    path=folder/"project.json"
    with lock(folder):
        state=read_json(path) if path.exists() else empty()
        if not state.get("discovered"):
            state["settings"]={**discover_settings(root,folder),**state["settings"]}
            state["discovered"]=True
            write_json(path,state)
        settings=state["settings"]
        action=None
        if verb=="vehicleSettings":
            if state.get("candidate"):raise ValueError("Apply or discard the candidate before changing settings.")
            fields={"blender","addon","catalog","assets","parts","research","reference","localLibrary"}
            for k,value in request.get("settings",{}).items():
                if k not in fields or not isinstance(value,str):raise ValueError("Invalid settings field")
                if value:
                    setting=Path(value).resolve(strict=True)
                    if k in {"catalog","parts"} and (not setting.is_file() or setting.suffix.lower()!=".json"):
                        raise ValueError("Select an index JSON file.")
                    if k in {"addon","assets","research","reference","localLibrary"} and not setting.is_dir():
                        raise ValueError("Select a local directory.")
                    if k=="blender" and (not setting.is_file() or setting.name.lower()!="blender.exe"):
                        raise ValueError("Select the local blender.exe file.")
                    settings[k]=str(setting)
                else:settings.pop(k,None)
            write_json(path,state)
        elif verb=="vehicleCatalog":return catalog(settings)
        elif verb=="vehicleCard":return preview_for(settings,selected_catalog(settings,request["id"]))
        elif verb=="vehicleThumbnails":
            ids=request.get("ids")
            if not isinstance(ids,list) or len(ids)>8:raise ValueError("Choose up to eight preview images.")
            by_id={r["id"]:r for r in catalog(settings)}
            def thumb(row):
                data=preview_for(settings,row)
                return data if data and len(data)<800000 else None
            return {i:thumb(by_id[i]) for i in ids if i in by_id}
        elif verb=="vehicleDonors":return suggestion(settings,request.get("dimensions"),request["role"])
        elif verb=="vehiclePreview":
            active=revision_of(folder,state)
            return base64.b64encode(read_glb(active/"preview.glb")[1]).decode("ascii") if active else None
        elif verb in ("vehiclePreviewSize","vehiclePreviewChunk"):
            ident=request["revision"]
            allowed={state.get("active"),(state.get("candidate") or {}).get("revision")}
            if not isinstance(ident,str) or ident not in allowed or not re.fullmatch("[a-f0-9]{32}",ident):
                raise ValueError("Unknown viewport revision.")
            glb=folder/ident/"preview.glb"
            if verb=="vehiclePreviewSize":return inspect_glb(glb)
            offset=request["offset"]
            if type(offset) is not int or offset<0 or offset%PREVIEW_BLOCK or offset>=glb.stat().st_size:
                raise ValueError("Invalid preview offset.")
            with glb.open("rb") as stream:
                stream.seek(offset)
                return base64.b64encode(stream.read(PREVIEW_BLOCK)).decode("ascii")
        elif verb in ("vehicleUndo","vehicleRedo","vehicleApplyCandidate","vehicleDiscardCandidate"):
            redo=state.setdefault("redo",[])
            candidate=state.pop("candidate",None)
            if verb=="vehicleUndo" and len(state["revisions"])>1:
                redo.append(state["revisions"].pop())
                state["active"]=state["revisions"][-1]
                action="undo"
            elif verb=="vehicleRedo" and redo:
                state["active"]=redo.pop()
                state["revisions"].append(state["active"])
                action="redo"
            elif verb=="vehicleApplyCandidate" and candidate and candidate["base"]==state["active"]:
                state["active"]=candidate["revision"]
                state["revisions"].append(state["active"])
                redo.clear()
                action="apply "+candidate["action"]
            elif candidate:
                action="discard preview"
        elif verb=="vehicleExport":
            active=revision_of(folder,state)
            destination=Path(request["destination"]).resolve()
            if active is None or destination.suffix.lower() not in (".blend",".glb"):
                raise ValueError("Choose an export path with .blend or .glb.")
            if destination.exists() or destination.is_relative_to(folder):
                raise ValueError("Use a new output file outside the workspace revision store.")
            prefix="vehicle.blend" if destination.suffix.lower()==".blend" else "preview.glb"
            if prefix=="preview.glb" and (active/"export.glb").is_file():prefix="export.glb"
            with (active/prefix).open("rb") as src, destination.open("xb") as out:
                shutil.copyfileobj(src,out)
            action="export "+destination.name
        elif verb=="vehicleRun":
            if state.get("candidate"):raise ValueError("Apply or discard the existing candidate first.")
            try:
                ident,stage,summary=run_in_blender(folder,state,request,emit,cancel)
                action=request["action"]
                if action=="sample":
                    from vehicle_seg import suggest
                    hint=suggest(settings,stage,request.get("version","v5"),cancel,emit)
                    action="VehicleSeg "+hint["version"]
                    state["journal"].append({"date":timestamp(),"action":action,"status":"review","detail":hint["detail"]})
                    write_json(path,state)
                    return snapshot(root,folder,state,hint)
                elif action=="savePart":
                    root_library=Path(settings.get("localLibrary") or folder/"library")
                    root_library.mkdir(parents=True,exist_ok=True)
                    module=root_library/ident
                    module.mkdir()
                    saved=module/"part.blend"
                    shutil.copy2(stage/"vehicle.blend",saved)
                    if (stage/"thumbnail.png").is_file():shutil.copy2(stage/"thumbnail.png",module/"preview.png")
                    entry=dict(summary["result"]["savedPart"],sha256=sha(saved))
                    write_json(module/"entry.json",entry)
                    state["journal"].append({"date":timestamp(),"action":action,"status":"complete","detail":entry["label"]})
                    write_json(path,state)
                    return snapshot(root,folder,state)
                elif action=="validate":
                    state["journal"].append({"date":timestamp(),"action":action,"status":"complete","detail":"Geometry and surface contacts"})
                    write_json(path,state)
                    return snapshot(root,folder,state,summary)
                if not (stage/"vehicle.blend").exists() or not (stage/"preview.glb").exists():
                    raise RuntimeError("Blender did not produce a complete revision.")
                if action in ("body","adaptive") or request.get("preview") and action!="import":
                    state["candidate"]={"revision":ident,"base":state["active"],"action":action,"scene":summary}
                    action="preview "+action
                else:
                    state.pop("candidate",None)
                    state["active"]=ident
                    state["revisions"].append(ident)
                    state["redo"]=[]
            except Exception as exc:
                state["journal"].append({"date":timestamp(),"action":str(request.get("action","job")),"status":"cancelled" if isinstance(exc,Cancelled) else "failed","detail":str(exc)[:1000]})
                write_json(path,state)
                raise
        elif verb!="vehicleStatus":
            raise ValueError("Unknown vehicle command")
        if action:
            state["journal"].append({"date":timestamp(),"action":action,"status":"complete"})
            write_json(path,state)
        return snapshot(root,folder,state)
