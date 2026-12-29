"""Render the front of the saved, editable portrait with a neutral camera background."""
import bpy,traceback
from pathlib import Path
base=Path(__file__).resolve().parents[1]/'art/characters'
try:
    scene=bpy.context.scene
    scene.camera.location=(-.44346,-5,1.23372)
    scene.camera.data.ortho_scale=.6976
    world=scene.world
    world.use_nodes=True
    nodes=world.node_tree.nodes
    links=world.node_tree.links
    ray=nodes.new('ShaderNodeLightPath')
    mix=nodes.new('ShaderNodeMixShader')
    bg=nodes.new('ShaderNodeBackground')
    bg.inputs[0].default_value=(1,1,1,1)
    bg.inputs[1].default_value=3
    links.new(ray.outputs['Is Camera Ray'],mix.inputs[0])
    links.new(nodes.get('Background').outputs[0],mix.inputs[1])
    links.new(bg.outputs[0],mix.inputs[2])
    links.new(mix.outputs[0],nodes.get('World Output').inputs['Surface'])
    scene.render.resolution_x=scene.render.resolution_y=1600
    scene.cycles.samples=18
    scene.render.filepath=str(base/'Mira Portrait.png')
    bpy.ops.render.render(write_still=True)
    scene.cycles.samples=8
    scene.render.resolution_x=scene.render.resolution_y=640
    scene.render.filepath=str(base/'Mira Preview.png')
    bpy.ops.render.render(write_still=True)
    (base/'tailor.log').write_text('Rendered portrait and preview')
except Exception:
    (base/'detail-error.log').write_text(traceback.format_exc())
    raise