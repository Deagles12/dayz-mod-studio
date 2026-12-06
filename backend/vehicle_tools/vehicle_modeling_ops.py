"""Small parameterized bpy operations for vehicle modeling and clearance checks."""
from collections import defaultdict
import bmesh
import bpy
import math
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def put_in_collection(obj, collection):
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    collection.objects.link(obj)
    return obj


def keep_world_parent(obj, parent):
    bpy.context.view_layer.update()
    world = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_world = world
    return obj


def mesh_part(name, vertices, faces, material, collection, uv=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    if material:
        mesh.materials.append(material)
    if uv:
        layer = mesh.uv_layers.new(name="Surface")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index]
    return obj


def add_bevel(obj, width, segments=2, angle=None):
    modifier = obj.modifiers.new("Manufactured edge radius", "BEVEL")
    modifier.width = width
    modifier.segments = segments
    if angle is not None:
        modifier.limit_method = "ANGLE"
        modifier.angle_limit = angle
    modifier.harden_normals = True
    normals = obj.modifiers.new("Area-weighted flat panels", "WEIGHTED_NORMAL")
    normals.keep_sharp = True
    return obj


def solid_profile(name, points, extrusion, material, collection, bevel=0):
    """Extrude an arbitrary ordered planar profile into a closed part."""
    n = len(points)
    top = [Vector(p) for p in points]
    bottom = [p + Vector(extrusion) for p in top]
    faces = [tuple(range(n)), tuple(reversed(range(n, 2*n)))]
    faces += [(j,(j+1)%n,(j+1)%n+n,j+n) for j in range(n)]
    obj = mesh_part(name, top+bottom, faces, material, collection)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    if bevel:
        add_bevel(obj, bevel)
    return obj


def rounded_block(name, center, dimensions, material, collection, bevel=.008):
    x,y,z = Vector(dimensions)/2
    cx,cy,cz = center
    points = [(cx+i,cy+j,cz+z) for i,j in ((-x,-y),(x,-y),(x,y),(-x,y))]
    return solid_profile(name, points, (0,0,-2*z), material, collection, bevel)


def cylinder(name, start, end, radius, material, collection, segments=16):
    a,b = Vector(start),Vector(end)
    axis = (b-a).normalized()
    u = axis.cross(Vector((0,0,1) if abs(axis.z)<.85 else (1,0,0))).normalized()
    v = axis.cross(u)
    profile = [a+radius*(u*math.cos(t)+v*math.sin(t))
               for t in (2*math.pi*i/segments for i in range(segments))]
    obj = solid_profile(name, profile, b-a, material, collection)
    for poly in obj.data.polygons:
        poly.use_smooth = len(poly.vertices)==4
    return obj


def sweep_section(name, stations, material, collection, close_path=False):
    """Join ordered section rings and cap the ends where the path is open."""
    n = len(stations[0])
    assert all(len(row)==n for row in stations)
    count = len(stations)
    faces = [(i*n+j,i*n+(j+1)%n,((i+1)%count)*n+(j+1)%n,((i+1)%count)*n+j)
             for i in range(count if close_path else count-1) for j in range(n)]
    if not close_path:
        faces += [tuple(reversed(range(n))),tuple(range((count-1)*n,count*n))]
    obj = mesh_part(name, [v for row in stations for v in row], faces, material, collection)
    bm=bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    return obj


def rounded_tube(name, points, radius, material, collection, segments=8, closed=False):
    points = [Vector(p) for p in points]
    stations = []
    for i,p in enumerate(points):
        previous = points[i-1] if i or closed else p
        following = points[(i+1)%len(points)] if i+1<len(points) or closed else p
        axis = (following-previous).normalized()
        u = axis.cross(Vector((1,0,0) if abs(axis.x)<.9 else (0,0,1))).normalized()
        v = axis.cross(u)
        ring = [p+radius*(u*math.cos(2*math.pi*j/segments)+v*math.sin(2*math.pi*j/segments))
                for j in range(segments)]
        stations.append(ring)
    obj=sweep_section(name,stations,material,collection,closed)
    for face in obj.data.polygons:
        face.use_smooth=len(face.vertices)==4
    return obj


def adopt_profile_mesh(target, source):
    """Replace a part's skin while preserving its animation, children and pivot."""
    bpy.context.view_layer.update()
    source.data.transform(target.matrix_world.inverted() @ source.matrix_world)
    target.data = source.data
    for modifier in list(target.modifiers):
        target.modifiers.remove(modifier)
    for modifier in source.modifiers:
        if modifier.type=="BEVEL":
            add_bevel(target,modifier.width,modifier.segments)
            break
    bpy.data.objects.remove(source, do_unlink=True)
    return target


def remove_faces(obj, predicate):
    """Delete only selected surface polygons and their orphaned vertices."""
    m=obj.data
    remove={p.index for p in m.polygons if predicate(p)}
    if not remove:
        return 0
    bm=bmesh.new()
    bm.from_mesh(m)
    bmesh.ops.delete(bm,geom=[f for f in bm.faces if f.index in remove],context="FACES")
    loose=[v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm,geom=loose,context="VERTS")
    bm.to_mesh(m)
    bm.free()
    m.update()
    return len(remove)


def remove_duplicate_surfaces(obj, distance=1e-5, keep_material_boundaries=True):
    """Drop coincident polygon copies without altering remaining coordinates or UV."""
    seen=set()
    def duplicate(p):
        vertices=tuple(sorted(tuple(round(d/distance) for d in obj.data.vertices[i].co) for i in p.vertices))
        key=(vertices,p.material_index if keep_material_boundaries else 0)
        if key in seen:
            return True
        seen.add(key)
        return False
    return remove_faces(obj,duplicate)


def reset_surface_normals(obj, smoothing_angle=None, dedupe=True):
    """Clear imported loop normals and preserve hard creases for a dominant surface."""
    if dedupe:
        count=remove_duplicate_surfaces(obj)
    else:
        count=0
    if obj.data.has_custom_normals:
        bpy.context.view_layer.objects.active=obj
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    for poly in obj.data.polygons:
        poly.use_smooth=smoothing_angle is not None
    if smoothing_angle is not None:
        bm=bmesh.new()
        bm.from_mesh(obj.data)
        for edge in bm.edges:
            edge.smooth=edge.is_manifold and edge.calc_face_angle(0)<smoothing_angle
        bm.to_mesh(obj.data)
        bm.free()
    obj.data.update()
    return count


def translate_assembly_world(obj,vector):
    """Move the hinge and its assembly by a closed-pose fitting offset."""
    bpy.context.view_layer.update()
    m=obj.matrix_world.copy()
    m.translation += Vector(vector)
    obj.matrix_world=m
    bpy.context.view_layer.update()


def principled(name, color, roughness, metallic=0):
    mat=bpy.data.materials.new(name)
    mat.use_nodes=True
    mat.diffuse_color=(*color,1)
    bsdf=mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value=(*color,1)
    bsdf.inputs["Roughness"].default_value=roughness
    bsdf.inputs["Metallic"].default_value=metallic
    return mat


def packed_image(name, channels, data_color=False):
    h,w,_=channels.shape
    image=bpy.data.images.new(name,w,h,alpha=True,is_data=data_color)
    image.pixels.foreach_set(np.asarray(channels,np.float32).reshape(-1))
    image.update()
    image.pack()
    return image


def texture_input(material, slot, image, use_normal_map=False):
    tree=material.node_tree
    image_node=tree.nodes.new("ShaderNodeTexImage")
    image_node.image=image
    bsdf=tree.nodes.get("Principled BSDF")
    if use_normal_map:
        normal=tree.nodes.new("ShaderNodeNormalMap")
        tree.links.new(image_node.outputs["Color"],normal.inputs["Color"])
        tree.links.new(normal.outputs["Normal"],bsdf.inputs[slot])
    else:
        tree.links.new(image_node.outputs["Color"],bsdf.inputs[slot])
    return image_node


def woven_material(name, color, size=256, pitch=8, seed=121):
    """Build tileable albedo, roughness and a tangent-space weave normal."""
    assert size % pitch==0
    yy,xx=np.indices((size,size))
    phase=math.tau/pitch
    grid=np.sin(xx*phase)*np.cos(yy*phase)
    rough=.76+.085*grid
    blend=1+.062*grid+.013*np.random.default_rng(seed).standard_normal(grid.shape)
    def rgba(c):
        arr=np.ones((size,size,4),np.float32)
        arr[:,:,:3]=c
        return arr
    albedo=rgba(np.clip(np.array(color)*blend[...,None],0,1))
    normals=rgba(np.stack([.5+.11*np.cos(xx*phase)*np.cos(yy*phase),
                           .5-.11*np.sin(xx*phase)*np.sin(yy*phase),
                           np.full(grid.shape,.986)],axis=-1))
    material=principled(name,tuple(color),.78)
    material.node_tree.nodes.get("Principled BSDF").inputs["Sheen Weight"].default_value=.26
    texture_input(material,"Base Color",packed_image(name+" albedo",albedo))
    texture_input(material,"Roughness",packed_image(name+" rough",rgba(rough[...,None]),True))
    texture_input(material,"Normal",packed_image(name+" normal",normals,True),True)
    return material


def evaluated_triangles(objects, depsgraph, transform=None, triangle_limit=None):
    """Return world triangles and owning object names for a shared BVH."""
    vertices=[]
    triangles=[]
    owners=[]
    for obj in objects:
        ev=obj.evaluated_get(depsgraph)
        mesh=ev.to_mesh()
        if mesh is None:
            continue
        try:
            mesh.calc_loop_triangles()
            start=len(vertices)
            pose=ev.matrix_world if transform is None else transform(obj,ev.matrix_world)
            vertices.extend(pose@v.co for v in mesh.vertices)
            stride=max(1,math.ceil(len(mesh.loop_triangles)/triangle_limit)) if triangle_limit else 1
            for index in range(0,len(mesh.loop_triangles),stride):
                t=mesh.loop_triangles[index]
                if t.area>1e-10:
                    triangles.append(tuple(start+i for i in t.vertices))
                    owners.append(obj.name)
        finally:
            ev.to_mesh_clear()
    return vertices,triangles,owners


def tree_with_owners(objects,depsgraph,transform=None,triangle_limit=None):
    vertices,triangles,owners=evaluated_triangles(objects,depsgraph,transform,triangle_limit)
    return BVHTree.FromPolygons(vertices,triangles,all_triangles=True),owners


def overlap_by_parts(a,b):
    first,owners_a=a
    second,owners_b=b
    pairs=defaultdict(int)
    for i,j in first.overlap(second):
        pairs[owners_a[i],owners_b[j]]+=1
    return dict(pairs)
def fit_radial_edge(ray_tree, side, station, axle_height, angles, radius_limits,
                    minimum_outer_width, ray_origin=2.0, sample_step=.005):
    """Fit a side aperture profile with body rays outside the wheel envelope."""
    low,high=radius_limits
    radii=[]
    for angle in angles:
        previous=None
        found=None
        sn,cs=math.sin(angle),math.cos(angle)
        for radius in np.arange(low,high+sample_step*.5,sample_step):
            origin=Vector((side*ray_origin,station+radius*cs,axle_height+radius*sn))
            hit,*_=ray_tree.ray_cast(origin,Vector((-side,0,0)),ray_origin-minimum_outer_width+.1)
            valid=hit is not None and abs(hit.x)>=minimum_outer_width
            if valid and previous is not None:
                found=float(previous)
                break
            previous=radius if valid else None
        radii.append(found)
    indices=[i for i,r in enumerate(radii) if r is not None]
    if len(indices)<3:
        raise ValueError("Too few body hits to fit arch")
    fit=np.interp(np.arange(len(radii)),indices,[radii[i] for i in indices])
    median=np.array([np.median(fit[max(0,i-2):i+3]) for i in range(len(fit))])
    return np.convolve(np.pad(median,1,mode="edge"),[.2,.6,.2],mode="valid")


def wheel_arch_section(name, side, station, axle_height, angles, radii,
                       flange_x, section_profile, material, collection):
    """Sweep measured radials and a cross-section in the vehicle's YZ arch plane."""
    rings=[]
    for theta,r,x in zip(angles,radii,flange_x):
        sn,cs=math.sin(theta),math.cos(theta)
        rings.append([(side*(x+dx),station+(r+dr)*cs,axle_height+(r+dr)*sn)
                      for dr,dx in section_profile])
    obj=sweep_section(name,rings,material,collection)
    for poly in obj.data.polygons:
        poly.use_smooth=len(poly.vertices)==4
    return obj


def join_meshes(objects, name, apply_modifiers=False):
    """Combine cosmetic meshes while retaining material slots and UV data."""
    if not objects:
        return None
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    if apply_modifiers:
        for obj in objects:
            bpy.context.view_layer.objects.active=obj
            for modifier in list(obj.modifiers):
                bpy.ops.object.modifier_apply(modifier=modifier.name)
    target=objects[0]
    bpy.context.view_layer.objects.active=target
    if len(objects)>1:
        bpy.ops.object.join()
    target.name=name
    return target
def separated_hinge_barrels(name, center, axis, radius, moving_length, fixed_length,
                            gap, material, moving_collection, fixed_collection, segments=14):
    """Build coaxial free-running barrel sections with a specified axial gap."""
    direction=Vector(axis).normalized()
    center=Vector(center)
    half=moving_length/2
    endpoints=[center-direction*half,center+direction*half]
    moving=cylinder(name+" | central barrel",*endpoints,radius,material,moving_collection,segments)
    fixed=[]
    for sign,edge in ((-1,endpoints[0]),(1,endpoints[1])):
        fixed.append(cylinder(name+" | end barrel",edge+sign*gap*direction,
                     edge+sign*(gap+fixed_length)*direction,radius,material,fixed_collection,segments))
    return moving,fixed
def limit_bevel_to_section(obj, fraction=.39, minimum_extent=1e-7):
    """Keep edge rounding below half the thin direction of a solid part."""
    vertices=obj.data.vertices
    if not vertices:
        return 0
    extent=[max(v.co[i] for v in vertices)-min(v.co[i] for v in vertices) for i in range(3)]
    nonzero=[x for x in extent if x>minimum_extent]
    if len(nonzero)<3:
        return 0
    limit=min(nonzero)*fraction
    edits=0
    for modifier in obj.modifiers:
        if modifier.type=="BEVEL" and modifier.width>limit:
            modifier.width=limit
            edits+=1
    return edits
def sample_closure_clearance(scene, closures, step=.25, independent_samples=0):
    """Check static and moving assemblies using evaluated geometry and sampled poses.

    'closures' maps semantic IDs to animated root mesh objects. Rigid descendants
    are part of their parent's leaf. Static objects are all other scene meshes.
    The optional cross-pose grid checks each pair when controls are operated
    independently. This is a sampled surface test, not a continuous solid solver.
    """
    from collections import Counter

    first,last=scene.frame_start,scene.frame_end
    scene.frame_set(first)
    bpy.context.view_layer.update()
    graph=bpy.context.evaluated_depsgraph_get()
    assemblies={k:[root]+[c for c in root.children_recursive if c.type=="MESH"]
                for k,root in closures.items()}
    moving={o for parts in assemblies.values() for o in parts}
    fixed=[o for o in scene.objects if o.type=="MESH" and o not in moving]
    def tree(data,matrix=None):
        vertices,triangles,owners=data
        if matrix is not None:
            vertices=[matrix@p for p in vertices]
        return BVHTree.FromPolygons(vertices,triangles,all_triangles=True),owners
    baked={k:evaluated_triangles(v,graph) for k,v in assemblies.items()}
    inverse={k:o.matrix_world.inverted() for k,o in closures.items()}
    fixed_tree=tree(evaluated_triangles(fixed,graph))
    names=list(closures)
    def poses(time):
        integral=math.floor(time)
        scene.frame_set(integral,subframe=time-integral)
        return {k:tree(baked[k],o.matrix_world@inverse[k]) for k,o in closures.items()}
    steps=max(1,math.ceil((last-first)/step))
    contacts=Counter()
    by_pair=defaultdict(list)
    frame_counts={}
    for i in range(steps+1):
        when=first+(last-first)*i/steps
        pools=poses(when)
        frame_pairs={}
        for moving_tree in pools.values():
            frame_pairs.update(overlap_by_parts(moving_tree,fixed_tree))
        for idx,n in enumerate(names):
            for other in names[idx+1:]:
                frame_pairs.update(overlap_by_parts(pools[n],pools[other]))
        for pair,count in frame_pairs.items():
            contacts[pair]+=count
            by_pair[pair].append((when,count))
        if frame_pairs:
            frame_counts[str(when)]=sum(frame_pairs.values())
    independent={"pose_count_per_panel":independent_samples,"pair_pose_checks":0,"intersecting_pair_poses":0}
    if independent_samples:
        independent_poses=[poses(float(t)) for t in np.linspace(first,last,independent_samples)]
        for idx,n in enumerate(names):
            for other in names[idx+1:]:
                for a in independent_poses:
                    for b in independent_poses:
                        independent["pair_pose_checks"]+=1
                        if a[n][0].overlap(b[other][0]):
                            independent["intersecting_pair_poses"]+=1
    scene.frame_set(first)
    return {"frames_sampled":steps+1,"intersecting_frames":len(frame_counts),
            "triangle_overlap_sum":sum(contacts.values()),"peak_triangle_contacts":max(frame_counts.values(),default=0),
            "contacts":[{"moving":a,"other":b,"triangle_contacts":total,
                         "frame_range":[by_pair[a,b][0][0],by_pair[a,b][-1][0]],
                         "peak_overlaps":max(p[1] for p in by_pair[a,b])} for (a,b),total in contacts.most_common()],
            "per_frame_counts":frame_counts,"independent_motion":independent}


def choose_clearance_offset(static_bvh, poses, triangle_indices, offsets):
    """Return the lowest-intersection rigid offset on a caller-defined candidate grid."""
    if not poses or not offsets:
        raise ValueError("Need pose samples and clearance candidates")
    results=[]
    for offset in offsets:
        d=Vector(offset)
        intersections=[]
        for vertices in poses:
            leaf=BVHTree.FromPolygons([p+d for p in vertices],triangle_indices,all_triangles=True)
            intersections.append(len(static_bvh.overlap(leaf)))
        results.append((sum(intersections),max(intersections),d.length,tuple(d),tuple(intersections)))
    return min(results)
