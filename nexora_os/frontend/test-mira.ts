import {strict as assert} from 'node:assert'
import {readFileSync} from 'node:fs'
import {Group,Mesh,Vector3} from 'three'
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'
import {mountPortrait} from './src/components/miraFace'

const bytes=readFileSync('src/assets/mira-face.glb')
const {scene}=await new GLTFLoader().parseAsync(new Uint8Array(bytes).buffer,'')
const head=new Group()
head.position.y=1.37
const set=mountPortrait(head,scene)
const eyes=scene.getObjectByName('Eyes') as Mesh
const mouth=scene.getObjectByName('Expression') as Mesh
function sample(m:Mesh){
  return Array.from({length:m.geometry.attributes.position.count},(_,i)=>m.getVertexPosition(i,new Vector3()))
}
for(const [label,m,params] of [
  ['blink',eyes,[1,0,0,0,0,false,false,0]],
  ['horizontal gaze',eyes,[0,1,0,0,0,false,false,0]],
  ['vertical gaze',eyes,[0,0,1,0,0,false,false,0]],
  ['speech',mouth,[0,0,0,.95,0,false,false,.2]],
  ['joy',mouth,[0,0,0,0,1,false,false,0]],
  ['concern',mouth,[0,0,0,0,0,true,false,0]],
  ['focus',mouth,[0,0,0,0,0,false,true,0]]
] as const){
  set(0,0,0,0,0,false,false,0)
  const base=sample(m)
  set(...params as Parameters<typeof set>)
  const displacement=sample(m).map((v,i)=>v.distanceTo(base[i]))
  assert(displacement.every(d=>Number.isFinite(d)&&d<.04))
  assert(Math.max(...displacement)>.001,label)
  set(0,0,0,0,0,false,false,0)
  assert.deepEqual(sample(m),base)
  console.log(label,displacement.filter(d=>d>.0001).length,'vertices moved and reset')
}
mountPortrait(head,scene)
assert.equal(head.children.length,1)
assert(scene.getWorldPosition(new Vector3()).length()<1e-6)