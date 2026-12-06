"""Constrained local dashboard fitting for Blender. Source meshes are immutable."""
import hashlib
import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def surface(obj, depsgraph, evaluated=False):
    evaluated_obj = obj.evaluated_get(depsgraph) if evaluated else obj
    mesh = evaluated_obj.to_mesh() if evaluated else obj.data
    try:
        mesh.calc_loop_triangles()
        points = np.array([evaluated_obj.matrix_world @ v.co for v in mesh.vertices],dtype=np.float64)
        faces = [tuple(t.vertices) for t in mesh.loop_triangles if t.area>1e-12]
        return points, faces
    finally:
        if evaluated:
            evaluated_obj.to_mesh_clear()


def mesh_digest(mesh):
    """Hash face order, material bindings and all corner UVs; omit positions."""
    digest=hashlib.sha256()
    for face in mesh.polygons:
        digest.update(np.asarray([*face.vertices,-1,face.material_index],dtype=np.int32).tobytes())
    for layer in mesh.uv_layers:
        uv=np.empty(len(layer.data)*2,dtype=np.float32)
        layer.data.foreach_get("uv",uv)
        digest.update(layer.name.encode("utf8"))
        digest.update(uv.tobytes())
    for material in mesh.materials:
        digest.update((material.name if material else "").encode("utf8"))
    return digest.hexdigest()


def tree(points,triangles):
    return BVHTree.FromPolygons(points.tolist(),triangles,all_triangles=True)


def cast(bvh,origin,direction,limit):
    p,_,_,_=bvh.ray_cast(Vector(origin),Vector(direction),limit)
    return None if p is None else np.array(p,dtype=float)


def eased(x, start, end):
    x=np.clip((x-start)/(end-start),0.,1.)
    return x*x*(3-2*x)


def edge_weights(points,rules):
    x,y,z=np.asarray(points).T
    cowl=(1-eased(y,*rules["front_fade_y"]))*eased(z,*rules["front_fade_z"])
    wing=eased(abs(x),*rules["side_fade_x"])*(1-eased(y,*rules["side_fade_y"]))*eased(z,*rules["side_fade_z"])
    active=np.maximum(cowl,wing)
    for lo,hi in rules["protected_boxes"]:
        inside=((points>=lo)&(points<=hi)).all(1)
        active[inside]=0.
    return active


def protected_weights(obj,points,rules):
    weights=edge_weights(points,rules)
    mat_ok={i for i,m in enumerate(obj.data.materials) if m and
            any(m.name.startswith(stem) for stem in rules["deformable_material_prefixes"])}
    blocked=set()
    for p in obj.data.polygons:
        if p.material_index not in mat_ok:
            blocked.update(p.vertices)
    group_ids={g.index for g in obj.vertex_groups if g.name in rules["protected_groups"]}
    blocked.update(v.index for v in obj.data.vertices if any(g.group in group_ids and g.weight>.05 for g in v.groups))
    if blocked:
        weights[list(blocked)]=0.
    # Imported coincident seam vertices should follow the same displacement.
    quantized=np.rint(points/1e-5).astype(np.int64)
    _,inv=np.unique(quantized,axis=0,return_inverse=True)
    minimum=np.ones(inv.max()+1)
    np.minimum.at(minimum,inv,weights)
    return minimum[inv]


def lattice_weights(points,low,high,shape):
    """Piecewise linear tensor basis using Blender's U-fastest point ordering."""
    q=np.clip((np.asarray(points)-low)/(high-low),0.,1.)*(shape-1)
    lo=np.minimum(np.floor(q).astype(int),shape-2)
    frac=q-lo
    row=np.arange(len(q))
    result=np.zeros((len(q),int(np.prod(shape))))
    for dx in (0,1):
        for dy in (0,1):
            for dz in (0,1):
                off=np.array([dx,dy,dz])
                i=lo+off
                result[row,i[:,0]+shape[0]*(i[:,1]+shape[1]*i[:,2])]=np.prod(np.where(off,frac,1-frac),axis=1)
    return result


def diff_rows(shape):
    size=int(np.prod(shape))
    indices=np.arange(size).reshape(tuple(reversed(shape)))
    rows=[]
    for dim in range(3):
        axis=np.moveaxis(indices,dim,0)
        for a,b in zip(axis[:-1].flat,axis[1:].flat):
            r=np.zeros(size)
            r[a]=1;r[b]=-1
            rows.append(r)
    return np.array(rows)


def build_guides(donor, reference, liner, shell, settings):
    """Pair consistent first hits on stock dashboards/liners with editable donor controls."""
    rules=settings["weights"]
    points=[]; desired=[]; labels=[]; meta=[]; axes=[]
    def add(p,axis,wanted,kind,params):
        if p is None or wanted is None or edge_weights(np.array([p]),rules)[0]<.16:
            return
        delta=float(np.clip(wanted-p[axis],-settings["max_anchor_m"],settings["max_anchor_m"]))
        points.append(p); desired.append(delta); axes.append(axis);labels.append(kind)
        meta.append((kind,params,float(wanted)))
    for sign in (-1,1):
        for y in settings["side_y"]:
            for z in settings["side_z"]:
                ray=((sign*1.04,y,z),(-sign,0,0),.52)
                p=cast(donor,*ray);s=cast(reference,*ray);l=cast(liner,*ray);b=cast(shell,*ray)
                if p is None or s is None or min(abs(p[0]),abs(s[0]))<.62:
                    continue
                extent=abs(s[0])
                for hit in (l,b):
                    if hit is not None and .665<abs(hit[0])<.86:
                        extent=min(extent,abs(hit[0])-settings["side_clearance_m"])
                add(p,0,sign*extent,"side",(sign,y,z))
    for x in settings["cowl_x"]:
        for y in settings["cowl_y"]:
            ray=((x,y,1.52),(0,0,-1),.29)
            p=cast(donor,*ray);s=cast(reference,*ray)
            if p is not None and s is not None:
                add(p,2,s[2]-settings["top_margin_m"],"top",(x,y))
    for x in settings["front_x"]:
        for z in settings["front_z"]:
            ray=((x,-1.25,z),(0,1,0),.31)
            p=cast(donor,*ray);s=cast(reference,*ray)
            if p is not None and s is not None and p[1]<-1.045 and s[1]<-.97:
                add(p,1,max(s[1],p[1]+settings["cowl_retreat_m"]), "front",(x,z))
    if not points:
        raise ValueError("No valid landmark pairs. Check axis convention and aperture probes.")
    counts={kind:labels.count(kind) for kind in set(labels)}
    if counts.get("side",0)<4 or counts.get("top",0)<8 or counts.get("front",0)<4:
        raise ValueError(f"Insufficient ray-matched controls {counts}")
    return np.asarray(points),np.asarray(desired),np.asarray(axes),labels,meta


def solve_points(points,target,axes,labels,settings):
    shape=np.asarray(settings["resolution"],int)
    low,high=np.asarray(settings["volume_m"],float)
    if min(shape)<2 or np.any(high<=low):
        raise ValueError("Degenerate lattice")
    m=lattice_weights(points,low,high,shape)*edge_weights(points,settings["weights"])[:,None]
    size=m.shape[1]
    lap=diff_rows(shape)
    regularization=np.vstack((np.eye(size)*settings["damping"],lap*settings["smoothness"]))
    coeff=[]
    for axis in range(3):
        use=axes==axis
        multiplier=np.array([settings["guide_weights"][k] for k in labels])[use]
        A=np.vstack((m[use]*multiplier[:,None],regularization))
        b=np.r_[target[use]*multiplier,np.zeros(len(regularization))]
        coeff.append(np.linalg.lstsq(A,b,rcond=None)[0])
    return np.asarray(coeff).T.clip(-settings["max_control_m"],settings["max_control_m"])


def attach_lattice(obj,collection,weights,coeff,settings):
    shape=np.asarray(settings["resolution"],int)
    low,high=np.asarray(settings["volume_m"],float)
    data=bpy.data.lattices.new("Dashboard contact lattice")
    data.points_u,data.points_v,data.points_w=map(int,shape)
    data.interpolation_type_u=data.interpolation_type_v=data.interpolation_type_w="KEY_LINEAR"
    cage=bpy.data.objects.new("Dashboard | editable contact Lattice",data);collection.objects.link(cage)
    rest=np.asarray([p.co_deform for p in data.points],dtype=float)
    extent=rest.max(0)-rest.min(0)
    scale=(high-low)/extent
    cage.matrix_world=Matrix.Translation(Vector(low-rest.min(0)*scale))@Matrix.Diagonal([*scale,1.])
    for node,p,d in zip(data.points,rest,coeff):
        node.co_deform=p+d/scale
    group=obj.vertex_groups.new(name="Dashboard | deformable cowl and ears")
    # Blender vertex groups use float weights. Quantization is below 0.02 mm at the displacement cap.
    buckets=np.rint(weights*4096).astype(int)
    for n in np.unique(buckets):
        if n:
            group.add(np.flatnonzero(buckets==n).tolist(),float(n/4096),"REPLACE")
    modifier=obj.modifiers.new("Dashboard adaptive contact fit","LATTICE")
    modifier.object=cage
    modifier.vertex_group=group.name
    cage.hide_render=True; cage.hide_set(True)
    return cage


def guide_errors(baseline,adapted,meta):
    reports={}
    for kind,params,target in meta:
        if kind=="side":
            sign,y,z=params;origin=(sign*1.04,y,z);ray=(-sign,0,0);axis=0;reach=.52
        elif kind=="top":
            x,y=params;origin=(x,y,1.52);ray=(0,0,-1);axis=2;reach=.29
        else:
            x,z=params;origin=(x,-1.25,z);ray=(0,1,0);axis=1;reach=.31
        a=cast(baseline,origin,ray,reach); b=cast(adapted,origin,ray,reach)
        row=reports.setdefault(kind,{"total":0,"lost":0,"old":[],"new":[]})
        row["total"]+=1
        if a is None or b is None:
            row["lost"]+=1
            continue
        row["old"].append(abs(float(a[axis])-target)*1000.)
        row["new"].append(abs(float(b[axis])-target)*1000.)
    return {k:{"rays":v["total"],"lost":v["lost"],"paired":len(v["old"]),
               "baseline_mean_mm":round(float(np.mean(v["old"])),3) if v["old"] else None,
               "adaptive_mean_mm":round(float(np.mean(v["new"])),3) if v["new"] else None}
            for k,v in reports.items()}


def adaptive_fit(obj, reference, liner, shell, collection, settings, obstacles):
    """Create a copy and editable lattice, then measure the result against the fixed scene."""
    dep=bpy.context.evaluated_depsgraph_get()
    points,triangles=surface(obj,dep)
    ref=tree(*surface(reference,dep));lin=tree(*surface(liner,dep));body=tree(*surface(shell,dep))
    original=tree(points,triangles)
    controls,target,axes,labels,meta=build_guides(original,ref,lin,body,settings)
    coeff=solve_points(controls,target,axes,labels,settings)
    weights=protected_weights(obj,points,settings["weights"])
    low,high=np.asarray(settings["volume_m"],float)
    weights[np.any((points<low)|(points>high),axis=1)]=0.
    fitted=obj.copy(); fitted.data=obj.data.copy(); collection.objects.link(fitted)
    fitted.name="Nissan | adaptive dashboard"
    groups=rigid_detail_groups(fitted,points,settings.get("rigid_islands"))
    rigid=rigid_detail_key(fitted,points,groups,weights,coeff,settings)
    cage=attach_lattice(fitted,collection,weights,coeff,settings)
    bpy.context.view_layer.update()
    dep=bpy.context.evaluated_depsgraph_get()
    after,tri=surface(fitted,dep,True)
    assert len(after)==len(points)
    rendered=tree(after,tri)
    # Verify that the saved Blender lattice actually deforms the mesh as solved.
    movement=np.linalg.norm(after-points,axis=1)*1000.
    locked=weights==0
    if rigid:locked[list(rigid)]=False
    protected=float(movement[locked].max(initial=0.))
    rigid_error=max((np.linalg.norm(after[i]-points[i]-d) for i,d in rigid.items()),default=0.)
    edges=np.array([tuple(e.vertices) for e in obj.data.edges],int)
    a=np.linalg.norm(points[edges[:,1]]-points[edges[:,0]],axis=1)
    b=np.linalg.norm(after[edges[:,1]]-after[edges[:,0]],axis=1)
    editable=(weights[edges[:,0]]>0)|(weights[edges[:,1]]>0)
    use=(a>.002)&editable
    ratios=np.abs(b[use]/a[use]-1.)*100. if use.any() else np.array([0.])
    contacts={}
    for k,other in obstacles.items():
        fixed=tree(*surface(other,dep))
        contacts[k]=[len(original.overlap(fixed)),len(rendered.overlap(fixed))]
    mesh=fitted.evaluated_get(dep)
    evaluated_mesh=mesh.to_mesh()
    try:
        uv_ok=mesh_digest(obj.data)==mesh_digest(evaluated_mesh)
        no_new_degenerates=len(tri)>=len(triangles)
    finally:
        mesh.to_mesh_clear()
    info={"contacts_baseline_adaptive":contacts,
          "control_counts":{k:labels.count(k) for k in sorted(set(labels))},
          "paired_target_errors_mm":guide_errors(original,rendered,meta),
          "protected_vertices":int(locked.sum()),"rigid_islands":len(groups),"rigid_vertices":len(rigid),"rigid_max_shape_error_um":round(float(rigid_error)*1e6,4),"deformed_vertices":int((movement>.005).sum()),
          "protected_max_movement_um":round(protected*1000,4),"max_movement_mm":round(float(movement.max()),3),
          "edge_length_change_p95_pct":round(float(np.percentile(ratios,95)),3),
          "edge_length_change_max_pct_at_2mm":round(float(ratios.max()),3),
          "topology_uv_material_parity":uv_ok,"no_new_degenerate_triangles":no_new_degenerates}
    if protected>.002 or rigid_error>2e-6 or not uv_ok or not no_new_degenerates or not info["deformed_vertices"]:
        raise RuntimeError(f"Dashboard preservation failed: {info}")
    control_data=[{"kind":k,"point_m":p.tolist(),"axis":int(a),"requested_delta_m":float(t)}
                  for p,a,t,k in zip(controls,axes,target,labels)]
    return fitted,cage,info,control_data
def rigid_detail_groups(obj,points,preset):
    """Find small prequalified islands in a protected detail region."""
    if preset is None:
        return []
    quantized=np.rint(points/1e-5).astype(np.int64)
    _,inv=np.unique(quantized,axis=0,return_inverse=True)
    n=int(inv.max())+1
    parents=list(range(n))
    def root(i):
        while i!=parents[i]:
            parents[i]=parents[parents[i]]; i=parents[i]
        return i
    for e in obj.data.edges:
        a,b=(root(int(inv[i])) for i in e.vertices)
        parents[a]=b
    ids=np.array([root(int(i)) for i in inv])
    counts={}
    for p in obj.data.polygons:
        k=ids[p.vertices[0]];counts[k]=counts.get(k,0)+1
    lo,hi=np.asarray(preset["volume_m"],float)
    groups=[]
    candidates=ids[np.all((points>=lo)&(points<=hi),axis=1)]
    for k in np.unique(candidates):
        if not 0<counts.get(k,0)<=preset["max_faces"]:
            continue
        ix=np.flatnonzero(ids==k)
        if np.all((points[ix]>=lo)&(points[ix]<=hi)):
            groups.append(ix)
    return groups


def rigid_detail_key(obj,points,groups,weights,coeff,settings):
    if not groups:
        return {}
    low,high=np.asarray(settings["volume_m"],float)
    shape=np.asarray(settings["resolution"],int)
    basis=obj.shape_key_add(name="Basis")
    keys=obj.shape_key_add(name="Rigid defroster slats")
    keys.value=1.
    to_local=obj.matrix_world.to_3x3().inverted()
    result={}
    for ids in groups:
        center=points[ids].mean(0)
        shift=(lattice_weights(center[None,:],low,high,shape)@coeff)[0]*float(np.median(weights[ids]))
        delta=to_local@Vector(shift)
        for idx in ids:
            keys.data[int(idx)].co=basis.data[int(idx)].co+delta
            result[int(idx)]=shift
        weights[ids]=0.
    return result
