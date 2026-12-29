"""Render the saved Blender study using its packed textures and animated shapes."""
from pathlib import Path
import bpy,math,sys
study="--study" in sys.argv
root=Path(__file__).resolve().parents[1]
if not study:bpy.ops.wm.open_mainfile(filepath=str(root/"art/characters/Mira and Kai - Human Face Studies.blend"))
scene=bpy.context.scene
bpy.ops.object.camera_add(location=(0,-2,-.067 if study else 0),rotation=(math.pi/2,0,0))
scene.camera=bpy.context.object
scene.camera.data.type='ORTHO'
scene.camera.data.ortho_scale=.88 if study else .56
scene.render.engine="BLENDER_WORKBENCH"
scene.display.shading.light="FLAT"
scene.display.shading.color_type="TEXTURE"
scene.display.shading.background_type="WORLD"
scene.render.resolution_percentage=100
scene.render.resolution_x=1200
scene.render.resolution_y=680
scene.render.image_settings.file_format="PNG"
scene.view_settings.view_transform='Standard'
for frame,label in [(1,'Front'),(30,'Angle')]:
    scene.frame_set(frame)
    out=root/'docs/artifacts/companion'
    if study:out=out/'study-v2'
    scene.render.filepath=str(out/f"Blender-{label}.png")
    bpy.ops.render.render(write_still=True)
