import bpy, traceback
from pathlib import Path
base=Path(__file__).resolve().parents[1]/'art/characters'
try:
    p=bpy.context.preferences.addons['cycles'].preferences
    p.compute_device_type='OPTIX'
    p.refresh_devices()
    data=[str([(d.name,d.type) for d in p.devices])]
    for o in bpy.context.scene.objects:
        if o.type=='MESH':
            data.append(o.name+' '+str([(m.name,[(n.image.name,n.image.size[:]) for n in m.node_tree.nodes if n.type=='TEX_IMAGE' and n.image] if m.node_tree else []) for m in o.data.materials]))
    (base/'materials.log').write_text('\n'.join(data))
except:
    (base/'detail-error.log').write_text(traceback.format_exc())