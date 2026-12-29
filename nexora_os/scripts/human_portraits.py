import json,struct
import mediapipe as mp,numpy as np
from pathlib import Path
from mediapipe.tasks.python import vision
src=Path("art/characters/Kai and Mira - Human Reference.png")
im=mp.Image.create_from_file(str(src))
opt=vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path="backend/vision/assets/face_landmarker.task"),num_faces=2,min_face_detection_confidence=.32)
with vision.FaceLandmarker.create_from_options(opt) as detector:
 result=detector.detect(im)
faces=sorted([np.array([[v.x*im.width,v.y*im.height,v.z*im.width] for v in face]) for face in result.face_landmarks],key=lambda a:a[1,0])
links=vision.FaceLandmarksConnections

assert len(faces)==2
oval=[e.start for e in links.FACE_LANDMARKS_FACE_OVAL]
tri=np.array([e.start for e in links.FACE_LANDMARKS_TESSELATION]).reshape(-1,3)
keys=['blink','lookX','lookY','speak','round','joy','concern','focus']
def write(name,parts):
    blob=bytearray()
    views=[]
    acc=[]
    def put(raw):
        n=len(views)
        blob.extend(bytes(-len(blob)%4))
        views.append(dict(buffer=0,byteLength=len(raw),byteOffset=len(blob)))
        blob.extend(raw)
        return n
    def attr(v):
        v=np.asarray(v)
        scalar=v.ndim==1
        desc=dict(bufferView=put(v.astype('<u2' if scalar else '<f4').tobytes()),count=len(v),
                  componentType=5123 if scalar else 5126,type="SCALAR" if scalar else "VEC"+str(v.shape[1]))
        if not scalar:desc.update(min=v.min(0).tolist(),max=v.max(0).tolist())
        acc.append(desc)
        return len(acc)-1
    pos=np.concatenate([o[0] for o in parts])
    uv=np.concatenate([o[1] for o in parts])/[im.width,im.height]
    idx=np.concatenate([o[2]+offset for o,offset in zip(parts,np.cumsum([0]+[len(o[0]) for o in parts]))])
    assert len(pos)<65536 and idx.max()<len(pos)
    normals=np.zeros_like(pos)
    a,b,c=pos[idx].transpose(1,0,2)
    n=np.cross(b-a,c-a)
    for j in range(3):np.add.at(normals,idx[:,j],n)
    lengths=np.linalg.norm(normals,axis=1)
    normals[lengths<1e-13]=[0,0,1]
    normals/=np.linalg.norm(normals,axis=1)[:,None]
    primitive=dict(attributes=dict(POSITION=attr(pos),NORMAL=attr(normals),TEXCOORD_0=attr(uv)),
                   indices=attr(idx.ravel()),material=0,targets=[])
    for key in keys:
        primitive['targets'].append(dict(POSITION=attr(np.concatenate([o[3].get(key,np.zeros_like(o[0])) for o in parts]))))
    view=put(src.read_bytes())
    doc=dict(asset=dict(version="2.0",generator="Aeris portrait rig"),scene=0,scenes=[dict(nodes=[0])],
        nodes=[dict(name=name,mesh=0)],meshes=[dict(name=name,primitives=[primitive],weights=[0]*len(keys),extras=dict(targetNames=keys))],
        images=[dict(bufferView=view,mimeType="image/png")],textures=[dict(source=0)],
        materials=[dict(doubleSided=True,pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),roughnessFactor=.91,metallicFactor=0))],
        buffers=[dict(byteLength=len(blob))],accessors=acc,bufferViews=views)
    blob.extend(bytes(-len(blob)%4))
    j=json.dumps(doc,separators=(',',':')).encode()
    j+=b' '*(-len(j)%4)
    path=Path("frontend/src/assets")/(name.lower()+"-human.glb")
    path.write_bytes(struct.pack('<4sIII4s',b'glTF',2,28+len(j)+len(blob),len(j),b'JSON')+j+struct.pack('<I4s',len(blob),b'BIN\0')+blob)
    print(name,len(pos),len(idx),path.stat().st_size)

def surface(w,h):
    v=np.arange(w*h).reshape(h,w)
    a,b,c,d=v[:-1,:-1],v[1:,:-1],v[1:,1:],v[:-1,1:]
    return np.stack([a,b,c,a,c,d],axis=-1).reshape(-1,3)

for kai,points in zip([True,False],faces):
    name="Kai" if kai else "Mira"
    cx,cy=points[[468,473],:2].mean(0)
    scale=.101/(points[152,1]-cy)
    def world(raw):
        return (raw-[cx,cy,0])*[scale,-scale,-scale]+[0,1.45,.069]
    face=points[:468].copy()
    parts=[]
    def add(raw,indices,target=None,uv=None):
        v=world(raw)
        parts.append((v,raw[:,:2].copy() if uv is None else uv,indices,
                      {k:world(arr)-v for k,arr in (target or {}).items()}))
    t={k:face.copy() for k in keys}
    x,y,z=face.T
    mx,my=face[13,:2]
    u=(x-mx)/56
    smile=np.exp(-((abs(x-mx)-48)/28)**2-((y-my)/24)**2)
    t['joy'][:,1]-=12*smile
    t['joy'][:,0]+=6*smile*np.sign(u)
    t['concern'][:,1]+=14*smile
    t['focus'][:,1]+=6*smile
    brows=np.exp(-((abs(x-cx)-50)/43)**2-((y-cy+30)/14)**2)
    t['focus'][:,1]+=9*brows
    t['concern'][:,1]-=10*brows
    t['joy'][:,1]-=4*brows
    t['round'][:,0]-=(x-mx)*.27*np.exp(-(u/1.06)**4-((y-my)/33)**2)
    t['round'][:,2]-=7*np.exp(-(u/1.02)**4-((y-my)/28)**2)
    t['speak'][:,1]+=np.clip((y-my+2)/24,0,1)*17*np.exp(-((x-mx)/87)**2-((y-my-28)/90)**2)
    top=[78,191,80,81,82,13,312,311,310,415,308]
    lower=[78,95,88,178,87,14,317,402,318,324,308]
    for ids,delta in [(top,-4),(lower,17)]:
        t['speak'][ids,1]=face[ids,1]+delta*np.sin(np.linspace(0,np.pi,11))**.6
    for L,U,iris in [([33,7,163,144,145,153,154,155,133],[33,246,161,160,159,158,157,173,133],468),
                     ([362,382,381,380,374,373,390,249,263],[362,398,384,385,386,387,388,466,263],473)]:
        shut=face[L]*.67+face[U]*.33
        t['blink'][L]=shut
        t['blink'][U]=shut
        # Recessed eyes with a rounded corneal surface under both lids.
        v=np.linspace(0,1,9)[:,None,None]
        r=face[U][None,:,:]*(1-v)+face[L][None,:,:]*v
        r[:,:,2]+=1.2-3*np.sin(np.pi*v[:,:,0])*np.sin(np.linspace(0,np.pi,9))
        r=r.reshape(-1,3)
        shuteye=np.tile(shut,(9,1));shuteye[:,2]+=1.8
        eye={'blink':shuteye}
        for k,axis,m in [('lookX',0,5),('lookY',1,-3)]:
            eye[k]=r.copy()
            eye[k][:,axis]+=m*np.clip(1-((r[:,0]-points[iris,0])/28)**2,0,1)*np.repeat(np.sin(np.pi*np.linspace(0,1,9))**.5,9)
        add(r,surface(9,9),eye)
    add(face,tri,t)
    ids=top+lower
    cavity=face[ids].copy()
    cavity[:,2]+=3
    add(cavity,surface(11,2),{k:v[ids]+[0,0,3] for k,v in t.items()},np.tile([475,105],(22,1)))

    def curve(nodes):
        p=np.asarray(nodes)
        t=np.linspace(0,len(p)-1,8*(len(p)-1)+1)
        return np.stack([np.interp(t,np.arange(len(p)),col) for col in p.T],axis=1)
    for s in [-1,1]:
        if kai:
            outline=([(475,34),(528,53),(582,72),(622,93),(648,132),(664,174),(678,215),(663,257),(650,292),(631,325)] if s>0 else
                     [(475,34),(419,44),(364,69),(315,101),(287,146),(270,178),(274,223),(290,267),(303,294),(325,328)])
        else:
            outline=([(1279,104),(1334,113),(1380,149),(1415,188),(1450,249),(1472,307),(1496,351),(1506,405),(1500,452),(1492,484),(1482,524),(1488,568),(1504,611),(1524,626),(1462,661)] if s>0 else
                     [(1279,104),(1221,107),(1175,130),(1138,177),(1104,234),(1073,314),(1049,367),(1026,424),(1033,458),(1047,488),(1060,528),(1063,573),(1049,605),(1010,618),(1084,664)])
        inner=face[[oval[(s*i)%36] for i in range(10)]].tolist()
        if not kai:
            inner+=([[1406,478,97],[1360,543,101],[1354,588,99],[1371,630,80],[1419,660,76]] if s>0 else
                    [[1147,477,94],[1181,535,100],[1183,585,96],[1171,626,84],[1107,661,76]])
        a=curve(inner)
        b=curve([[x,y,151 if kai else 146] for x,y in outline])
        u=np.linspace(0,1,26)[:,None,None]
        r=a*(1-u)+b*u
        r[:,:,2]-=np.sin(np.pi*u[:,:,0])*(59+7*np.sin(r[:,:,0]*.17+r[:,:,1]*.035))
        add(r.reshape(-1,3),surface(len(a),len(u)))
        # Round the sides of the skull, continuing the hair behind the ears.
        rim=np.vstack((b,curve(face[[oval[(s*i)%36] for i in range(9,19)]]) if kai else [[cx,636,170]]))
        angle=u*np.pi/2
        back=np.array([cx,cy+5,168])+(rim-[cx,cy+5,168])*np.cos(angle)
        back[:,:,2]+=230*np.sin(angle[:,:,0])
        uv=back.reshape(-1,3)[:,:2].copy()
        uv[:,0]=cx+(uv[:,0]-cx)*.45
        uv[:,1]=(108 if kai else 165)+(uv[:,1]-cy)*.13
        add(back.reshape(-1,3),surface(len(rim),len(u)),uv=uv)
        if kai:
            lat,lon=np.meshgrid(np.linspace(-np.pi/2,np.pi/2,22),np.linspace(0,2*np.pi,32))
            ear=np.stack([cx+s*146+22*np.cos(lat)*np.cos(lon),346+49*np.sin(lat),122+23*np.cos(lat)*np.sin(lon)],-1)
            add(ear.reshape(-1,3),surface(22,32))
    write(name,parts)
