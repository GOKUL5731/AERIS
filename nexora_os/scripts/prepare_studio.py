"""Build local glTF intermediates for the Blender character editor."""
import json,struct
from array import array
from pathlib import Path

out=Path(__file__).resolve().parents[1]/"art/characters"
raw=(out/"studio.vrm").read_bytes()
size=struct.unpack_from("<I",raw,12)[0]
for name in ["Mira","Kai"]:
    doc=json.loads(raw[20:20+size])
    info=json.loads((out/(name+".json")).read_bytes())
    data=bytearray(raw[28+size:])
    for model in doc["meshes"]:
        keep=[]
        for p in model["primitives"]:
            key=str(p["material"])
            if key not in info["parts"]:
                continue
            keep.append(p)
            a=doc["accessors"][p["attributes"]["POSITION"]]
            start=doc["bufferViews"][a["bufferView"]]["byteOffset"]
            coords=array("f",info["parts"][key])
            assert len(coords)==3*a["count"]
            data[start:start+len(coords)*4]=coords.tobytes()
            a["min"]=[min(coords[i::3]) for i in range(3)]
            a["max"]=[max(coords[i::3]) for i in range(3)]
        if keep:
            model["primitives"]=keep
    for node in doc["nodes"]:
            if node.get("mesh")==2:
                del node["mesh"]
                node.pop("skin",None)
    for mat in doc["materials"]:
        mat["pbrMetallicRoughness"]["metallicFactor"]=0
    header=json.dumps(doc,ensure_ascii=False,separators=(",",":")).encode()
    header+=b" "*(-len(header)%4)
    (out/(name+".glb")).write_bytes(struct.pack("<4sIII4s",b"glTF",2,28+len(header)+len(data),len(header),b"JSON")+header+struct.pack("<I4s",len(data),b"BIN\0")+data)
    (out/(name+"-accessories.json")).write_text(json.dumps(info["accessories"]))
