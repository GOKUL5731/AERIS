"""Pack Mira's Blender surface grids as a compact, expressive GLB for the VRM head."""
from pathlib import Path
import json,struct
import numpy as np

root=Path(__file__).resolve().parents[1]
data=np.load(root/'art/characters/Mira-sculpt.npz',allow_pickle=False)
groups={}
unit=.00109

def collect(name):
    if name=="Skin" or name.startswith(("Ear","Stud")):
        group,step="Complexion",2
    elif name.startswith("Wave"):
        group,step="Waves",2
    elif name.startswith(("Iris","Glint","Sclera","Lid","Liner","Base","Lash")):
        group,step="Eyes",2
    elif name.startswith(("Smile","Lip","Arch")):
        group,step="Expression",2
    else:
        return
    original=data[name+"F"][0]
    w=int(original.max())-1
    pos=data[name+"V"]
    h=len(pos)//w
    rows=np.unique(np.r_[0:h:step,h-1])
    cols=np.unique(np.r_[0:w:step,w-1])
    ids=np.arange(len(pos)).reshape(h,w)[np.ix_(rows,cols)].ravel()
    p=pos[ids][:,[0,2,1]].copy()
    p[:,2]*=-1
    c=data[name+"C"][ids]
    index=np.arange(len(p)).reshape(len(rows),len(cols))
    faces=np.stack([index[:-1,:-1],index[1:,:-1],index[1:,1:],index[:-1,1:]],-1).reshape(-1,4)
    if original[0]:faces=faces[:,::-1]
    faces=faces[:,[0,1,2,0,2,3]].reshape(-1,3)
    x=p[:,0]/unit
    y=128-(p[:,1]-1.443)/unit
    a=np.abs(x)
    delta={}
    if group=="Eyes":
        blink=np.zeros_like(p)
        blink[:,1]=(y-134+3*((a-35)/20)**2)*unit
        blink[:,2]=(.7-p[:,2]/unit+70-0.005*(a-16)**2)*unit
        if name.startswith(("Liner","Lash")):
            blink[:,1]+=(y-y.mean())*(-.46)*unit
            blink[:,2]+=.003
        delta["blink"]=blink
        for axis,key in enumerate(["lookX","lookY"]):
            target=np.zeros_like(p)
            if name.startswith(("Iris","Glint")):
                target[:,axis]=(.0028,.0016)[axis]
                target[:,2]=target[:,axis]*(-x*.013 if not axis else -.11)
            delta[key]=target
    if group=="Expression":
        for key in ("speak","round","joy","concern","focus"):
            target=np.zeros_like(p)
            if name.startswith("Arch"):
                target[:,1]=dict(speak=0,round=0,joy=3.5,concern=(42-a)*.25,focus=(a-50)*.16)[key]*unit
            else:
                t=np.clip(a/28,0,1)
                arch=1-t**2
                if key=="speak":
                    side=1 if name=="LipTrue" else 0 if name=="LipFalse" else 1-ids//w/(h-1)
                    target[:,1]=(side*10-7)*arch*unit
                    target[:,2]=(.6+1.8*(1-side))*arch*unit
                if key=="round":
                    target[:,0]=-p[:,0]*.32
                    target[:,2]=.004
                if key in ("joy","concern","focus"):
                    target[:,1]=dict(joy=3.5,concern=-11,focus=-5)[key]*t*t*unit
                    target[:,2]=.0015*t
            delta[key]=target
    groups.setdefault(group,[]).append((p,c,faces,delta))

for k in data.files:
    if k.endswith("V"):collect(k[:-1])
doc=dict(asset=dict(version="2.0",generator="Aeris Mira portrait"),scene=0,
         scenes=[dict(nodes=[])],nodes=[],meshes=[],materials=[],accessors=[],bufferViews=[])
blob=bytearray()
def put(a,kind=5126):
    a=np.ascontiguousarray(a,dtype={5126:"<f4",5123:"<u2",5121:"u1"}[kind])
    assert np.isfinite(a).all()
    blob.extend(bytes(-len(blob)%4))
    i=len(doc["accessors"])
    doc["bufferViews"].append(dict(buffer=0,byteOffset=len(blob),byteLength=a.nbytes))
    blob.extend(a.tobytes())
    spec=dict(bufferView=i,componentType=kind,count=len(a),type="SCALAR" if a.ndim==1 else "VEC"+str(a.shape[1]))
    if kind==5126:
        spec.update(min=a.min(0).tolist(),max=a.max(0).tolist())
    if kind==5121:spec.update(normalized=True)
    doc["accessors"].append(spec)
    return i
for i,(group,items) in enumerate(groups.items()):
    pos=np.concatenate([o[0] for o in items])
    colors=np.concatenate([o[1] for o in items])
    assert len(pos)<65536
    offsets=np.cumsum([0]+[len(o[0]) for o in items])
    faces=np.concatenate([o[2]+off for o,off in zip(items,offsets)])
    normal=np.zeros_like(pos)
    a,b,c=pos[faces].transpose(1,0,2)
    n=np.cross(b-a,c-a)
    for j in range(3):np.add.at(normal,faces[:,j],n)
    size=np.linalg.norm(normal,axis=1)
    normal[size==0]=[0,0,1]
    normal/=np.linalg.norm(normal,axis=1)[:,None]
    rgba=np.column_stack([np.clip(colors*255,0,255),np.full(len(colors),255)])
    attrs=dict(POSITION=put(pos),NORMAL=put(normal),COLOR_0=put(rgba,5121))
    primitive=dict(attributes=attrs,indices=put(faces.ravel(),5123),material=i)
    doc["materials"].append(dict(name=group,doubleSided=True,pbrMetallicRoughness=dict(
        metallicFactor=0,roughnessFactor=.47 if group=="Waves" else .79)))
    mesh=dict(name=group,primitives=[primitive])
    keys=list(items[0][3])
    if keys:
        mesh.update(weights=[0]*len(keys),extras=dict(targetNames=keys))
        primitive["targets"]=[dict(POSITION=put(np.concatenate([o[3][key] for o in items]))) for key in keys]
    doc["meshes"].append(mesh)
    doc["nodes"].append(dict(mesh=i,name=group))
    doc["scenes"][0]["nodes"].append(i)
    print(group,len(pos),len(faces),keys)
doc["buffers"]=[dict(byteLength=len(blob))]
blob.extend(bytes(-len(blob)%4))
header=json.dumps(doc,separators=(",",":")).encode()
header+=b" "*(-len(header)%4)
dest=root/"frontend/src/assets/mira-face.glb"
dest.parent.mkdir(exist_ok=True)
dest.write_bytes(struct.pack("<4sIII4s",b"glTF",2,28+len(header)+len(blob),len(header),b"JSON")+header+struct.pack("<I4s",len(blob),b"BIN\0")+blob)
print(dest.stat().st_size)
