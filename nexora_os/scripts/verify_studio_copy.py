from pathlib import Path
import bpy,traceback,json
folder=Path(__file__).resolve().parents[1]/"art/characters"
try:
    scene=bpy.context.scene
    assert scene.name.startswith("Aeris")
    checks={}
    for name in ("Kai","Mira"):
        obj=next(o for o in scene.objects if o.name.startswith(name+" · Face") and o.type=="MESH")
        shape=next(k for k in obj.data.shape_keys.key_blocks if k.name.endswith("Fcl_MTH_Joy"))
        rig=next(o for o in scene.objects if o.type=="ARMATURE" and o.name.startswith(name))
        turn=rig.pose.bones["J_Bip_C_Head"].matrix_basis.to_quaternion().angle
        assert abs(shape.value-.36)<.0001 and turn>.1
        checks[name]=[shape.value,turn]
    scene.render.filepath=str(folder/"Aeris-MCP.png")
    bpy.ops.render.render(write_still=True,scene=scene.name)
    (folder/"verify.log").write_text(json.dumps(checks))
except Exception:
    (folder/"blender-error.log").write_text(traceback.format_exc())
    raise
