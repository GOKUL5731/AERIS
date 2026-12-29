"""Run with Blender in a fresh background process. Preserve VRM expressions and rig metadata."""
from pathlib import Path
import bpy
import numpy as np
import json
import struct
import traceback
import hashlib

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "art/characters"
raw = (OUT / "source.vrm").read_bytes()
if hashlib.sha256(raw).hexdigest() != "12c2b97e95e700783a6a550dc0eee2d7880aeedccef9ae67bc4c5a2f0f2631a2":
    raise ValueError("Unexpected source rig")
size = struct.unpack_from("<I",raw,12)[0]
doc = json.loads(raw[20:20+size])
data = bytearray(raw[28+size:])
types = {5126:"<f4",5125:"<u4",5123:"<u2",5121:"u1"}
widths = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}


def read(index):
    a = doc["accessors"][index]
    def array(view, count, width, dtype):
        b=doc["bufferViews"][view["bufferView"]]
        assert "byteStride" not in b
        return np.frombuffer(data,dtype=dtype,count=count*width,
            offset=b.get("byteOffset",0)+view.get("byteOffset",0)).reshape(count,width).copy()
    w=widths[a["type"]]
    t=types[a["componentType"]]
    result=array(a,a["count"],w,t) if "bufferView" in a else np.zeros((a["count"],w),dtype=t)
    if "sparse" in a:
        sparse=a["sparse"]
        ids=sparse["indices"]
        result[array(ids,sparse["count"],1,types[ids["componentType"]]).ravel()]=array(sparse["values"],sparse["count"],w,t)
    return result


def view(values):
    data.extend(b"\0"*(-len(data)%4))
    doc["bufferViews"].append({"buffer":0,"byteOffset":len(data),"byteLength":values.nbytes})
    data.extend(values.tobytes())
    return len(doc["bufferViews"])-1


def write(index,values,compressed=False):
    a=doc["accessors"][index]
    values=values.astype(types[a["componentType"]])
    if not np.isfinite(values).all():
        raise ValueError("Invalid mesh attribute")
    a["count"]=len(values)
    if "min" in a:
        a["min"]=values.min(0).tolist()
        a["max"]=values.max(0).tolist()
    for k in ("byteOffset","bufferView","sparse"):
        a.pop(k,None)
    if compressed:
        ids=np.flatnonzero(np.any(values!=0,axis=1)).astype("<u4")
        if len(ids):
            a["sparse"]={"count":len(ids),"indices":{"bufferView":view(ids),"componentType":5125},
                         "values":{"bufferView":view(values[ids])}}
    else:
        a["bufferView"]=view(values)


def refine(prim):
    attrs=prim["attributes"]
    name=doc["materials"][prim["material"]]["name"]
    pts=read(attrs["POSITION"])
    faces=read(prim["indices"]).reshape(-1,3)
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(pts.tolist(),[],faces.tolist())
    mesh.update()
    obj=bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    # Original UV islands, facial shape deltas and normal corrections use
    # identical subdivision stencils to keep the eyelids and lips registered.
    extra={attrs["TEXCOORD_0"],attrs["NORMAL"]}
    for shape in prim.get("targets",[]):
        extra.update(shape.values())
    for key in sorted(extra):
        v=read(key)
        mesh.attributes.new("field"+str(key),"FLOAT_VECTOR","POINT").data.foreach_set(
            "vector",np.pad(v,((0,0),(0,3-v.shape[1]))).ravel())
    # Keep open edges and texture seams coincident across separate islands.
    edges={}
    for tri in faces.tolist():
        for i in range(3):
            pair=tuple(sorted((tri[i-1],tri[i])))
            edges[pair]=edges.get(pair,0)+1
    crease=mesh.attributes.new("crease_vert","FLOAT","POINT")
    for edge,n in edges.items():
        if n==1:
            for j in edge:
                crease.data[j].value=1
    joints,weights=read(attrs["JOINTS_0"]),read(attrs["WEIGHTS_0"])
    groups={int(i):obj.vertex_groups.new(name=str(i)) for i in np.unique(joints)}
    for i in range(len(pts)):
        for joint,w in zip(joints[i],weights[i]):
            if w>0:
                groups[int(joint)].add([i],float(w),"REPLACE")
    mod=obj.modifiers.new("Aeris surface","SUBSURF")
    mod.levels=1
    mod.render_levels=1
    mod.use_limit_surface=False
    mod.use_creases=True
    mod.boundary_smooth="PRESERVE_CORNERS"
    bpy.context.view_layer.update()
    evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    result=evaluated.to_mesh(preserve_all_data_layers=True,depsgraph=bpy.context.evaluated_depsgraph_get())
    result.calc_loop_triangles()
    n=len(result.vertices)
    tri=np.empty((len(result.loop_triangles),3),dtype="i4")
    result.loop_triangles.foreach_get("vertices",tri.ravel())
    assert n<65535 and len(tri)>len(faces)
    pos=np.empty((n,3),dtype="<f4")
    result.vertices.foreach_get("co",pos.ravel())
    out_j=np.zeros((n,4),dtype="<u2")
    out_w=np.zeros((n,4),dtype="<f4")
    names=[int(g.name) for g in obj.vertex_groups]
    for v in result.vertices:
        best=sorted(v.groups,key=lambda w:w.weight,reverse=True)[:4]
        for i,w in enumerate(best):
            out_j[v.index,i]=names[w.group]
            out_w[v.index,i]=w.weight
    assert out_w.sum(1).min()>.5
    out_w/=out_w.sum(1,keepdims=True)
    write(prim["indices"],tri.reshape(-1,1))
    write(attrs["POSITION"],pos)
    write(attrs["JOINTS_0"],out_j)
    write(attrs["WEIGHTS_0"],out_w)
    for key in sorted(extra):
        field=np.empty((n,3),dtype="<f4")
        result.attributes["field"+str(key)].data.foreach_get("vector",field.ravel())
        if key==attrs["NORMAL"]:
            field/=np.maximum(np.linalg.norm(field,axis=1,keepdims=True),1e-8)
        write(key,field[:,:widths[doc["accessors"][key]["type"]]],key not in attrs.values())
    evaluated.to_mesh_clear()
    bpy.data.objects.remove(obj,do_unlink=True)
    bpy.data.meshes.remove(mesh)
    return [name,len(pts),n,len(faces),len(tri)]


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    stats=[]
    for m in doc["meshes"]:
        for prim in m["primitives"]:
            # Hair cards and eye decals already have authored sharp edges.
            if prim["material"] in (0,1,2,3,4,5,7):
                stats.append(refine(prim))
    # Repack only referenced views. Leave the original embedded textures intact.
    active=[]
    def scan(obj):
        if isinstance(obj,dict):
            if "bufferView" in obj:
                active.append(obj)
            for key,val in obj.items():
                if key!="bufferViews":
                    scan(val)
        elif isinstance(obj,list):
            for val in obj:
                scan(val)
    scan(doc)
    packed=bytearray()
    views=[]
    mapping={}
    for obj in active:
        i=obj["bufferView"]
        if i not in mapping:
            old=doc["bufferViews"][i]
            start=old.get("byteOffset",0)
            packed.extend(b"\0"*(-len(packed)%4))
            mapping[i]=len(views)
            views.append(dict(old,byteOffset=len(packed)))
            packed.extend(data[start:start+old["byteLength"]])
        obj["bufferView"]=mapping[i]
    doc["bufferViews"]=views
    packed.extend(b"\0"*(-len(packed)%4))
    doc["buffers"][0]["byteLength"]=len(packed)
    doc["asset"]["generator"]="Blender "+bpy.app.version_string+" / Aeris surface pass"
    header=json.dumps(doc,ensure_ascii=False,separators=(",",":")).encode()
    header+=b" "*(-len(header)%4)
    binary=struct.pack("<4sIII4s",b"glTF",2,28+len(header)+len(packed),len(header),b"JSON")+header+struct.pack("<I4s",len(packed),b"BIN\0")+packed
    (OUT/"studio.vrm").write_bytes(binary)
    (OUT/"surface.json").write_text(json.dumps({"version":bpy.app.version_string,"primitives":stats},indent=2))


if __name__=="__main__":
    try:
        main()
    except Exception:
        (OUT/"blender-error.log").write_text(traceback.format_exc())
        raise
