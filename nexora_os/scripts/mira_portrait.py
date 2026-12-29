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
        obj.vertex_groups.new(name="J_Bip_C_Head" if label.startswith(("Skin","Wave","Iris","Glint","Lip","Sclera","Stud","Ear","Smile","Arch","Base","Lash","Liner","Lid")) and " " not in label else "J_Bip_C_UpperChest").add(list(range(len(verts))),1.,'REPLACE')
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
            bs.inputs["Roughness"].default_value={"Wave":.375,"Lip":.4,"Skin":.475}.get(category,.6)
            bs.inputs["Specular IOR Level"].default_value=.035 if category in ("Line","Iris","Sclera") else .26
            if category=="Skin":
                bs.inputs["Subsurface Weight"].default_value=.19
                bs.inputs["Subsurface Scale"].default_value=.009
            if category=="Glint":
                bs.inputs["Emission Color"].default_value=(1,1,1,1)
                bs.inputs["Emission Strength"].default_value=2
            mats[category]=mat
        mesh.materials.append(mats[category])
    scene.camera.location=(-.45,-5,1.445)
    scene.camera.data.ortho_scale=.312
    scene.render.resolution_x=scene.render.resolution_y=800
    scene.cycles.samples=7
    scene.world.color=(.29,.31,.35)
    for o in scene.objects:
        if o.type=="LIGHT":
            o.data.size*=1.25
            o.data.energy*=.88
    scene.view_settings.look="AgX - Medium High Contrast"
    scene.view_settings.exposure=.28
    scene.render.filepath=str(base/"Mira Review.png")
    if bpy.app.background:
        bpy.ops.render.render(write_still=True)
        (base/"tailor.log").write_text("review complete")
    else:
        import os
        ref=Path(os.environ["TEMP"])/"codex-clipboard-105a038f-5017-4ed4-a1db-8954bcd7574a.png"
        if ref.exists():
            img=bpy.data.images.load(str(ref))
            img.pack()
            pane=next((a for a in bpy.context.screen.areas if a.type=="PROPERTIES"),None)
            if pane:
                pane.type="IMAGE_EDITOR"
                pane.spaces.active.image=img
                with bpy.context.temp_override(area=pane,region=next(r for r in pane.regions if r.type=='WINDOW')):
                    bpy.ops.image.view_all(fit_view=True)
        for area in bpy.context.screen.areas:
            if area.type=="VIEW_3D":
                space=area.spaces.active
                space.region_3d.view_perspective="CAMERA"
                space.region_3d.view_camera_zoom=0
                space.shading.type="RENDERED"
                space.shading.use_scene_lights_render=True
                space.shading.use_scene_world_render=True
        scene.cycles.preview_samples=12
        scene.cycles.use_preview_denoising=True
        scene.cycles.samples=28
        scene.render.resolution_x=scene.render.resolution_y=1800
        scene.render.filepath=str(base/"Mira Soft Portrait.png")
        file=base/"Mira Soft Study.blend"
        if file.exists():raise FileExistsError(str(file))
        bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True)
        log=base/"soft-live.log"
        log.write_text("Live sculpt open")
        source=base/"Mira-sculpt.npz"
        stamp=[source.stat().st_mtime_ns]
        def redraw():
            if bpy.context.scene!=scene:return .5
            try:
                if stamp[0]!=source.stat().st_mtime_ns:
                    with np.load(source,allow_pickle=False) as pending:
                        edits=[]
                        for key in pending.files:
                            if not key.endswith("V"):continue
                            obj=scene.objects["Mira portrait · "+key[:-1]]
                            coords=pending[key]
                            if coords.shape!=(len(obj.data.vertices),3) or not np.isfinite(coords).all():raise ValueError(key)
                            edits.append((obj.data,coords,pending[key[:-1]+"C"]))
                    for mesh,coords,color in edits:
                        mesh.vertices.foreach_set("co",coords.ravel())
                        mesh.color_attributes["Aeris"].data.foreach_set("color",np.column_stack((color,np.ones(len(coords),dtype='f'))).ravel())
                        mesh.update()
                    stamp[0]=source.stat().st_mtime_ns
                    bpy.context.view_layer.update()
                    log.write_text("Updated "+str(len(edits))+" meshes "+str(stamp[0]))
                done=base/"finish-mira.flag"
                if done.exists():
                    done.unlink()
                    file=base/"Mira Soft Portrait.blend"
                    if not file.exists():
                        bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True)
                        log.write_text("Saved "+str(file))
                    return None
            except Exception:
                log.write_text(traceback.format_exc())
            return .5
        bpy.app.timers.register(redraw)

try:
    show()
except Exception:
    (base/"detail-error.log").write_text(traceback.format_exc())
    raise
