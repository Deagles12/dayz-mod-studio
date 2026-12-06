"""Deterministic surface samples with object identity, normals and available UV color."""
import bpy
import numpy as np


def sample_scene(objects,stage,count=16384):
    points,verts,faces,normals,uvs,keys,images=[],[],[],[],[],[],[]
    graph=bpy.context.evaluated_depsgraph_get()
    references={}
    for slot,o in enumerate(objects):
        ev=o.evaluated_get(graph);m=ev.to_mesh()
        try:
            m.calc_loop_triangles()
            matrix=ev.matrix_world
            start=len(verts)
            verts.extend(tuple(matrix@v.co) for v in m.vertices)
            uv=m.uv_layers.active
            slots=[]
            for mat in m.materials:
                shader=next((n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED"),None) if mat and mat.use_nodes else None
                link=shader.inputs["Base Color"].links if shader else []
                image=link[0].from_node.image if link and link[0].from_node.type=="TEX_IMAGE" else None
                ident=image.name if image and uv else ""
                if ident:references[ident]=image
                slots.append(ident)
            for t in m.loop_triangles:
                if t.area<=1e-12:continue
                faces.append(tuple(start+i for i in t.vertices))
                uvs.append([tuple(uv.data[i].uv) for i in t.loops] if uv else ((0.,0.),)*3)
                keys.append((slot,t.polygon_index))
                material=m.polygons[t.polygon_index].material_index
                images.append(slots[material] if material<len(slots) else "")
        finally:ev.to_mesh_clear()
    if not faces:raise ValueError("VehicleSeg needs visible surface triangles.")
    v=np.asarray(verts,dtype=np.float32); f=np.asarray(faces,dtype=np.int32); tri=v[f]
    vectors=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    length=np.linalg.norm(vectors,axis=1)
    valid=np.isfinite(length)&(length>1e-12)
    if not valid.any():raise ValueError("VehicleSeg needs finite nondegenerate surfaces.")
    weight=np.where(valid,length,0).astype(np.float64)
    rng=np.random.default_rng(4276)
    take=rng.choice(len(f),count,p=weight/weight.sum())
    pair=rng.random((count,2))
    pair[pair.sum(1)>1]=1-pair[pair.sum(1)>1]
    bary=np.column_stack((1-pair.sum(1),pair))
    xyz=np.einsum("ni,nij->nj",bary,tri[take]).astype(np.float32)
    normals=vectors[take]/length[take,None]
    ids=np.asarray(images)[take]
    tex=np.einsum("ni,nij->nj",bary,np.asarray(uvs)[take])
    rgb=np.zeros((count,3),np.uint8); mask=np.zeros(count,bool)
    for ident in sorted(set(ids)-{""}):
        im=references[ident]; w,h=im.size[:2]
        if not 0<w*h<=4096*4096:continue
        raw=np.empty(len(im.pixels),np.float32)
        im.pixels.foreach_get(raw)
        if raw.size!=w*h*4:continue
        hit=(ids==ident)&np.isfinite(tex).all(1)
        ij=(tex[hit]%1*[w,h]).astype(int)
        value=raw.reshape(h,w,4)[ij[:,1],ij[:,0],:3]
        if im.colorspace_settings.name in ("sRGB","Linear Rec.709"):
            value=np.where(value<=.0031308,12.92*value,1.055*np.maximum(value,0)**(1/2.4)-.055)
        rgb[hit]=np.rint(255*np.clip(value,0,1)).astype(np.uint8)
        mask[hit]=True
    np.savez_compressed(stage/"sample.npz",vertices=v,triangles=f,xyz=xyz,normals=normals,
        rgb=rgb,texture_mask=mask,source=np.asarray(keys)[take],names=[o.name for o in objects])
