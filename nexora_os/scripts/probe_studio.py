import bpy,traceback
from pathlib import Path
out=Path(__file__).resolve().parents[1]/"art/characters"
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(out/"Kai.glb"),merge_vertices=False)
    info=[]
    for o in bpy.context.scene.objects:
        if o.type=="ARMATURE":
            info.extend([(o.name,[b.name for b in o.pose.bones if "UpperArm" in b.name])])
            for b in o.pose.bones:
                if b.name.endswith(("UpperArm","Head","UpperChest")):
                    info.append((b.name,str(o.matrix_world@b.head),str(o.matrix_world@b.tail)))
        if o.type=="MESH":
            info.append((o.name,len(o.data.vertices),[m.name for m in o.data.materials],str(o.matrix_world),len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0))
    (out/"rig.log").write_text('\n'.join(map(str,info)))
except Exception:
    (out/"blender-error.log").write_text(traceback.format_exc())
    raise
