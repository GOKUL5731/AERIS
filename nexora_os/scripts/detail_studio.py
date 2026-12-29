"""Blender material, tailoring, shoe and portrait pass for the two Aeris rigs."""
from pathlib import Path
from math import pi,cos,sin
from mathutils import Vector
import bpy,traceback,sys
import numpy as np

base=Path(__file__).resolve().parents[1]/"art/characters"
scene=bpy.context.scene
draft="--final" not in sys.argv

def tailor(mat,kai):
    nodes=mat.node_tree.nodes
    link=mat.node_tree.links.new
    attr=nodes.new("ShaderNodeAttribute")
    attr.attribute_name="Tailoring"
    split=nodes.new("ShaderNodeSeparateXYZ")
    link(attr.outputs["Vector"],split.inputs[0])
    def op(kind,a,b=0):
        node=nodes.new("ShaderNodeMath")
        node.operation=kind
        for i,val in enumerate([a,b]):
            if isinstance(val,(int,float)): node.inputs[i].default_value=val
            else: link(val,node.inputs[i])
        return node.outputs[0]
    x,y,z=split.outputs
    a=op("ABSOLUTE",x)
    bs=nodes.get("Principled BSDF")
    color=None
    def panel(mask,tint):
        nonlocal color
        n=nodes.new("ShaderNodeMixRGB")
        link(mask,n.inputs[0])
        if color is None: n.inputs[1].default_value=mat.diffuse_color
        else: link(color,n.inputs[1])
        n.inputs[2].default_value=(*tint,1)
        color=n.outputs[0]
    front=op("LESS_THAN",y,-.015)
    panel(op("LESS_THAN",z,.871 if kai else .85),(.009,.009,.015) if kai else (.66,.69,.74))
    if kai:
        edge=op("SUBTRACT",z,op("MULTIPLY",a,1.05))
        def above(value):
            return op("MULTIPLY",front,op("GREATER_THAN",edge,value))
        panel(above(1.162),(.006,.006,.011))
        panel(above(1.182),(.88,.59,.44))
        pocket=op("ADD",a,op("MULTIPLY",.58,op("MAXIMUM",0,op("SUBTRACT",z,.916))))
        def shape(width,bottom,top):
            h=op("MULTIPLY",op("GREATER_THAN",z,bottom),op("LESS_THAN",z,top))
            return op("MULTIPLY",front,op("MULTIPLY",h,op("LESS_THAN",pocket,width)))
        panel(shape(.129,.891,1.026),(.008,.008,.012))
        panel(shape(.124,.895,1.021),(.034,.034,.047))
    else:
        def band(axis,center,width):
            return op("LESS_THAN",op("ABSOLUTE",op("SUBTRACT",axis,center)),width)
        panel(op("GREATER_THAN",a,.35),(.65,.67,.73))
        panel(op("MULTIPLY",front,band(a,.013,.001)),(.59,.6,.66))
        panel(op("MULTIPLY",front,op("GREATER_THAN",op("SUBTRACT",z,op("MULTIPLY",a,1.54)),1.202)),(.78,.435,.193))
        panel(op("LESS_THAN",z,.987),(.017,.018,.028))
        panel(band(z,.95,.018),(.233,.079,.032))
        outer=op("MULTIPLY",band(z,.95,.018),op("LESS_THAN",a,.032))
        inner=op("MULTIPLY",band(z,.95,.013),op("LESS_THAN",a,.027))
        panel(op("MULTIPLY",front,op("SUBTRACT",outer,inner)),(.88,.64,.37))
    link(color,bs.inputs["Base Color"])
    for i,node in enumerate(list(nodes)[5:]):
        node.location=(-1950+185*(i//5),1170-210*(i%5))

def material(name,color,rough=.6,fiber=0,metal=0,skin=False,vertex=False,image=None,cutout=False):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    m.diffuse_color=(*color,1)
    nodes=m.node_tree.nodes
    link=m.node_tree.links.new
    def node(kind,x,y):
        n=nodes.new('ShaderNode'+kind)
        n.location=x,y
        return n
    bs=nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value=(*color,1)
    bs.inputs["Roughness"].default_value=rough
    bs.inputs["Metallic"].default_value=metal
    if any(part in name for part in ("Iris","Sclera","Catchlight")):
        bs.inputs["Specular IOR Level"].default_value=.07
        bs.inputs["Roughness"].default_value=.46
    if skin:
        bs.inputs["Subsurface Weight"].default_value=.115
        bs.inputs["Subsurface Scale"].default_value=.005
        bs.inputs["Specular IOR Level"].default_value=.27
    if image or vertex:
        if image:
            tex=node('TexImage',-825,360)
            tex.image=image
            if cutout:
                link(tex.outputs["Alpha"],bs.inputs["Alpha"])
        else:
            tex=node('VertexColor',-825,360)
            tex.layer_name="Aeris"
        tint=node('MixRGB',-455,375)
        tint.blend_type="MULTIPLY"
        tint.inputs[0].default_value=1.
        tint.inputs[2].default_value=(*color,1.)
        link(tex.outputs["Color"],tint.inputs[1])
        link(tint.outputs[0],bs.inputs["Base Color"])
    if fiber:
        coords=node('TexCoord',-1100,-110)
        noise=node('TexNoise',-865,-110)
        link(coords.outputs["Object"],noise.inputs["Vector"])
        noise.inputs["Scale"].default_value=fiber
        noise.inputs["Detail"].default_value=2.
        bump=node('Bump',-270,-120)
        bump.inputs["Strength"].default_value=.13 if skin else .28
        bump.inputs["Distance"].default_value=.00015 if skin else .00052
        link(noise.outputs["Fac"],bump.inputs["Height"])
        link(bump.outputs["Normal"],bs.inputs["Normal"])
        if not skin:
            bs.inputs["Sheen Weight"].default_value=.2
    return m


def detail(name,rig,points,faces,mat,bone):
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(points,[],faces)
    mesh.update()
    obj=bpy.data.objects.new(name,mesh)
    scene.collection.objects.link(obj)
    mesh.materials.append(mat)
    colors=mesh.color_attributes.new(name="Aeris",type="FLOAT_COLOR",domain="POINT")
    colors.data.foreach_set("color",np.tile(np.array(mat.diffuse_color,dtype=np.float32),len(points)))
    group=obj.vertex_groups.new(name=bone)
    group.add(list(range(len(points))),1.,'REPLACE')
    obj.parent=rig
    obj.modifiers.new("Follow "+bone,'ARMATURE').object=rig
    for p in mesh.polygons:
        p.use_smooth=True
    return obj


def cord(name,rig,paths,mat,bone,r=.0019):
    verts,faces=[],[]
    for path in paths:
        path=list(map(Vector,path))
        for j,p in enumerate(path):
            t=(path[min(j+1,len(path)-1)]-path[max(j-1,0)]).normalized()
            n=t.cross(Vector((0,0,1))).normalized()
            normal=n.cross(t)
            start=len(verts)
            for i in range(8):
                a=i*pi/4
                verts.append(p+r*(n*cos(a)+normal*sin(a)))
                if j:
                    k=start+i
                    l=start+(i+1)%8
                    faces.append((k-8,k,l,l-8))
    return detail(name,rig,verts,faces,mat,bone)


def shoe_details(name,rig,white,trim):
    kai=name=="Kai"
    for sign,side in [(1,'L'),(-1,'R')]:
        paths=[]
        def cross(x,z,y):
            return (sign*(.077+x*(1.15 if kai else 1)), -z*(1.06 if kai else 1), y)
        rows=[(.015,.103),(.029,.094),(.043,.083),(.057,.072),(.071,.065),(.085,.060)]
        for i,((z0,h0),(z1,h1)) in enumerate(zip(rows,rows[1:])):
            for s in (1,-1):
                line=[]
                for j in range(13):
                    t=j/12
                    x=s*.021*(1-2*t)
                    height=h0+(h1-h0)*t-.009*(x/.021)**2+(.0028 if s==1 else 0)
                    line.append(cross(x,z0+(z1-z0)*t,height))
                paths.append(line)
        bone="J_Bip_"+side+"_Foot"
        cord(name+" · Cotton laces "+side,rig,paths,white,bone,.00245)
        bands=[]
        for h in [.018,.0215]:
            bands.append([cross(.041*cos(a),.024+.108*sin(a),h+.004*max(0,sin(a))) for a in np.linspace(0,2*pi,65)])
        cord(name+" · Midsole piping "+side,rig,bands,trim,bone,.0011)


def anatomy(obj,kai):
    m=obj.data
    c=m.color_attributes["Aeris"]
    for vertex in m.vertices:
        x,y,z=vertex.co
        if y>-.025:
            continue
        a=abs(x)
        def gauss(dx,dz,w,h):
            return np.exp(-((a-dx)/w)**2-((z-dz)/h)**2)
        cheek=gauss(.048,1.412,.032,.017)
        bridge=gauss(0,1.407,.012,.009)
        lip=gauss(.004,1.387,.019,.001 if kai else .0065) if kai else np.exp(-((z-1.387-.004*(a/.024)**2)/.0064)**4-(a/.023)**4)
        socket=gauss(.043,1.457,.033,.012)
        color=np.array(c.data[vertex.index].color[:3])
        color*=1.-socket*.19
        color*=1.-np.array([.03,.23,.20] if kai else [-.075,.44,.28])*(cheek+.59*bridge)
        color*=1.-np.array([.16,.57,.51] if kai else [.04,.82,.59])*lip
        c.data[vertex.index].color=(*color,1.)


def refine(name):
    kai=name=="Kai"
    rig=scene.objects[name+" · Root"]
    fleece=material(name+" · Washed cotton",(.024,.024,.034) if kai else (.86,.89,.93),.84,610)
    rib=material(name+" · Ribbed knit",(.01,.01,.015) if kai else (.68,.72,.78),.88,830)
    denim=material(name+" · Denim",(.067,.133,.232) if kai else (.013,.016,.026),.78,770)
    shoe=material(name+" · Leather",(.017,.018,.041) if kai else (.033,.038,.047),.38,1040)
    sole=material(name+" · Rubber",(.76,.79,.81),.68,550)
    white=material(name+" · Braided cotton",(.93,.94,.97),.8,920)
    trim=material(name+" · Edge",(.055,.043,.123) if kai else (.027,.031,.042))
    silver=material(name+" · Sterling",(.8,.86,.95),.22,0,.91)
    for obj in list(scene.objects):
        if obj.type!="MESH" or not obj.name.startswith(name+" · ") or not obj.data.materials:
            continue
        m=obj.data
        if obj.name.endswith("Face"):
            anatomy(obj,kai)
        for i,old in enumerate(list(m.materials)):
            label=old.name.split(".")[0]
            img=next((n.image for n in old.node_tree.nodes if n.type=="TEX_IMAGE" and n.image),None) if old.node_tree else None
            if "SKIN" in label:
                new=material(name+" · Skin",(.98,.96,.95),.48,1120,skin=True,vertex=True)
            elif "Iris" in label:
                new=material(name+" · Iris",(.76,.69,.6),.27,image=img,cutout=True)
            elif "EyeWhite" in label:
                new=material(name+" · Sclera",(.85,.86,.88),.29,image=img)
            elif "EyeHighlight" in label:
                new=material(name+" · Catchlight",(1,1,1),.21,image=img,cutout=True)
                bs=new.node_tree.nodes.get("Principled BSDF")
                bs.inputs["Emission Color"].default_value=(1,1,1,1)
                bs.inputs["Emission Strength"].default_value=.58
            elif "Brow" in label or "Eyeline" in label:
                new=material(name+" · Lash",(.036,.013,.008) if not kai else (.018,.021,.04),.65,image=img,cutout=True)
            elif "FaceMouth" in label:
                new=material(name+" · Smile",(.21,.09,.07) if kai else (.94,.73,.69),.45,image=img)
            elif "Hair" in label:
                new=material(name+" · Chestnut",(.92,.78,.67),.38,image=img,cutout=True) if not kai else material("Kai · Undercut",(.008,.009,.015),.47)
            elif "Chestnut waves" in label:
                new=material("Mira chestnut waves",(1,1,1),.46,vertex=True)
            elif "Raven" in label:
                new=material("Kai · Raven",(1,1,1),.37,vertex=True)
            elif "Shoes" in label:
                new=shoe
            elif "Bottoms" in label:
                new=denim
            elif "Pearl" in label or "collar" in label and not kai:
                new=white
            elif "cord" in label:
                new=white
            elif "aglet" in label or "links" in label:
                new=silver
            elif label in ("Hood","Folded collar"):
                new=material(name+" Hood lining",(.015,.015,.024),.87,780)
            else:
                new=fleece
            m.materials[i]=new
        if obj.name.endswith("Body"):
            coords=np.empty(len(m.vertices)*3,dtype=np.float32)
            m.vertices.foreach_get("co",coords)
            m.attributes.new("Tailoring","FLOAT_VECTOR","POINT").data.foreach_set("vector",coords)
            tailor(fleece,kai)
            slots={}
            for mat in [shoe,sole,denim,fleece,rib,white]:
                slots[mat.name]=len(m.materials)
                m.materials.append(mat)
            for poly in m.polygons:
                x,y,z=poly.center
                a=abs(x)
                current=m.materials[poly.material_index]
                mat=None
                if current==shoe:
                    if z<.027 or y<-.092 and z<.057: mat=sole
                    elif a>.114 and abs(z-.058+.18*y)<.005: mat=white
                elif "Skin" in current.name and kai:
                    if z<.155:mat=shoe if not .128<z<.141 else white
                    elif z<.97:mat=denim
                    elif z>1.14 and .136<a<.512:mat=rib if a>.467 else fleece
                if mat:poly.material_index=slots[mat.name]
    shoe_details(name,rig,white,trim)
def studio():
    for name in ["Mira","Kai"]:
        refine(name)
    for label,pos,energy,size,color in [
        ("Softbox",(-2.4,-3,3.75),250,2.6,(1,.88,.77)),
        ("Fill",(2.1,-2.2,1.9),125,2.2,(.78,.88,1)),
        ("Rim",(.6,1.6,3.3),290,1.9,(.67,.81,1))]:
        data=bpy.data.lights.new(label,'AREA')
        data.energy=energy
        data.shape='DISK'
        data.size=size
        data.color=color
        light=bpy.data.objects.new(label,data)
        scene.collection.objects.link(light)
        light.location=pos
        light.rotation_euler=(Vector((0,0,1.1))-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    scene.render.engine="CYCLES"
    p=bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type="OPTIX"
    p.refresh_devices()
    for device in p.devices:
        device.use=device.type=="OPTIX"
    scene.cycles.device='GPU'
    scene.cycles.samples=8 if draft else 24
    scene.cycles.preview_samples=12
    scene.cycles.use_preview_denoising=True
    scene.cycles.use_denoising=True
    scene.cycles.max_bounces=5
    scene.cycles.transparent_max_bounces=16
    scene.view_settings.view_transform="AgX"
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.world.color=(.086,.116,.179)
    scene.render.resolution_percentage=100
    scene.render.resolution_x=1080 if draft else 2400
    scene.render.resolution_y=980 if draft else 2200
    scene.render.filepath=str(base/("Tailoring.png" if draft else "Aeris Studio HD.png"))
    if not bpy.app.background:
        for area in bpy.context.screen.areas:
            if area.type=="VIEW_3D":
                space=area.spaces.active
                space.region_3d.view_location=(0,0,1.31)
                space.region_3d.view_distance=1.22
                space.shading.type="RENDERED"
                space.shading.use_scene_lights_render=True
                space.shading.use_scene_world_render=True
        path=base/"Aeris Live.blend"
        if not path.exists():
            bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True)
        connection=Path(__file__).with_name("studio_connection.py").resolve()
        exec(compile(connection.read_text(encoding="utf8"),str(connection),"exec"),{"__file__":str(connection)})
        (base/"live.log").write_text(str(bpy.data.filepath))
        return
    if not draft:
        file=base/"Aeris Studio HD.blend"
        if file.exists():
            raise ValueError("Output project already exists")
        bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True)
    bpy.ops.render.render(write_still=True,scene=scene.name)
    if not draft:
        scene.camera.data.ortho_scale=.677
        scene.render.resolution_x=1100
        scene.render.resolution_y=1200
        for name,x in [("Kai",.45),("Mira",-.45)]:
            scene.camera.location=(x,-5,1.353)
            scene.render.filepath=str(base/(name+" Studio.png"))
            bpy.ops.render.render(write_still=True,scene=scene.name)
    (base/"tailor.log").write_text(scene.render.filepath)


try:
    studio()
except Exception:
    (base/"detail-error.log").write_text(traceback.format_exc())
    raise
