from pathlib import Path
import bpy,numpy as np,traceback,sys
base=Path(__file__).resolve().parents[1]/"art/characters"
scene=bpy.context.scene
def show():
    rig=scene.objects["Mira · Root"]
    for o in scene.objects:
        if o.name.startswith("Mira · ") and o.type=="MESH":
            o.hide_render=True
            o.hide_set(True)
    data=np.load(base/"Mira-sculpt.npz")
    mats={}
    for key in data.files:
        if key[-1]!="V":continue
        label=key[:-1]
        mesh=bpy.data.meshes.new(label)
        verts=data[key]
        mesh.from_pydata(verts.tolist(),[],data[label+"F"].tolist())
        mesh.update()
        mesh.polygons.foreach_set("use_smooth",np.ones(len(mesh.polygons),dtype=bool))
        obj=bpy.data.objects.new("Mira portrait · "+label,mesh)
        scene.collection.objects.link(obj)
        obj.parent=rig
        obj.vertex_groups.new(name="J_Bip_C_Head" if label.startswith(("Skin","Wave","Iris","Glint","Lip","Sclera","Stud","Ear","Smile","Arch","Base","Lash","Liner")) and " " not in label else "J_Bip_C_UpperChest").add(list(range(len(verts))),1.,'REPLACE')
        obj.modifiers.new("Head","ARMATURE").object=rig
        c=mesh.color_attributes.new(name="Aeris",type="FLOAT_COLOR",domain="POINT")
        c.data.foreach_set("color",np.column_stack((data[label+"C"],np.ones(len(verts),dtype='f'))).ravel())
        category=next((k for k in ["Skin","Wave","Iris","Glint","Lip","Sclera","Stud"] if label.startswith(k)),"Line")
        if category not in mats:
            mat=bpy.data.materials.new("Portrait "+category)
            mat.use_nodes=True
            nodes=mat.node_tree.nodes
            bs=nodes.get("Principled BSDF")
            tex=nodes.new("ShaderNodeVertexColor")
            tex.layer_name="Aeris"
            tex.location=(-440,225)
            mat.node_tree.links.new(tex.outputs["Color"],bs.inputs["Base Color"])
            bs.inputs["Roughness"].default_value={"Wave":.375,"Lip":.4,"Skin":.52}.get(category,.6)
            bs.inputs["Specular IOR Level"].default_value=.035 if category in ("Line","Iris","Sclera") else .26
            if category=="Skin":
                bs.inputs["Subsurface Weight"].default_value=.10
                bs.inputs["Subsurface Scale"].default_value=.005
            if category=="Glint":
                bs.inputs["Emission Color"].default_value=(1,1,1,1)
                bs.inputs["Emission Strength"].default_value=2
            mats[category]=mat
        mesh.materials.append(mats[category])
    scene.camera.location=(-.44346,-5,1.23372)
    scene.camera.data.ortho_scale=.6976
    scene.render.resolution_x=scene.render.resolution_y=640
    scene.cycles.samples=5
    scene.world.color=(.216,.234,.283)
    scene.render.filepath=str(base/"Mira Review.png")
    if bpy.app.background:
        bpy.ops.render.render(write_still=True)
        (base/"tailor.log").write_text("review complete")
try:
    show()
except Exception:
    (base/"detail-error.log").write_text(traceback.format_exc())
    raise
