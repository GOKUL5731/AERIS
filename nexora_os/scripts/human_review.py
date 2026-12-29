"""Open both experimental face rigs in a separate, self-contained Blender review."""
from pathlib import Path
import math, traceback, sys
study='--study' in sys.argv
import bpy
from mathutils import Quaternion

root=Path(__file__).resolve().parents[1]
out=root/'art/characters'
if study:out=out/'study-v2'
log=out/'human-review.log'

def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.fps=24
    scene.frame_start=1
    scene.frame_end=144
    scene.world=bpy.data.worlds.new('Slate')
    scene.world.color=(.022,.028,.047)
    info=[]
    for name,x in [('Mira',-.133),('Kai',.133)]:
        if study:
            x*=1.55
            bpy.ops.import_scene.gltf(filepath=str(out/(name.lower()+'-bust-human.glb')))
            body=next(o for o in bpy.context.selected_objects if o.type=='MESH')
            body.name=name+' | Shoulders'
            body.location=(x,0,-1.45)
            for mat in body.data.materials:
                nodes=mat.node_tree.nodes
                nodes.active=next(n for n in nodes if n.type=='TEX_IMAGE')
                if not nodes.active.image.packed_file:nodes.active.image.pack()
        path=(out if study else root/'frontend/src/assets')/(name.lower()+'-human.glb')
        bpy.ops.import_scene.gltf(filepath=str(path))
        obj=next(o for o in bpy.context.selected_objects if o.type=='MESH')
        obj.name=name+' | Face study'
        obj.location=(x,0,-1.45)
        rig=bpy.data.objects.new(name+' | Head turn',None)
        scene.collection.objects.link(rig)
        rig.location=(x,0,0)
        obj.parent=rig
        obj.location.x=0
        for at,angle in [(1,0),(30,36),(65,-36),(88,0),(144,0)]:
            rig.rotation_euler.z=math.radians(angle)
            rig.keyframe_insert(data_path="rotation_euler",frame=at)
        keys=obj.data.shape_keys.key_blocks
        for label,frames in {
            'blink':[(1,0),(89,0),(91,1),(94,0),(144,0)],
            'speak':[(1,0),(98,0),(103,.54),(109,.2),(116,.75),(121,0),(144,0)],
            'round':[(1,0),(108,0),(116,.6),(121,0),(144,0)],
            'joy':[(1,0),(121,0),(132,.6),(144,0)]}.items():
            for frame,value in frames:
                keys[label].value=value
                keys[label].keyframe_insert('value',frame=frame)
        for mat in obj.data.materials:
            nodes=mat.node_tree.nodes
            tex=next(n for n in nodes if n.type=='TEX_IMAGE')
            nodes.active=tex
            if not tex.image.packed_file:tex.image.pack()
        info.append((obj.name,len(obj.data.vertices),len(obj.data.polygons),list(keys.keys())))
    for label,frame in [('Front',1),('Right',30),('Left',65),('Blink',91),('Lip test',103),('Smile',132)]:
        scene.timeline_markers.new(label,frame=frame)
    scene.frame_set(1)
    bpy.ops.object.select_all(action='DESELECT')
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.overlay.show_overlays=False
            space.shading.type='SOLID'
            space.shading.light='FLAT'
            space.shading.color_type='TEXTURE'
            space.shading.background_type='WORLD'
            view=space.region_3d
            view.view_rotation=Quaternion((1,0,0),math.pi/2)
            view.view_perspective='ORTHO'
            view.view_location=(0,0,-.067 if study else .003)
            view.view_distance=.76 if study else .47
    dest=out/'Mira and Kai - Human Face Studies.blend'
    if dest.exists() and not study:raise FileExistsError(dest)
    bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(dest))
    assert all(len(o.data.shape_keys.key_blocks)==9 for o in bpy.context.scene.objects if o.type=='MESH')
    assert len([o for o in bpy.context.scene.objects if o.type=='MESH'])==(4 if study else 2)
    assert all(img.packed_file for img in bpy.data.images if img.source=='FILE')
    if study:
        import runpy
        runpy.run_path(str(root/'scripts/render_human_review.py'))
    log.write_text(str(info)+' Reopened and checked',encoding='utf8')

try:
    build()
except Exception:
    log.write_text(traceback.format_exc(),encoding='utf8')
    raise
