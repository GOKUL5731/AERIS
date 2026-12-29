"""Build the Aeris character scene in Blender. Other scenes stay intact."""
import bpy
from mathutils import Matrix, Vector, Quaternion
from pathlib import Path
from math import pi
import numpy as np
import json,traceback

folder=Path(__file__).resolve().parents[1]/"art/characters"


def pigment(mesh,colors):
    attr=mesh.color_attributes.new(name="Aeris",type='FLOAT_COLOR',domain='POINT')
    rgba=np.column_stack((colors,np.ones(len(colors)))).astype(np.float32)
    attr.data.foreach_set('color',rgba.ravel())
    mesh.color_attributes.active_color=attr


def paint(obj,kai):
    m=obj.data
    coords=np.array([v.co[:] for v in m.vertices])
    colors=np.ones_like(coords)
    skin=[.92,.61,.46] if kai else [.78,.435,.193]
    for i,mat in enumerate(m.materials):
        name=mat.name.split('.')[0]
        ids=np.unique([v for f in m.polygons if f.material_index==i for v in f.vertices])
        if len(ids)==0:
            continue
        x,y,z=coords[ids].T
        a=np.abs(x)
        c=np.ones((len(ids),3))
        if 'SKIN' in name:
            c[:]=skin
            if kai and 'Body' in name:
                c[z<.96]=[.105,.195,.315]
                c[z<.155]=[.028,.023,.055]
                c[(z<.145)&(z>.127)]=[.7,.73,.84]
                c[(z>1.16)&(a>.128)&(a<.513)]=[.024,.024,.034]
                c[(z>1.16)&(a>.465)&(a<.512)]=[.012,.012,.019]
        elif 'Tops' in name and kai:
            c[:]=[.024,.024,.034]
            c[z<.869]=[.011,.011,.017]
            c[(z-1.05*a>1.182)&(y<-.015)]=skin
        elif 'Tops' in name:
            c[:]=[.86,.86,.91]
            c[a>.35]=[.65,.67,.73]
            c[(z-1.54*a>1.202)&(y<0)]=skin
            c[z<.987]=[.017,.018,.028]
            c[abs(z-.95)<.018]=[.233,.079,.032]
        elif 'Shoes' in name and kai:
            c[:]=[.023,.024,.056]
            c[(z<.036)|(y<-.09)]=[.81,.84,.93]
        elif 'HairBack' in name and kai:
            c[:]=[.025,.043,.095]
        elif 'EyeHighlight' in name or 'EyeWhite' in name:
            c[:]=[.98,.98,1.]
        elif 'FaceBrow' in name or 'Eyeline' in name:
            c[:]=[.022,.012,.01]
        else:
            tex=next((n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE' and n.image),None)
            if tex and m.uv_layers.active:
                uv=np.zeros((len(m.vertices),2))
                for loop in m.loops:
                    uv[loop.vertex_index]=m.uv_layers.active.data[loop.index].uv
                w,h=tex.size
                pixels=np.empty(w*h*4,dtype=np.float32)
                tex.pixels.foreach_get(pixels)
                u,v=uv[ids].T
                c=pixels.reshape(h,w,4)[(v*h).astype(int)%h,(u*w).astype(int)%w,:3]
        colors[ids]=c
    pigment(m,colors)
    for poly in m.polygons:
        poly.use_smooth=True


def accessories(rig,name):
    names=["Raven hair","Hood","Folded collar","Left cord","Left aglet","Right cord","Right aglet"]
    if name=="Mira": names=["Left collar","Right collar","Pearl A","Pearl B","Pearl C","Chestnut waves"]
    for label,part in zip(names,json.loads((folder/(name+"-accessories.json")).read_text()),strict=True):
        coords=np.reshape(part["vertices"],(-1,3))[:,[0,2,1]]
        coords[:,1]*=-1
        faces=np.reshape(part["triangles"],(-1,3))
        mesh=bpy.data.meshes.new(label)
        mesh.from_pydata(coords.tolist(),[],faces.tolist())
        mesh.update()
        obj=bpy.data.objects.new(name+" · "+label,mesh)
        bpy.context.scene.collection.objects.link(obj)
        colors=np.reshape(part["colors"],(-1,3)) if part["colors"] else np.tile(part["color"],(len(coords),1))
        pigment(mesh,colors)
        for poly in mesh.polygons:
            poly.use_smooth=True
        group=obj.vertex_groups.new(name="J_Bip_C_Head" if part["hair"] else "J_Bip_C_UpperChest")
        group.add(list(range(len(coords))),1.0,'REPLACE')
        obj.modifiers.new("Character rig",'ARMATURE').object=rig
        obj.parent=rig
        mat=bpy.data.materials.new(label)
        mat.diffuse_color=(*colors.mean(0),1.)
        mat.metallic=.62 if label=="Silver links" else 0
        mesh.materials.append(mat)


def character(name,offset):
    before=set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(folder/(name+".glb")),merge_vertices=False)
    added=set(bpy.data.objects)-before
    rig=next(o for o in added if o.type=='ARMATURE')
    for obj in added:
        if obj.type=='MESH' and obj.data.materials:
            paint(obj,name=="Kai")
        obj.name=name+" · "+obj.name
    accessories(rig,name)
    # Pose auxiliary sleeve/roll bones as well as the upper arms.
    pose=rig.pose.bones
    transforms={}
    for side,sign in [('L',1),('R',-1)]:
        anchor=pose["J_Bip_"+side+"_UpperArm"].head.copy()
        rotation=Matrix.Translation(anchor)@Matrix.Rotation(sign*1.296,4,'Y')@Matrix.Translation(-anchor)
        for b in pose:
            if sign*b.head.x>=.102 and b.head.z>1.10 and b.head.z<1.36 and side in b.name.split('_'):
                transforms[b.name]=rotation@b.matrix
    for b in sorted(pose,key=lambda pb:len(pb.parent_recursive)):
        if b.name in transforms:
            b.matrix=transforms[b.name]
            bpy.context.view_layer.update()
    rig.location.x+=offset
    if name=="Kai":
        rig.scale.x*=1.14
    rig.hide_set(True)
    return rig


def create():
    scene=bpy.data.scenes.new("Aeris · Character studio")
    bpy.context.window.scene=scene
    character("Mira",-.45)
    character("Kai",.45)
    bpy.ops.object.select_all(action='DESELECT')
    scene.render.engine='BLENDER_WORKBENCH'
    scene.view_settings.view_transform='Standard'
    scene.world=bpy.data.worlds.new("Aeris backdrop")
    scene.world.color=(.052,.066,.10)
    def display(s):
        s.color_type='VERTEX'
        s.light='STUDIO'
        s.show_cavity=True
        s.cavity_type='WORLD'
        s.curvature_ridge_factor=.5
        s.show_specular_highlight=False
        s.show_object_outline=False
    display(scene.display.shading)
    cam=bpy.data.cameras.new("Portrait")
    camera=bpy.data.objects.new("Studio view",cam)
    scene.collection.objects.link(camera)
    camera.location=(0,-5,.84)
    camera.rotation_euler=(pi/2,0,0)
    cam.type='ORTHO'
    cam.ortho_scale=2
    scene.camera=camera
    camera.hide_set(True)
    scene.render.resolution_x=1050
    scene.render.resolution_y=960
    scene.render.resolution_percentage=100
    scene.render.filepath=str(folder/"Blender-preview.png")
    for screen in bpy.data.screens:
        if not screen.name.startswith("Layout"):
            continue
        for area in screen.areas:
            if area.type=='VIEW_3D':
                space=area.spaces.active
                space.shading.type='SOLID'
                display(space.shading)
                space.overlay.show_overlays=False
                view=space.region_3d
                view.view_perspective='ORTHO'
                view.view_rotation=Quaternion((1,0,0),pi/2)
                view.view_location=(0,0,.835)
                view.view_distance=2.15
    if bpy.app.background:
        bpy.ops.wm.save_as_mainfile(filepath=str(folder/"Studio-test.blend"),compress=True)
        bpy.ops.render.render(write_still=True,scene=scene.name)
    else:
        connection=Path(__file__).with_name("studio_connection.py").resolve()
        bpy.data.texts.load(str(connection))
        exec(compile(connection.read_text(encoding="utf8"),str(connection),"exec"),{"__file__":str(connection)})
        path=folder/"Aeris Studio.blend"
        if path.exists():
            path=Path(bpy.path.ensure_ext(bpy.path.abspath(str(folder/scene.name.replace("·","-"))),".blend"))
        if not path.exists():
            bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True)
    (folder/"scene.log").write_text(scene.name+" "+str(len(scene.objects))+" objects")


try:
    create()
except Exception:
    (folder/"blender-error.log").write_text(traceback.format_exc())
    raise
