import bpy
from pathlib import Path
r=bpy.context.scene.objects['Mira · Root']
Path(__file__).resolve().parents[1].joinpath('art/characters/tailor.log').write_text('\n'.join([o.name for o in bpy.context.scene.objects if o.name.startswith("Mira")]+[str((b.name,tuple(round(v,4) for v in b.head_local),tuple(round(v,4) for v in b.tail_local))) for b in r.data.bones if 'Bip_L' in b.name or 'Adj_L' in b.name]))