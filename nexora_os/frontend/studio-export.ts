// Reuse the application garment fit and accessories in Blender's editable scene.
import {BufferAttribute, BufferGeometry, Group, Mesh, MeshStandardMaterial} from 'three'
import {readFileSync,writeFileSync} from 'node:fs'
import {fitCompanion} from './src/components/companionFit'
import {sweptHair} from './src/components/kaiHair'
import {blouseDetails} from './src/components/miraBlouse'
import {hoodieDetails} from './src/components/kaiStreetwear'
const bin=readFileSync('../art/characters/studio.vrm')
const n=bin.readUInt32LE(12)
const gltf=JSON.parse(bin.toString('utf8',20,n+20))
for(const kai of [false,true]){
 const data:any={parts:{},accessories:[]}
 for(const m of gltf.meshes)for(const p of m.primitives){
   const g=new BufferGeometry(),a=gltf.accessors[p.attributes.POSITION]
   const offset=n+28+gltf.bufferViews[a.bufferView].byteOffset
   const pos=new Float32Array(bin.buffer,bin.byteOffset+offset,a.count*3).slice()
   g.setAttribute('position',new BufferAttribute(pos,3))
   const mat=new MeshStandardMaterial()
   mat.name=gltf.materials[p.material].name
   const mesh=new Mesh(g,mat)
   fitCompanion(mesh,kai)
   if(mesh.visible)data.parts[p.material]=Array.from(pos)
 }
 {
   const root=new Group()
   if(kai){sweptHair(root);hoodieDetails(root)}else {blouseDetails(root);sweptHair(root,true)}
   root.updateMatrixWorld(true)
   root.traverse(obj=>{
    if(!(obj instanceof Mesh))return
    const geo=obj.geometry.clone().applyMatrix4(obj.matrixWorld)
    data.accessories.push({hair:obj.name==='Kai sweep'||obj.name==='Mira waves',color:obj.material.color.toArray(),
      vertices:Array.from(geo.attributes.position.array),triangles:Array.from(geo.index!.array),
      colors:geo.attributes.color?Array.from(geo.attributes.color.array):null})
   })
 }
 writeFileSync('../art/characters/'+(kai?'Kai':'Mira')+'.json',JSON.stringify(data))
}