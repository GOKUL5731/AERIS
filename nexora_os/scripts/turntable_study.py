from pathlib import Path
import bpy,sys,math
from math import sin,cos,pi
root=Path(__file__).resolve().parents[1]
src=root/'art/characters/study-v2'
out=root/'docs/artifacts/companion/study-v2'
dest=out/'turn'
dest.mkdir(exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=str(src/'Mira and Kai - Human Face Studies.blend'))
scene=bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='FLAT'
scene.display.shading.color_type='TEXTURE'
scene.display.shading.background_type='WORLD'
scene.render.resolution_percentage=100
scene.render.resolution_x=1280
scene.render.resolution_y=720
scene.render.image_settings.file_format='PNG'
scene.view_settings.view_transform='Standard'
scene.render.fps=24
N=240
scene.frame_end=N
bpy.ops.object.camera_add(location=(0,-2,-.067),rotation=(pi/2,0,0))
scene.camera=bpy.context.object
scene.camera.data.type='ORTHO'
scene.camera.data.ortho_scale=.9
scene.timeline_markers.clear()
for i,label in enumerate(['Front','Profile','Back','Profile']):
    scene.timeline_markers.new(label,frame=1+i*N//4)
for j,name in enumerate(('Mira','Kai')):
    head=bpy.data.objects[name+' | Face study']
    torso=bpy.data.objects[name+' | Shoulders']
    pivot=head.parent
    pivot.animation_data_clear()
    keys=head.data.shape_keys
    keys.animation_data_clear()
    torso.rotation_mode='XYZ'
    base=torso.location.copy()
    for f in range(N+1):
        t=2*pi*f/N
        breathing=.0016*sin(2*t+j)
        for obj in [pivot,torso]:
            obj.rotation_euler.z=t
            obj.location.z=(base.z if obj==torso else 0)+breathing
            obj.keyframe_insert(data_path='rotation_euler',index=2,frame=f+1)
            obj.keyframe_insert(data_path='location',index=2,frame=f+1)
        for key,value in [('joy',.11+.22*(1-cos(t*2+j))*.5),('blink',sum(max(0,1-abs(f-a)/2.6)**1.5 for a in [13+6*j,109+8*j,218-8*j])),('lookX',sin(3*t+j)*.23)]:
            sk=keys.key_blocks[key]
            sk.value=value
            sk.keyframe_insert('value',frame=f+1)
scene.frame_set(1)
full='--full' in sys.argv
if full:
    bpy.ops.wm.save_as_mainfile(filepath=str(src/'Aeris 360.blend'),compress=True)
for f in range(N) if full else [0,60,120,180]:
    scene.frame_set(f+1)
    scene.render.filepath=str(dest/f'{f:03}.png')
    bpy.ops.render.render(write_still=True)
(dest/'status.txt').write_text('full' if full else 'check')
