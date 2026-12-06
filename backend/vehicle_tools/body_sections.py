"""Localized vehicle body edits in a confirmed Blender vehicle coordinate frame."""
import math

import bpy
from mathutils import Vector


def affine_safe(obj):
    mesh=obj.data
    if len(obj.modifiers) or mesh.shape_keys or obj.find_armature() is not None:return False
    while obj:
        if obj.animation_data or obj.constraints:return False
        obj=obj.parent
    return True


def geometry_state(mesh):
    mesh.calc_loop_triangles()
    return sum(t.area<=1e-11 for t in mesh.loop_triangles)


def body_edit(job, shells, components, bounds, vector, contact_check):
    # The pose is explicit. X is across the vehicle, Y length, Z up; all values are meters.
    mode=job.get("bodyMode")
    if mode not in ("wheelbase","front","rear","roof","width","arch"):
        raise ValueError("This Body Designer operation needs an authored compatible module.")
    amount=job.get("amount")
    if type(amount) not in (int,float) or not math.isfinite(amount) or not .001<=abs(amount)<=.35:
        raise ValueError("Choose a nonzero change from 1 mm to 350 mm.")
    controls=job.get("zone")
    if not isinstance(controls,list) or len(controls)!=3:
        raise ValueError("Enter the two transition boundaries and, for arches, the wheel radius.")
    a,b,radius=vector(controls,-25,25)
    if mode!="arch" and (b-a<max(.06,abs(amount)*1.7)):
        raise ValueError("Transition is too narrow for this change.")
    if mode=="arch" and (radius<.12 or radius>1.5 or abs(amount)>.08):
        raise ValueError("Arch radius must be 0.12–1.5 m; arch offset is limited to 80 mm.")
    if any(not affine_safe(o) or o.hide_viewport or o.hide_get() or o.get("ddm_hidden") for o in shells):
        raise ValueError("Edit only visible static shell or frame sections without modifiers.")
    direction={"front":1,"rear":-1,"wheelbase":-1,"roof":1,"width":1,"arch":1}[mode]
    heading=job.get("heading",1)
    if heading not in (-1,1):raise ValueError("Choose +Y or −Y as the forward direction.")
    axis=2 if mode=="roof" else (0 if mode=="width" else 1)
    shell_set=set(shells)
    if any(word in (str(o.get("ddm_role",""))+" "+o.name).casefold()
           for o in shells for word in ("wheel","glass","windshield","door","seat","steering")):
        raise ValueError("Choose shell/frame meshes. Leave wheels, glazing, doors and cockpit components unselected.")
    all_pose={o:o.matrix_world.copy() for o in bpy.context.scene.objects}
    lo,hi=bounds(shells)
    side_band=.65*max(abs(lo.x),abs(hi.x))
    def curve(t):
        t=min(1.,max(0.,t))
        return t*t*(3.-2.*t)
    def deform(pt):
        delta=Vector((0,0,0))
        if mode=="arch":
            dy,dz=pt.y-a,pt.z-b
            distance=math.hypot(dy,dz)
            band=min(.25,radius*.7)
            if distance>1e-6 and abs(pt.x)>side_band:
                weight=curve(1-abs(distance-radius)/band)*curve((abs(pt.x)-side_band)/max(.08,.3*side_band))
                delta.y=amount*weight*dy/distance
                delta.z=amount*weight*dz/distance
        elif mode=="width":
            delta.x=math.copysign(1.,pt.x)*amount*.5*curve((abs(pt.x)-a)/(b-a))
        else:
            orientation=heading if axis==1 else 1
            coordinate=orientation*pt[axis]
            t=(coordinate-a)/(b-a) if direction==1 else (b-coordinate)/(b-a)
            delta[axis]=orientation*direction*amount*curve(t)
        return delta
    def inferred_step(obj):
        low,high=bounds([obj])
        center=(low+high)*.5
        step=deform(center)
        samples=[deform(Vector((x,y,z))) for x in (low.x,high.x) for y in (low.y,high.y) for z in (low.z,high.z)]
        return step,max(((d-step).length for d in samples),default=0.)
    desired={}
    wheel_steps=[]
    for obj in components:
        if obj in shell_set or mode=="arch":continue
        step,uncertainty=inferred_step(obj)
        if uncertainty>.004:
            raise ValueError("Transition crosses rigid component: "+obj.name+". Choose a free seam or a split shell section.")
        if step.length>.0001:
            if not affine_safe(obj):raise ValueError("Moving component is animated, constrained or modified: "+obj.name)
            desired[obj]=step
        if str(obj.get("ddm_role","")).casefold()=="wheel" or "wheel" in obj.name.casefold() and "drivewheel" not in obj.name.casefold():
            wheel_steps.append(step.y)
    if mode in ("front","rear") and any(abs(y)>0.001 for y in wheel_steps):
        raise ValueError("An overhang edit must leave the wheel mounts fixed.")
    if mode=="wheelbase" and (len(wheel_steps)<2 or abs(max(wheel_steps)-min(wheel_steps)-abs(amount))>.005):
        raise ValueError("Wheelbase change needs stationary and moving wheel meshes on either side of the free transition.")
    for obj in shells:
        mesh=obj.data
        frozen=set()
        for face in mesh.polygons:
            if face.material_index>=len(mesh.materials):continue
            material=mesh.materials[face.material_index]
            if material and any(word in material.name.casefold() for word in ("glass","window","windshield","windscreen","mirror","headlight","lamp")):
                frozen.update(face.vertices)
        if any(deform(all_pose[obj]@mesh.vertices[i].co).length>.001 for i in frozen):
            raise ValueError("The selected shell includes integrated glass or optics in the edited area: "+obj.name)
    changed=0
    for obj in shells:
        if obj.data.users>1:obj.data=obj.data.copy()
        mesh=obj.data
        before=geometry_state(mesh)
        pose=all_pose[obj]
        inverse=pose.inverted()
        for v in mesh.vertices:
            world=pose@v.co
            step=deform(world)
            if step.length>1e-6:
                v.co=inverse@(world+step)
                changed+=1
        mesh.update()
        if geometry_state(mesh)>before:raise ValueError("The edit introduced degenerate triangles.")
    if not changed:raise ValueError("The transition did not affect the selected shell.")
    def depth(obj):
        depth=0
        while obj.parent:
            depth+=1
            obj=obj.parent
        return depth
    # Preserve every mesh proportion outside the explicitly deformed shell. Move mount empties by the same field.
    mounts=[o for o in all_pose if o.type=="EMPTY" and o.name.startswith(("DDM_SOCKET","DDM_ANCHOR","MEMORY_"))]
    move_mounts={o:deform(all_pose[o].translation) for o in mounts if mode!="arch"}
    move_mounts={o:step for o,step in move_mounts.items() if step.length>.0001}
    if any(o.animation_data or o.constraints for o in move_mounts):
        raise ValueError("A moving mount is animated or constrained.")
    moving=set(desired)|set(move_mounts)
    def under_moving(obj):
        parent=obj.parent
        while parent:
            if parent in moving:return True
            parent=parent.parent
        return False
    eligible=sorted([o for o in {*components,*mounts} if o in moving or under_moving(o)],key=depth)
    for obj in eligible:
        matrix=all_pose[obj].copy()
        if obj in move_mounts:matrix.translation+=move_mounts[obj]
        elif obj in desired:matrix.translation+=desired[obj]
        obj.matrix_world=matrix
        bpy.context.view_layer.update()
    for obj in shells:
        if "ddm_socket" in obj:
            values=list(obj["ddm_socket"])
            local=Vector((values[3],values[7],values[11]))
            frame=all_pose[obj]
            local+=frame.to_3x3().inverted()@deform(frame@local)
            values[3],values[7],values[11]=local
            obj["ddm_socket"]=values
    bpy.context.view_layer.update()
    return {"operation":mode,"vertices":changed,"movedRigid":len(desired),"mounts":len(move_mounts),
            "contacts":contact_check(shells),"amountM":amount,"review":"Review clearances and visual transitions."}
