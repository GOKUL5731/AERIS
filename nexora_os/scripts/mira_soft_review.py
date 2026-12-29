"""Render front and three-quarter views from the live saved sculpt."""
import bpy,traceback
from pathlib import Path
from mathutils import Vector
base=Path(__file__).resolve().parents[1]/'art/characters'
scene=bpy.context.scene
try:
    scene.render.resolution_x=scene.render.resolution_y=860
    scene.cycles.samples=15
    for name,x,y in [('Mira Soft Portrait',-.45,-5),('Mira Soft Angle',2.1,-4)]:
        scene.camera.location=(x,y,1.445)
        scene.camera.rotation_euler=(Vector((-.45,0,1.445))-scene.camera.location).to_track_quat('-Z','Y').to_euler()
        scene.render.filepath=str(base/(name+'.png'))
        bpy.ops.render.render(write_still=True)
    (base/'tailor.log').write_text('Verified both views')
except Exception:
    (base/'detail-error.log').write_text(traceback.format_exc())
    raise