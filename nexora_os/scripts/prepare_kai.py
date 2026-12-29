from pathlib import Path
import json,struct,numpy as np
def read(file):
 b=(Path.home()/'Downloads'/file).read_bytes()
 size=struct.unpack_from('<I',b,12)[0]
 return json.loads(b[20:20+size]),b[28+size:]
d,b=read('Character_output.glb')
anim,clip=read('Animation_Walking_withSkin.glb')
def array(doc,blob,i):
 a=doc['accessors'][i]
 v=doc['bufferViews'][a['bufferView']]
 return np.frombuffer(blob,dtype={5121:'u1',5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']],count=a['count']*{'VEC3':3,'VEC4':4,'SCALAR':1,'VEC2':2}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1)
p=array(d,b,0)
x,y,z=p.T

# Merge the user's exact mesh and normal map with the separate clip.
assert [n['name'] for n in d['nodes']]==[n['name'] for n in anim['nodes']]
assert all(a==n for a,n in zip(d['nodes'],anim['nodes']) if n['name']!='Mesh_0')
for channel in anim["animations"][0]["channels"]:
    assert channel["target"]["node"] in d['skins'][0]['joints']
for s in anim["animations"][0]["samplers"]:
    values=array(anim,clip,s["output"])
    assert np.isfinite(values).all()
    s["input"]+=len(d["accessors"])
    s["output"]+=len(d["accessors"])
for a in anim["accessors"]:
    a["bufferView"]+=len(d["bufferViews"])
for v in anim["bufferViews"]:
    v["byteOffset"]=v.get("byteOffset",0)+len(b)
d['accessors']+=anim['accessors']
d['bufferViews']+=anim['bufferViews']
d['animations']=anim['animations']
d['animations'][0]['name']='Kai Walk'
blob=b+clip
d['buffers'][0]['byteLength']=len(blob)
header=json.dumps(d,separators=(',',':')).encode()
header+=b' '*(-len(header)%4)
out=Path(__file__).resolve().parents[1]/'frontend/src/assets/kai.glb'
out.write_bytes(struct.pack('<4sIII4s',b'glTF',2,28+len(header)+len(blob),len(header),b'JSON')+header+struct.pack('<I4s',len(blob),b'BIN\0')+blob)
print(out,len(blob))
