"""Run in Blender's Text Editor with the dedicated Aeris scene active."""
import bpy, os, re, math, json, time
from pathlib import Path
from mathutils import Matrix

queue=globals().get("background_queue",Path(__file__).resolve().parents[1]/"art/characters/.studio-live")
queue.mkdir(parents=True,exist_ok=True)
studio=bpy.context.scene
if not studio.name.startswith("Aeris · Character studio"):
    raise RuntimeError("Select the Aeris character scene first.")
rigs={}
faces={}
for name in ("Mira","Kai"):
    rigs[name]=next(o for o in studio.objects if o.name.startswith(name+" · ") and o.type=="ARMATURE")
    faces[name]=next(o for o in studio.objects if o.name.startswith(name+" · Face") and o.type=="MESH" and o.data.shape_keys)
necks={k:r.pose.bones["J_Bip_C_Head"].matrix.copy() for k,r in rigs.items()}


def handle(req):
    if bpy.context.scene!=studio or time.time()>req["expires"]:
        return {"error":"Inactive scene or expired request"}
    op=req["op"]
    if op=="status":
        return {"background":bpy.app.background,"scene":studio.name,"version":bpy.app.version_string,
                "characters":{k:{"bones":len(r.pose.bones),"shapes":len(faces[k].data.shape_keys.key_blocks)-1} for k,r in rigs.items()}}
    if op=="copy":
        if not bpy.app.background:
            return {"error":"Only the private studio supports snapshot export."}
        from uuid import uuid4
        file=queue.parents[1]/("Aeris Studio "+uuid4().hex[:10]+".blend")
        if file.exists():
            return {"error":"Choose a fresh copy"}
        result=bpy.ops.wm.save_as_mainfile(filepath=str(file),copy=True,compress=True)
        if "FINISHED" not in result or not file.stat().st_size:
            return {"error":"Snapshot failed"}
        return {"file":str(file),"bytes":file.stat().st_size}
    if op=="framing" and not bpy.app.background:
        center,distance={"pair":((0,0,1.31),1.22),"Mira":((-.45,0,1.36),.68),"Kai":((.45,0,1.36),.68),"body":((0,0,.84),2.15)}[req["view"]]
        for area in bpy.context.screen.areas:
            if area.type=="VIEW_3D":
                space=area.spaces.active
                space.region_3d.view_location=center
                space.region_3d.view_distance=distance
                space.shading.type="RENDERED"
                area.tag_redraw()
        return {"view":req["view"]}
    name=req["character"]
    if name not in rigs:
        return {"error":"Unknown character"}
    if op=="pose":
        yaw,tilt=req["head_turn"],req["tilt"]
        if not (-25<=yaw<=25 and -12<=tilt<=12):
            return {"error":"Outside pose range"}
        base=necks[name]
        anchor=Matrix.Translation(base.translation)
        rig=rigs[name]
        bone=rig.pose.bones["J_Bip_C_Head"]
        desired=anchor@Matrix.Rotation(math.radians(yaw),4,'Z')@Matrix.Rotation(math.radians(tilt),4,'Y')@anchor.inverted()@base
        bone.matrix=desired
        bpy.context.view_layer.update()
        if bone.matrix.to_quaternion().rotation_difference(desired.to_quaternion()).angle>.002:
            return {"error":"Could not verify head rotation"}
        return {"character":name,"turn":yaw,"tilt":tilt}
    if op=="smile":
        value=req["amount"]
        if not 0<=value<=1:
            return {"error":"Outside expression range"}
        keys=faces[name].data.shape_keys.key_blocks
        smile=next(k for k in keys if k.name.endswith("Fcl_MTH_Joy"))
        smile.value=value
        bpy.context.view_layer.update()
        return {"character":name,"shape":smile.name,"amount":smile.value}
    return {"error":"Unknown action"}


def poll():
    try:
        for f in list(queue.glob("*.request"))[:4]:
            if not re.fullmatch("[0-9a-f]{32}",f.stem):
                continue
            try:
                if f.stat().st_size>1024:
                    continue
                req=json.loads(f.read_text(encoding="utf8"))
                result=handle(req)
            except Exception as exc:
                result={"error":type(exc).__name__}
            f.unlink(missing_ok=True)
            temp=f.with_suffix(".reply")
            temp.write_text(json.dumps(result),encoding="utf8")
            temp.replace(f.with_suffix(".response"))
    except OSError:
        pass
    return .25


if bpy.app.background:
    previous=None
else:
    previous=bpy.app.driver_namespace.get("aeris_studio_timer")
if previous and bpy.app.timers.is_registered(previous):
    bpy.app.timers.unregister(previous)
if not bpy.app.background:
    bpy.app.driver_namespace["aeris_studio_timer"]=poll
    bpy.app.timers.register(poll)
