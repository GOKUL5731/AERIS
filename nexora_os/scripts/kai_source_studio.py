"""Create a separate Blender project for Kai's original animated upper body."""
import bpy,traceback
from pathlib import Path
from math import pi
base=Path(__file__).resolve().parents[1]
out=base/'art/characters'
def studio():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.fps=30
    bpy.ops.import_scene.gltf(filepath=str(base/'frontend/src/assets/kai.glb'))
    rig=next(o for o in scene.objects if o.type=='ARMATURE')
    obj=next(o for o in scene.objects if o.type=='MESH')
    rig.hide_set(True)
    scene.frame_start=0
    scene.frame_end=30
    def sample(frame):
        scene.frame_set(frame)
        mesh=obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        return [v.co.copy() for v in mesh.vertices]
    a,b=sample(0),sample(8)
    moved=sum((u-v).length>.001 for u,v in zip(a,b))
    assert moved>1000,moved
    scene.frame_set(0)
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            from mathutils import Quaternion
            view=area.spaces.active
            view.overlay.show_overlays=False
            view.region_3d.view_rotation=Quaternion((1,0,0),pi/2)
            view.region_3d.view_perspective='ORTHO'
            view.region_3d.view_location=(0,0,.95)
            view.region_3d.view_distance=2.36
    name=out/"Kai Source Walk.blend"
    if not name.exists():
        bpy.ops.wm.save_as_mainfile(filepath=str(name),compress=True)
    (out/'kai-import.log').write_text(f'{len(rig.data.bones)} bones, {len(bpy.data.actions)} actions, {moved} of {len(a)} vertices moved')
try:
    studio()
except Exception:
    (out/'kai-import.log').write_text(traceback.format_exc())
    raise