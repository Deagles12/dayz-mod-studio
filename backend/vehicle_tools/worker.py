"""Typed Blender worker. The desktop sidecar prepares one JSON job per process."""
from collections import Counter
import json
import math
from pathlib import Path
import sys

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
texture_notes=[]


def objects():
    return [o for o in bpy.context.scene.objects if o.type=="MESH" and o.data.polygons and not o.get("ddm_archive")]


def bounds(selected):
    points=[o.matrix_world@v.co for o in selected for v in o.data.vertices]
    if not points:raise ValueError("Component has no mesh geometry.")
    return [Vector([fn(p[i] for p in points) for i in range(3)]) for fn in (min,max)]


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
        loaded_objects=[o for o in loaded.objects if o and o.type=="MESH" and o.data.polygons]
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
    target=choose() if action=="fit" else None
    donors=imported(job["source"],job.get("sourceObject"),textures=job.get("textures",[]))
    if target and len(donors)!=1:raise ValueError("Fit requires one donor component. Add and split a multi-part asset first.")
    if target:
        from fit_cabin import fit_transform
        old_lo,old_hi=bounds([target])
        new_lo,new_hi=bounds(donors)
        matrix,ratios=fit_transform(new_lo,new_hi,old_lo,old_hi,job.get("fitMode","uniform"))
        donors[0].matrix_world=matrix@donors[0].matrix_world
        result["fit"]={"scale":[round(float(x),4) for x in ratios],
            "scope":"Measured envelope; check clearances and material match.", "replaced":target.name}
        parent=target.parent
        if parent:keep_world_parent(donors[0],parent)
        archive(target)
    for obj in donors:
        if job.get("role"):obj["ddm_role"]=str(job["role"])[:80]

if action=="transform":
    obj=choose()
    scale=safe_vector(job.get("scale",[1,1,1]),.8,1.25)
    off=safe_vector(job.get("offset",[0,0,0]),-2.,2.)
    obj.scale=Vector([a*b for a,b in zip(obj.scale,scale)])
    mat=obj.matrix_world.copy()
    bpy.context.view_layer.update()
    if off.length>0:
        mat=obj.matrix_world.copy();mat.translation+=off;obj.matrix_world=mat
    result["transform"]={"scale":list(scale),"offsetM":list(off)}

if action=="material":
    import re
    obj=choose()
    color=str(job["color"])
    if not re.fullmatch(r"#[a-fA-F0-9]{6}",color):raise ValueError("Use a hex surface color.")
    def unit(key):
        val=job.get(key)
        if type(val) not in (int,float) or not math.isfinite(val) or not 0<=val<=1:
            raise ValueError("Surface values must be between 0 and 1.")
        return val
    def linear(x):return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
    mat=principled("DDM · "+obj.name[:45],tuple(linear(int(color[i:i+2],16)/255) for i in (1,3,5)),unit("roughness"),unit("metallic"))
    if job.get("texture"):
        path=Path(job["texture"]).resolve(strict=True)
        if path.suffix.lower() not in {".png",".jpg",".jpeg",".tga"} or not obj.data.uv_layers:
            raise ValueError("A PNG, JPG or TGA map requires existing UVs.")
        image=bpy.data.images.load(str(path),check_existing=True)
        image.pack();texture_input(mat,"Base Color",image)
    if obj.data.users>1:obj.data=obj.data.copy()
    obj.data.materials.clear();obj.data.materials.append(mat)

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

def describe(obj,verify=False):
    mesh=obj.data;mesh.calc_loop_triangles()
    lo,hi=bounds([obj])
    row={"name":obj.name,"triangles":len(mesh.loop_triangles),"faces":len(mesh.polygons),
         "sizeM":[round(x,4) for x in hi-lo],"materials":[m.name if m else "" for m in mesh.materials],
         "role":str(obj.get("ddm_role") or obj.get("role") or obj.get("component") or "unknown"),
         "source":str(obj.get("ddm_source","")),"review":obj.get("ddm_review"),
         "hidden":bool(obj.hide_get() or obj.hide_viewport)}
    if verify:
        dep=bpy.context.evaluated_depsgraph_get()
        ev=obj.evaluated_get(dep);data=ev.to_mesh()
        try:
            data.calc_loop_triangles()
            row["qa"]={"degenerate":sum(t.area<1e-11 for t in data.loop_triangles),
              "invalidCoordinates":sum(not all(math.isfinite(c) for c in v.co) for v in data.vertices),
              "invalidUV":sum(not all(math.isfinite(x) for x in li.uv) for uv in data.uv_layers for li in uv.data),
              "missingMaterial":sum(p.material_index>=len(data.materials) or data.materials[p.material_index] is None for p in data.polygons),
              "unpackedMaps":len({node.image.name for m in data.materials if m and m.use_nodes
                 for node in m.node_tree.nodes if node.type=="TEX_IMAGE" and node.image and node.image.source=="FILE" and not node.image.packed_file})}
        finally:ev.to_mesh_clear()
    return row

bpy.context.view_layer.update()
items=objects()
if action=="validate" and job.get("selected"):
    subject=choose()
    remaining=[o for o in items if o!=subject]
    dep=bpy.context.evaluated_depsgraph_get()
    histogram=overlap_by_parts(tree_with_owners([subject],dep),tree_with_owners(remaining,dep)) if remaining else {}
    result["overlap"]=[{"object":b,"trianglePairs":c} for (_,b),c in sorted(histogram.items(),key=lambda i:-i[1])[:30]]
    result["overlapScope"]="Selected visual surfaces. Contacts can be intended mounts; this is not a physics collision test."
summary={"components":[describe(o,action=="validate") for o in items],"operation":action,"result":result,
         "warnings":list(dict.fromkeys(texture_notes))[:16],
         "repairedSourceUVCorners":cleaned_uv}
if action not in ("validate","sample"):
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(stage/"vehicle.blend"),compress=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in items:
        if not o.hide_get() and not o.hide_viewport:
            o.select_set(True)
            parent=o.parent
            while parent and not parent.hide_viewport and not parent.hide_get():
                parent.select_set(True);parent=parent.parent
    if bpy.ops.export_scene.gltf(filepath=str(stage/"preview.glb"),export_format="GLB",
         use_selection=True,export_apply=True,export_attributes=True,export_animations=True,
         export_cameras=False,export_lights=False)!={"FINISHED"}:
        raise RuntimeError("GLB export failed.")
(stage/"scene.json").write_text(json.dumps(summary,ensure_ascii=False,allow_nan=False),encoding="utf8")
