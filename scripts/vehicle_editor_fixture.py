"""Generate small geometric test fixtures for the Windows vehicle editor."""
import sys
from pathlib import Path

import bpy


destination=Path(sys.argv[sys.argv.index("--")+1])
bpy.ops.wm.read_factory_settings(use_empty=True)
material=bpy.data.materials.new("Panel")
material.diffuse_color=(.36,.5,.6,1)
ys=[-2.,-1.6,-1.2,-.8,0.,.8,1.2,1.6,2.]
zs=[.35,.64,1.1,1.55]
vertices=[(x,y,z) for x in (-1.1,1.1) for y in ys for z in zs]
faces=[]
for side in range(2):
    offset=side*len(ys)*len(zs)
    for i in range(len(ys)-1):
        for j in range(len(zs)-1):
            base=offset+i*len(zs)+j
            faces.append((base,base+1,base+len(zs)+1,base+len(zs)))
mesh=bpy.data.meshes.new("Section fixture")
mesh.from_pydata(vertices,[],faces)
mesh.materials.append(material)
mesh.uv_layers.new(name="UVMap")
shell=bpy.data.objects.new("Body shell",mesh)
bpy.context.scene.collection.objects.link(shell)
for y,axle in ((-1.2,"rear"),(1.2,"front")):
    for x,side in ((-.57,"left"),(.57,"right")):
        bpy.ops.mesh.primitive_cube_add(size=.22,location=(x,y,.34))
        wheel=bpy.context.object
        wheel.name=f"wheel {axle} {side}"
        wheel["ddm_role"]="wheel"
        wheel["ddm_socket"]=[1,0,0,.04,0,1,0,0,0,0,1,0,0,0,0,1]
        wheel.data.materials.append(material)
empty=bpy.data.objects.new("DDM_SOCKET_Rear",None)
bpy.context.scene.collection.objects.link(empty)
empty.location=(0,-1.2,.34)
bpy.ops.wm.save_as_mainfile(filepath=str(destination/"section.blend"))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=.19)
donor=bpy.context.object
donor.name="Donor"
donor["ddm_socket"]=[1,0,0,-.02,0,1,0,0,0,0,1,0,0,0,0,1]
bpy.ops.wm.save_as_mainfile(filepath=str(destination/"donor.blend"))
