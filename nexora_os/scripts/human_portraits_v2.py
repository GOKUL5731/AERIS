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
    path=Path("art/characters/study-v2")/(name.lower()+"-human.glb")
    path.parent.mkdir(exist_ok=True)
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
        i=np.minimum(t.astype(int),len(p)-2)
        f=(t-i)[:,None]
        a,b,c,d=[p[np.clip(i+k,0,len(p)-1)] for k in (-1,0,1,2)]
        return b+f*.5*(c-a+f*(2*a-5*b+4*c-d+f*(3*(b-c)+d-a)))
    rng=np.random.default_rng(13)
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
        a=np.vstack([np.linspace(i,j,9)[:-1] for i,j in zip(inner,inner[1:])]+[inner[-1]])

        b=curve([[x,y,162] for x,y in outline])
        root=np.arange(len(b))/8
        u=np.linspace(0,1,25)[:,None,None]
        r=a*(1-u)+b*u
        # Round the silhouette into the side surface without pinching the temples.
        band=np.sin(np.pi*u[:,:,0])
        r[:,:,2]-=band*(50+4*np.sin(r[:,:,0]*.13+r[:,:,1]*.035))
        add(r.reshape(-1,3),surface(len(a),len(u)))
        theta=u*np.pi/2
        mid=np.array([cx,cy+16,162])
        # Keep Mira's locks long past the nape. Short hair follows the cranium.
        back=mid+(b-mid)*np.cos(theta)
        back[:,:,2]+=231*np.sin(theta[:,:,0])
        fall=np.clip((root-5)/4,0,1)
        if not kai:
            back[:,:,1]+=fall*(b[:,1]-mid[1])*(1-np.cos(theta[:,:,0]))
            back[:,:,2]-=fall*24*np.sin(2*theta[:,:,0])
        else:
            back[:,:,1]+=fall*75*np.sin(theta[:,:,0])
        # Sample adjacent locks across the rim, retaining the grain in the growth direction.
        uv=b[:,:2]+(a-b)[:,:2]*np.sin(theta)*(.44 if kai else .55)
        # Pull the exposed sideburns into the dark hair, away from the skin.
        if kai:
            side=np.clip((root-6.4)/1.6,0,1)
            uv[:,:,1]-=np.sin(theta[:,:,0])*side*83
        if not kai:
            # Keep the texture inside the solid mass of hair, away from the background.
            uv[:,:,0]-=s*fall*17
        add(back.reshape(-1,3),surface(len(b),len(u)),uv=uv.reshape(-1,2))
        if kai:
            # Connect the jaw to the mastoid underneath the ear, then the nape.
            jaw=np.vstack([b[-1],curve(face[[oval[(s*i)%36] for i in range(9,19)]])])
            lower=mid+(jaw-mid)*np.cos(theta)
            lower[:,:,2]+=231*np.sin(theta[:,:,0])
            lower[:,:,1]+=75*np.sin(theta[:,:,0])*np.clip((400-jaw[:,1])/75,0,1)
            lower[:,:,0]-=s*np.sin(2*theta[:,:,0])*np.clip((jaw[:,1]-380)/75,0,1)*27
            tone=np.empty((*lower.shape[:2],2))
            # Map the underside to the beard and correct the pinched transition at the ear.
            depth=lower[:,:,2]
            sample=np.clip((depth-jaw[:,2])/88,0,1)
            tone[:,:,0]=jaw[:,0]-s*sample*(12+sample*11)
            tone[:,:,1]=jaw[:,1]-sample*11
            tone[:,:,0]=np.where(jaw[:,1]<425,cx+s*(118-14*sample),tone[:,:,0])
            rear=(depth>160)&(lower[:,:,1]<395+.45*(depth-186))
            tone[rear,0]=cx+s*(65+(depth[rear]-186)*.24)
            tone[rear,1]=109+(lower[rear,1]-325)*.43
            under=(jaw[:,1][None,:]>365)&(~rear)
            tone[:,:,0]=np.where(under,cx+np.clip(tone[:,:,0]-cx,-120,120),tone[:,:,0])
            tone[:,:,1]=np.where(under,np.maximum(tone[:,:,1],386),tone[:,:,1])
            add(lower.reshape(-1,3),surface(len(jaw),len(u)),uv=tone.reshape(-1,2))
            # Short tapered side hair down to the nape, behind the ear.
            level=np.linspace(0,1,34)[:,None]
            az=np.linspace(.03,1.57,38)[None,:]
            ar=154-31*level**2
            cap=np.stack([cx+s*ar*np.cos(az),277+level*(144+32*np.sin(az))+10*np.sin(az),
                          159+(232-41*level**3)*np.sin(az)+8*level],-1)
            capuv=np.stack([cx+s*(52+az*54)+level*7,91+level*87+np.sin(az)*5],-1)
            add(cap.reshape(-1,3),surface(38,34),uv=capuv.reshape(-1,2))
            lat,lon=np.meshgrid(np.linspace(-np.pi/2,np.pi/2,22),np.linspace(0,2*np.pi,32))
            ear=np.stack([cx+s*(147+20*np.cos(lat)*np.cos(lon)),348+48*np.sin(lat),
                          140+34*np.cos(lat)*np.sin(lon)-6*np.sin(lat)],-1)
            earuv=np.stack([(636 if s>0 else 325)+s*8*np.cos(lat)*np.sin(lon),363+26*np.sin(lat)],-1)
            add(ear.reshape(-1,3),surface(22,32),uv=earuv.reshape(-1,2))
        # Layer tapered locks and fine flyaways across the old profile seam.
        loft=np.concatenate([r[:-1],back])
        tex=np.concatenate([r[:-1,:,:2],uv])
        def lookup(grid,d,t):
            d=np.clip(d,0,len(grid)-1.001)
            t=np.clip(t,0,len(b)-1.001)
            i=d.astype(int);j=t.astype(int)
            h=(d-i)[:,None];v=(t-j)[:,None]
            return ((1-h)*((1-v)*grid[i,j]+v*grid[i,j+1])+
                    h*((1-v)*grid[i+1,j]+v*grid[i+1,j+1]))
        for k in range(195):
            f=np.linspace(0,1,41)
            start=rng.uniform(.1,5.6) if kai else rng.uniform(.15,4.9)
            end=rng.uniform(6.3,8.6) if kai else rng.uniform(12.1,14.2)
            phase=rng.uniform(0,6.28)
            w=rng.uniform(1.2,3.9) if k<115 else rng.uniform(.22,.8)
            d=rng.uniform(17,38)+np.sin(f*7+phase)*2.1+f*rng.uniform(-6,4)
            t=(start+(end-start)*f)*8
            ridge=np.sin(np.pi*f)**.55
            center=lookup(loft,d,t)
            tangent=np.gradient(center,axis=0)
            outward=center-mid
            if not kai:outward[:,1]=np.minimum(outward[:,1],0)
            outward/=np.maximum(1,np.linalg.norm(outward,axis=1)[:,None])
            across=np.cross(tangent,outward)
            across/=np.maximum(.01,np.linalg.norm(across,axis=1)[:,None])
            lift=rng.uniform(4,13 if k<115 else 19)
            center+=outward*(ridge*(lift+2*np.sin(16*f+phase))-1)[:,None]
            delta=across*(ridge*w)[:,None]
            ribbon=np.stack([center-delta,center+delta],axis=1)
            shade=lookup(tex,np.minimum(d,21)-rng.uniform(0,3),t)
            if not kai:
                shade[:,0]-=s*np.clip((t/8-4)/5,0,1)*13
            # Map edge fibres to dark inboard locks rather than stray backdrop pixels.
            if kai:
                shade[:,0]=cx+s*(57+40*f+11*np.sin(phase+f*4))
                shade[:,1]=92+f*67+13*np.sin(phase+f*6)
            else:
                shade[:,0]=np.interp(t/8,[0,2,4,6,8,10,12,14],
                    [1278,1355,1400,1438,1460,1443,1420,1430] if s>0 else
                    [1278,1196,1148,1111,1083,1101,1117,1112])+10*np.sin(phase+f*9)
                shade[:,1]=np.interp(t/8,[0,2,4,6,8,10,12,14],[133,170,257,335,439,532,589,627])
            colors=np.stack([shade,shade+[s*w,0]],axis=1)
            add(ribbon.reshape(-1,3),surface(2,len(f)),uv=colors.reshape(-1,2))

    write(name,parts)
    parts=[]
    # Shoulders, neck and upper chest share cross-sections to avoid a hard seam.
    if kai:
        sections=[[379,90,85,192],[465,107,104,190],[545,116,111,183],
                  [584,140,128,176],[614,191,153,172],[661,288,190,167],
                  [720,382,211,164],[796,422,230,164],[905,432,247,162]]
    else:
        sections=[[418,78,80,189],[515,85,92,176],[584,91,101,169],
                  [629,110,113,161],[663,174,135,150],[703,291,170,146],
                  [750,343,190,139],[812,361,217,138],[905,367,238,138]]
    levels=curve(sections)
    ang=np.linspace(-np.pi,np.pi,109)
    y,rx,rz,depth=levels.T[:,:,None]
    neck=np.stack([cx+rx*np.sin(ang),y+0*ang,depth-rz*np.cos(ang)],-1)
    skinuv=neck[:,:,:2].copy()
    skinuv[:,:,0]=cx+(skinuv[:,:,0]-cx)*np.clip((y-(543 if kai else 580))/100,.64,1)
    skinuv[:,:,1]=np.maximum(y,(558 if kai else 590)+.13*(y-(550 if kai else 580)))
    if kai:
        skinuv[:,:,0]=np.minimum(875,skinuv[:,:,0])
    add(neck.reshape(-1,3),surface(len(ang),len(y)),uv=skinuv.reshape(-1,2))
    if kai:
        # Folded hood rises behind the neck and meets at the front.
        rings=curve([[110,80,529,126],[142,141,494,150],[216,213,462,207],
                     [242,248,482,211],[253,262,539,177],[277,270,594,129],
                     [256,260,632,104],[208,210,664,74]])
        rx,rz,h,dip=rings.T[:,:,None]
        depth=174-rz*np.cos(ang)
        v=h+dip*np.maximum(0,1-abs(ang)/1.56)**1.22
        collar=np.stack([cx+rx*np.sin(ang),v,depth],-1)
        uv=collar[:,:,:2].copy()
        uv[:,:,0]=np.clip(uv[:,:,0],278,711)
        uv[:,:,1]=np.maximum(uv[:,:,1],477+np.maximum(0,abs(uv[:,:,0]-cx)-166)*.72)
        # Continue the fabric weave around the sides rather than clamping at a seam.
        edge=np.abs(ang)[None,:]
        hood=(edge>.98)
        uv[:,:,0]=np.where(hood, cx+np.sign(ang)*(196+np.sin(edge*4)*13+np.cos(h*.042)*6),uv[:,:,0])
        uv[:,:,1]=np.where(hood, 580+(h-470)*.37+np.sin(edge*3)*12, uv[:,:,1])
        collar[:,:,1]+=np.maximum(0,abs(np.sin(ang))-.53)**2*146
        add(collar.reshape(-1,3),surface(len(ang),len(h)),uv=uv.reshape(-1,2))
    else:
        # Two folded collar leaves stand clear of the chest.
        for s in [-1,1]:
            inside=curve([[108,642,134],[100,656,72],[95,676,27],[106,697,1],
                          [98,714,-25],[110,744,-45]])
            outside=curve([[126,657,128],[135,670,75],[145,691,21],[155,715,-6],
                           [165,742,-32],[174,764,-62]])
            cols=inside[None,:,:]*(1-u)+outside[None,:,:]*u
            cols[:,:,2]-=np.sin(u[:,:,0]*np.pi)*8
            cols[:,:,0]=cx+s*cols[:,:,0]
            add(cols.reshape(-1,3),surface(len(inside),len(u)))
    write(name+'-bust',parts)
