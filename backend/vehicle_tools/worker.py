"""Typed Blender worker. The desktop sidecar prepares one JSON job per process."""
from collections import Counter
import json
import math
from pathlib import Path
import sys
from uuid import uuid4

import addon_utils
import bpy
from mathutils import Matrix,Vector
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from vehicle_modeling_ops import (evaluated_triangles, tree_with_owners, overlap_by_parts,
                                  principled, texture_input, packed_image, keep_world_parent)
from dashboard_lattice import adaptive_fit

job=json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text(encoding="utf8"))
stage=Path(job["stage"])
action=job["action"]
cleaned_uv=0
body_imports=0
texture_notes=list(job.get("sourceWarnings",[]))


def objects():
    return [o for o in bpy.context.scene.objects if o.type=="MESH" and o.data.polygons and not o.get("ddm_archive")]


def bounds(selected):
    lows,highs=[],[]
    for obj in selected:
        coordinates=np.empty(3*len(obj.data.vertices),dtype=np.float32)
        if not len(coordinates):continue
        obj.data.vertices.foreach_get("co",coordinates)
        matrix=np.asarray(obj.matrix_world,dtype=np.float64)
        points=coordinates.reshape(-1,3)@matrix[:3,:3].T+matrix[:3,3]
        lows.append(points.min(axis=0));highs.append(points.max(axis=0))
    if not lows:raise ValueError("Component has no mesh geometry.")
    return Vector(np.min(lows,axis=0)),Vector(np.max(highs,axis=0))


def safe_vector(value,lo,hi):
    if not isinstance(value,list) or len(value)!=3 or not all(
          type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi for x in value):
        raise ValueError("Invalid transform vector.")
    return Vector(value)


def choose():
    obj=bpy.context.scene.objects.get(job.get("selected",""))
    if obj not in objects():
        raise ValueError("Select a current mesh component.")
    return obj


def targeted():
    names=job.get("targets") or [job.get("selected")]
    if not isinstance(names,list) or len(names)>512 or len(set(names))!=len(names):
        raise ValueError("Invalid component selection.")
    lookup={obj.name:obj for obj in objects()}
    if not names or any(name not in lookup for name in names):
        raise ValueError("Select current mesh components.")
    return [lookup[name] for name in names]


def has_selected_parent(obj,selection):
    parent=obj.parent
    while parent:
        if parent in selection:return True
        parent=parent.parent
    return False


def matrix_4(values):
    if not isinstance(values,(list,tuple)) or len(values)!=16 or not all(
        type(x) in (float,int) and math.isfinite(x) and abs(x)<10000 for x in values):
        raise ValueError("Invalid transform matrix.")
    m=Matrix([values[i:i+4] for i in range(0,16,4)])
    if tuple(m[3])!=(0.,0.,0.,1.) or abs(m.determinant())<1e-6:
        raise ValueError("The transform must be affine and invertible.")
    return m


def socket(obj):
    if "ddm_socket" in obj:
        return obj.matrix_world@matrix_4(list(obj["ddm_socket"]))
    return next((c.matrix_world.copy() for c in obj.children if c.type=="EMPTY" and c.name.startswith("DDM_SOCKET")),None)


def contacts(selected,limit=30):
    remaining=[o for o in objects() if o not in selected and not o.get("ddm_hidden") and not o.hide_viewport and not o.hide_get()]
    dep=bpy.context.evaluated_depsgraph_get()
    first=max(1500,40000//len(selected))
    second=max(1000,72000//max(1,len(remaining)))
    histogram=overlap_by_parts(tree_with_owners(selected,dep,triangle_limit=first),
                                tree_with_owners(remaining,dep,triangle_limit=second)) if remaining else {}
    return [{"subject":a,"object":b,"trianglePairs":c} for (a,b),c in sorted(histogram.items(),key=lambda i:-i[1])[:limit]]


def gap_mm(selected):
    rest=[o for o in objects() if o not in selected and not o.get("ddm_hidden") and not o.hide_viewport and not o.hide_get()]
    if not rest:return None
    tree,_=tree_with_owners(rest,bpy.context.evaluated_depsgraph_get(),triangle_limit=max(1000,72000//len(rest)))
    distances=[]
    for obj in selected:
        points=obj.data.vertices
        for i in range(0,len(points),max(1,len(points)//256)):
            near=tree.find_nearest(obj.matrix_world@points[i].co)
            if near[3] is not None:distances.append(near[3]*1000)
    if distances:
        distances.sort()
        return {"min":round(distances[0],2),"median":round(distances[len(distances)//2],2),"sampled":len(distances)}
    return None


def decorate_mlod(obj,file,authorized):
    """Bind included local PAA color maps to the primary UV set."""
    from DZObjectBuilder.io.data_paa import PAA_File
    root=Path(job["assetRoot"]).resolve() if job.get("assetRoot") else None
    paths={}
    if root:
        for value in authorized:
            p=(root/value).resolve()
            if p.is_relative_to(root) and p.is_file():
                paths.setdefault(p.name.casefold(),set()).add(p)
    source=file.parent.parent if file.parent.name.lower()=="proxy" else file.parent
    image_cache={}
    for material in obj.data.materials:
        if material is None:continue
        ref=material.a3ob_properties_material.texture_path
        base=Path(ref.replace("\\","/")).name
        if not base.lower().endswith(".paa"):continue
        segments=Path(ref.replace("\\","/")).parts
        matches=set(paths.get(base.casefold(),[]))
        for candidate in (source/Path(*segments[1:]),source/"data"/base,source/"data/base"/base):
            candidate=candidate.resolve()
            if candidate.is_relative_to(source.resolve()) and candidate.is_file():matches.add(candidate)
        if len(matches)!=1:
            texture_notes.append("Unresolved or ambiguous PAA: "+base)
            continue
        path=next(iter(matches))
        try:
            if path not in image_cache:
                with path.open("rb") as file_handle:data=PAA_File.read(file_handle)
                mip=next(m for m in data.mips if min(m.width,m.height)>=4 and max(m.width,m.height)<=1024)
                mip.decompress(data.type)
                if tag:=data.get_tagg("SWIZ"):mip.swizzle(tag.data)
                rgba=np.asarray(mip.data,np.float32).T.reshape(mip.height,mip.width,4)
                image_cache[path]=packed_image(base,rgba)
            material.use_nodes=True
            texture_input(material,"Base Color",image_cache[path])
        except Exception:
            texture_notes.append("Unusable PAA: "+base)


def repair_source_uv(obj):
    global cleaned_uv
    for layer in obj.data.uv_layers:
        mesh=obj.data
        for face in mesh.polygons:
            if any(not all(math.isfinite(x) for x in layer.data[i].uv) for i in face.loop_indices):
                x,y=sorted(range(3),key=lambda j:abs(face.normal[j]))[:2]
                for i in face.loop_indices:
                    co=mesh.vertices[mesh.loops[i].vertex_index].co
                    layer.data[i].uv=(co[x]*.5,co[y]*.5)
                    cleaned_uv+=1


def imported(source, source_object=None, fresh=False, textures=()):
    global body_imports
    source=Path(source)
    suffix=source.suffix.lower()
    before=set(bpy.context.scene.objects)
    if suffix==".blend" and fresh:
        bpy.ops.wm.open_mainfile(filepath=str(source),use_scripts=False)
        before=set()
    elif suffix==".blend":
        with bpy.data.libraries.load(str(source),link=False) as (available,loaded):
            if source_object and source_object not in available.objects:
                raise ValueError("Indexed library object not present in the BLEND.")
            loaded.objects=[source_object] if source_object else list(available.objects)
        loaded_objects=[o for o in loaded.objects if o and
                        (o.type=="MESH" and o.data.polygons or o.type in ("EMPTY","ARMATURE"))]
        for obj in loaded_objects:
            if obj.parent not in loaded_objects:
                world=obj.matrix_world.copy()
                obj.parent=None;obj.matrix_world=world
            bpy.context.scene.collection.objects.link(obj)
    elif suffix==".glb":
        bpy.ops.import_scene.gltf(filepath=str(source))
    elif suffix==".p3d":
        if not job.get("addon"):raise ValueError("MLOD needs the local DayZObjectBuilder add-on.")
        with source.open("rb") as stream:
            if stream.read(4)!=b"MLOD":raise ValueError("Not an authored MLOD.")
        sys.path.insert(0,job["addon"])
        if addon_utils.enable("DZObjectBuilder",default_set=True,persistent=False) is None:
            raise ValueError("DZObjectBuilder could not load.")
        status=bpy.ops.dzob.import_p3d(filepath=str(source),first_lod_only=True,proxy_action="CLEAR",
            sections="PRESERVE",absolute_paths=False,additional_data={"UV","MATERIALS","SELECTIONS","NORMALS"})
        if status!={"FINISHED"}:raise ValueError("DZObjectBuilder did not import the MLOD.")
        body_imports+=1
    result=[o for o in bpy.context.scene.objects if o not in before and o.type=="MESH" and o.data.polygons and not o.get("ddm_archive")]
    if not result:raise ValueError("Import has no readable visual mesh.")
    for obj in result:
        if suffix==".p3d":
            if obj.data.users>1:obj.data=obj.data.copy()
            decorate_mlod(obj,source,textures)
            repair_source_uv(obj)
        if not obj.get("ddm_source"):
            obj["ddm_source"]=str(job.get("provenance") or source.name) if not job.get("assembly") else source.name
    bpy.context.view_layer.update()
    return result


def archive(obj):
    obj["ddm_archive"]=True
    obj.hide_render=True
    obj.hide_set(True)
    obj.hide_viewport=True


if action=="import":
    original=Path(job["source"])
    if original.suffix.lower()!=".blend":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    if job.get("assembly"):
        proxies={}
        for item in job["assembly"]:
            src=item["source"]
            if src in proxies:
                obj=proxies[src].copy();bpy.context.scene.collection.objects.link(obj)
            else:
                part=imported(src)
                if len(part)!=1:raise ValueError("Indexed MLOD should have one visual mesh.")
                obj=proxies[src]=part[0]
            obj.name=f"{int(item['slot']):02d} · {Path(src).stem}"
            matrix=Matrix(item["matrix"]).to_4x4();matrix.translation=Vector(item["offset"])
            obj.matrix_world=matrix
        texture_notes.append("Indexed proxy placements loaded; external proxies outside the manifest were omitted.")
    else:
        imported(job["source"],fresh=True,textures=job.get("textures",[]))
        if original.suffix.lower()==".p3d":
            texture_notes.append("Direct MLOD import uses the highest visual LOD; external proxies are omitted.")
else:
    bpy.ops.wm.open_mainfile(filepath=job["sourceBlend"],use_scripts=False)

result={}
if action=="split":
    subject=choose()
    if subject.data.users>1:subject.data=subject.data.copy()
    count=len(subject.data.polygons)
    ledger="ddm_source_face" if "ddm_source_face" not in subject.data.attributes else "ddm_split_face"
    marker=subject.data.attributes.new(ledger,"INT","FACE")
    marker_name=marker.name
    marker.data.foreach_set("value",list(range(count)))
    source_object=subject.get("ddm_source_object",subject.name)
    def face_data(mesh,face):
        material=mesh.materials[face.material_index] if face.material_index<len(mesh.materials) else None
        return (material.name if material else "", tuple(tuple(mesh.vertices[i].co) for i in face.vertices),
                tuple((uv.name,tuple(tuple(uv.data[i].uv) for i in face.loop_indices)) for uv in mesh.uv_layers))
    original=[face_data(subject.data,face) for face in subject.data.polygons]
    before=set(objects())
    bpy.ops.object.select_all(action="DESELECT")
    subject.hide_set(False);subject.hide_viewport=False
    subject.select_set(True);bpy.context.view_layer.objects.active=subject
    bpy.ops.object.mode_set(mode="EDIT");bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.separate(type="LOOSE");bpy.ops.object.mode_set(mode="OBJECT")
    parts=[subject]+[o for o in objects() if o not in before]
    ids=[]
    for part in parts:
        if part!=subject:part["ddm_editor_id"]=uuid4().hex
        part["ddm_source_object"]=source_object
        attribute=part.data.attributes[marker_name]
        for face,index in zip(part.data.polygons,attribute.data):
            ids.append(index.value)
            if not 0<=index.value<count or face_data(part.data,face)!=original[index.value]:
                raise ValueError("Loose-part split changed source geometry, UVs or materials.")
        if ledger=="ddm_split_face":part.data.attributes.remove(attribute)
    if sorted(ids)!=list(range(count)):raise ValueError("Loose-part split did not preserve each source face once.")
    result["split"]={"parts":len(parts),"faces":count,"uvGeometryMaterialParity":True,
                     "scope":"Topological islands; review physical identity."}

if action in ("add","fit"):
    targets=targeted() if action=="fit" else []
    donors=imported(job["source"],job.get("sourceObject"),textures=job.get("textures",[]))
    if targets:
        if len(donors)!=1:raise ValueError("Fit requires one donor component.")
        if any(has_selected_parent(o,set(targets)) for o in targets):
            raise ValueError("Replace child mounts separately from their selected parents.")
        from fit_cabin import fit_transform
        donor=donors[0]
        original_world=donor.matrix_world.copy()
        donor_socket=socket(donor)
        donor_relative=original_world.inverted()@donor_socket if donor_socket else None
        for child in list(donor.children):
            if child.type=="EMPTY" and child.name.startswith("DDM_SOCKET"):
                bpy.data.objects.remove(child,do_unlink=True)
        if donor_relative:
            donor["ddm_socket"]=[float(x) for row in donor_relative for x in row]
        placements=[]
        new_donors=[]
        for index,target in enumerate(targets):
            obj=donor if index==0 else donor.copy()
            if index:bpy.context.scene.collection.objects.link(obj)
            mode=job.get("fitMode","uniform")
            old_lo,old_hi=bounds([target])
            before=original_world.copy()
            if mode=="socket":
                receiver=socket(target)
                if donor_socket is None or receiver is None:raise ValueError("Both components need an authored DDM socket.")
                obj.matrix_world=receiver@donor_socket.inverted()@before
                ratios=(1,1,1)
            else:
                donor_side=job.get("orientation","keep")
                if donor_side in ("positiveX","negativeX"):
                    positive=(old_lo.x+old_hi.x)*.5>0
                    if positive!=(donor_side=="positiveX"):before=Matrix.Diagonal((-1,1,1,1))@before
                obj.matrix_world=before
                bpy.context.view_layer.update()
                new_lo,new_hi=bounds([obj])
                matrix,ratios=fit_transform(new_lo,new_hi,old_lo,old_hi,mode)
                obj.matrix_world=matrix@before
            if target.parent:keep_world_parent(obj,target.parent)
            for child in list(target.children):
                if child.type!="EMPTY" or not child.name.startswith("DDM_SOCKET"):keep_world_parent(child,obj)
            obj["ddm_group"]=str(target.get("ddm_group",""))
            archive(target)
            obj.name=target.name+" · donor"
            new_donors.append(obj)
            bpy.context.view_layer.update()
            low,high=bounds([obj])
            placements.append({"replaced":target.name,"scale":[round(float(x),4) for x in ratios],"mode":mode,
                "sizeDeltaM":[round(float(x),4) for x in (high-low)-(old_hi-old_lo)]})
        donors=new_donors
        bpy.context.view_layer.update()
        result["fit"]={"placements":placements,"contacts":contacts(donors),"gapMM":gap_mm(donors),
                       "scope":"Sampled static geometry. Confirm clearances from the full meshes."}
    for obj in donors:
        if job.get("role"):obj["ddm_role"]=str(job["role"])[:80]

if action=="transform":
    targets=targeted()
    roots=[obj for obj in targets if not has_selected_parent(obj,set(targets))]
    if any(obj.animation_data or obj.constraints for obj in roots):
        raise ValueError("Direct transforms are blocked for animated or constrained roots.")
    if job.get("matrix"):
        delta=matrix_4(job["matrix"])
        for obj in roots:obj.matrix_world=delta@obj.matrix_world
    else:
        scale=safe_vector(job.get("scale",[1,1,1]),.8,1.25)
        off=safe_vector(job.get("offset",[0,0,0]),-2.,2.)
        for obj in roots:
            obj.scale=Vector([a*b for a,b in zip(obj.scale,scale)])
            bpy.context.view_layer.update()
            mat=obj.matrix_world.copy();mat.translation+=off;obj.matrix_world=mat
    result["transform"]={"objects":[obj.name for obj in roots]}

if action in ("visibility","group"):
    for obj in targeted():
        if action=="visibility":
            visible=bool(job.get("visible"))
            obj["ddm_hidden"]=not visible
            obj.hide_set(not visible)
            obj.hide_render=not visible
            if visible:obj.hide_viewport=False
        else:
            obj["ddm_group"]=str(job.get("group","")).strip()[:80]

if action=="material":
    import re
    targets=targeted()
    color=str(job["color"])
    if not re.fullmatch(r"#[a-fA-F0-9]{6}",color):raise ValueError("Use a hex surface color.")
    def unit(key):
        val=job.get(key)
        if type(val) not in (int,float) or not math.isfinite(val) or not 0<=val<=1:
            raise ValueError("Surface values must be between 0 and 1.")
        return val
    def linear(x):return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
    mat=principled("DDM · "+targets[0].name[:45],tuple(linear(int(color[i:i+2],16)/255) for i in (1,3,5)),unit("roughness"),unit("metallic"))
    if job.get("surface")=="glass":
        shader=next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
        shader.inputs["Alpha"].default_value=unit("opacity")
        shader.inputs["IOR"].default_value=1.45
        shader.inputs["Metallic"].default_value=0
        mat.surface_render_method="BLENDED"
    if job.get("texture"):
        path=Path(job["texture"]).resolve(strict=True)
        if path.suffix.lower() not in {".png",".jpg",".jpeg",".tga"} or any(not obj.data.uv_layers for obj in targets):
            raise ValueError("A PNG, JPG or TGA map requires existing UVs.")
        image=bpy.data.images.load(str(path),check_existing=True)
        image.pack();texture_input(mat,"Base Color",image)
    for obj in targets:
        if obj.data.users>1:obj.data=obj.data.copy()
        obj.data.materials.clear();obj.data.materials.append(mat)
        for face in obj.data.polygons:face.material_index=0

if action=="adaptive":
    path=Path(job["profile"]).resolve(strict=True)
    if path.suffix.lower()!=".json" or path.stat().st_size>1024**2:raise ValueError("Select a local dashboard profile JSON.")
    conf=json.loads(path.read_text(encoding="utf-8-sig"))
    if any(type(i) is not int or not 2<=i<=10 for i in conf["resolution"]):
        raise ValueError("Lattice resolution must be between 2 and 10 per axis.")
    obj=choose()
    scene=bpy.context.scene
    def binding(key,fallback):
        val=scene.objects.get(job.get(key) or conf.get(fallback,""))
        if val is None or val.type!="MESH":raise ValueError("Missing mesh binding: "+fallback)
        return val
    stock,liner,shell=(binding(a,b) for a,b in (("referenceObject","stock_dashboard"),("linerObject","liner"),("shellObject","shell")))
    coll=bpy.data.collections.new("DDM · Experimental dashboard");scene.collection.children.link(coll)
    obstacle={k:scene.objects.get(n) for k,n in conf.get("obstacles",{}).items()}
    obstacle={k:o for k,o in obstacle.items() if o is not None and o.type=="MESH"}
    obstacle.update(shell=shell,liner=liner)
    fit,cage,summary,ctrl=adaptive_fit(obj,stock,liner,shell,coll,conf,obstacle)
    fit.name=obj.name+" · candidate"
    fit["ddm_review"]="Experimental · clearance and appearance need approval"
    if fit.parent:keep_world_parent(cage,fit.parent)
    archive(obj)
    result["adaptive"]=summary
    result["reviewRequired"]=True
    (stage/"control_points.json").write_text(json.dumps(ctrl,indent=2),encoding="utf8")

if action=="sample":
    from sample_mesh import sample_scene
    sample_scene(objects(),stage)

if action=="body":
    from body_sections import body_edit
    result["body"]=body_edit(job,targeted(),objects(),bounds,safe_vector,contacts)
    result["reviewRequired"]=True


def save_module():
    keep=set(targeted())
    name=str(job.get("partName","")).strip()[:110]
    if not name:raise ValueError("Name the component or assembly.")
    role=str(job.get("role","unknown"))[:80]
    bpy.ops.file.pack_all()
    bad=[]
    for obj in keep:
        qa=describe(obj,True)["qa"]
        if any(qa[key] for key in ("invalidCoordinates","invalidUV","unpackedMaps")):bad.append(obj.name)
    if bad:raise ValueError("Resolve invalid geometry, UVs or texture files before saving: "+", ".join(bad[:5]))
    preserve=set(keep)
    for obj in keep:
        parent=obj.parent
        while parent:
            if parent.type=="MESH" and parent not in keep:
                matrix=obj.matrix_world.copy()
                obj.parent=None
                obj.matrix_world=matrix
                break
            preserve.add(parent)
            parent=parent.parent
        preserve.update(c for c in obj.children if c.type=="EMPTY" and c.name.startswith(("DDM_SOCKET","DDM_ANCHOR","MEMORY_")))
    for obj in list(bpy.context.scene.objects):
        if obj not in preserve:bpy.data.objects.remove(obj,do_unlink=True)
    for obj in keep:
        obj.hide_viewport=False;obj.hide_render=False;obj.hide_set(False)
        obj["ddm_hidden"]=False
    low,high=bounds(keep)
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(stage/"vehicle.blend"),compress=True)
    source=sorted({str(o.get("ddm_source","")) for o in keep if o.get("ddm_source")})
    return {"label":name,"role":role,"family":"Local","style":"","dimensions":[round(float(x),4) for x in high-low],
            "rights":"Locally saved. Verify source reuse rights before sharing.","review":"Local QA checked installed UV and maps.",
            "sourceNotes":source,"members":len(keep)},low,high


def render_module(low,high):
    scene=bpy.context.scene
    center=(low+high)*.5
    extent=max(.1,(high-low).length)
    camera=bpy.data.objects.new("Preview",bpy.data.cameras.new("Preview"))
    scene.collection.objects.link(camera)
    camera.location=center+Vector((1,-1.45,.83)).normalized()*extent*2
    camera.rotation_euler=(center-camera.location).to_track_quat("-Z","Y").to_euler()
    camera.data.type="ORTHO";camera.data.ortho_scale=extent*1.1
    scene.camera=camera
    scene.render.engine="BLENDER_WORKBENCH"
    scene.display.shading.light="STUDIO";scene.display.shading.color_type="MATERIAL"
    scene.display.shading.show_cavity=True
    scene.render.resolution_x=384;scene.render.resolution_y=256;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG"
    scene.render.filepath=str(stage/"thumbnail.png")
    bpy.ops.render.render(write_still=True)

def describe(obj,verify=False):
    mesh=obj.data;mesh.calc_loop_triangles()
    lo,hi=bounds([obj])
    row={"name":obj.name,"id":obj.get("ddm_editor_id"),"parent":obj.parent.name if obj.parent else None,
         "group":str(obj.get("ddm_group","")),"socket":socket(obj) is not None,
         "triangles":len(mesh.loop_triangles),"faces":len(mesh.polygons),
         "sizeM":[round(x,4) for x in hi-lo],"centerM":[round(x,4) for x in (lo+hi)*.5],
         "materials":[m.name if m else "" for m in mesh.materials],
         "role":str(obj.get("ddm_role") or obj.get("role") or obj.get("component") or "unknown"),
         "source":str(obj.get("ddm_source","")),"review":obj.get("ddm_review"),
         "hidden":bool(obj.get("ddm_hidden") or obj.hide_get() or obj.hide_viewport)}
    if verify:
        dep=bpy.context.evaluated_depsgraph_get()
        ev=obj.evaluated_get(dep);data=ev.to_mesh()
        try:
            data.calc_loop_triangles()
            def values(elements,attribute,width=1,dtype=np.float32):
                target=np.empty(len(elements)*width,dtype=dtype)
                if len(target):elements.foreach_get(attribute,target)
                return target.reshape(-1,width)
            has_material=np.asarray([m is not None for m in data.materials]+[False])
            material_ids=values(data.polygons,"material_index",dtype=np.int32).ravel()
            slots=material_ids.clip(0,len(data.materials))
            row["qa"]={"degenerate":int(np.count_nonzero(values(data.loop_triangles,"area")<1e-11)),
              "invalidCoordinates":int(np.count_nonzero(~np.isfinite(values(data.vertices,"co",3)).all(axis=1))),
              "invalidUV":sum(int(np.count_nonzero(~np.isfinite(values(uv.data,"uv",2)).all(axis=1))) for uv in data.uv_layers),
              "missingMaterial":int(np.count_nonzero((material_ids<0)|~has_material[slots])),
              "unpackedMaps":len({node.image.name for m in data.materials if m and m.use_nodes
                 for node in m.node_tree.nodes if node.type=="TEX_IMAGE" and node.image and node.image.source=="FILE" and not node.image.packed_file})}
        finally:ev.to_mesh_clear()
    return row

if action=="savePart":
    result["savedPart"],lo,hi=save_module()
    try:render_module(lo,hi)
    except Exception as exc:texture_notes.append("Thumbnail unavailable: "+str(exc)[:160])
bpy.context.view_layer.update()
items=objects()
seen=set()
for o in items:
    ident=o.get("ddm_editor_id")
    if not ident or ident in seen:o["ddm_editor_id"]=ident=uuid4().hex
    seen.add(ident)
if action=="validate" and job.get("selected"):
    result["overlap"]=contacts(targeted())
    result["overlapScope"]="Static visual surfaces, sampled on dense meshes. Contacts can be intended mounts."
summary={"components":[describe(o,action=="validate") for o in items],"operation":action,"result":result,
         "warnings":list(dict.fromkeys(texture_notes))[:16],
         "repairedSourceUVCorners":cleaned_uv}
if action not in ("validate","sample","savePart"):
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.file.pack_all()
    hidden=[o for o in items if o.get("ddm_hidden")]
    for o in hidden:o.hide_set(False)
    bpy.ops.object.select_all(action="DESELECT")
    for o in items:
        if not o.hide_get() and not o.hide_viewport:
            o.select_set(True)
            parent=o.parent
            while parent and not parent.hide_viewport and not parent.hide_get():
                parent.select_set(True);parent=parent.parent
    options=dict(
         use_selection=True,export_apply=True,export_attributes=True,export_animations=True,
         export_cameras=False,export_lights=False,export_extras=True)
    if bpy.ops.export_scene.gltf(filepath=str(stage/"preview.glb"),export_format="GLB",**options)!={"FINISHED"}:
        raise RuntimeError("GLB export failed.")
    if hidden:
        for o in hidden:o.select_set(False)
        if bpy.ops.export_scene.gltf(filepath=str(stage/"export.glb"),export_format="GLB",**options)!={"FINISHED"}:
            raise RuntimeError("Visible GLB export failed.")
        for o in hidden:o.hide_set(True)
    bpy.ops.wm.save_as_mainfile(filepath=str(stage/"vehicle.blend"),compress=True)
(stage/"scene.json").write_text(json.dumps(summary,ensure_ascii=False,allow_nan=False),encoding="utf8")
