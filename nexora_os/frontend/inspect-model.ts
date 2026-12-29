import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'
import {MeshoptDecoder} from 'three/examples/jsm/libs/meshopt_decoder.module.js'
import {WebGLRenderer,Scene,Box3,Vector3,OrthographicCamera, HemisphereLight, DirectionalLight} from 'three'
const renderer=new WebGLRenderer({antialias:true})
renderer.setSize(570,570)
renderer.setClearColor(0x26303c)
document.body.appendChild(renderer.domElement)
const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
loader.load('/model.glb',({scene:model})=>{
 const scene=new Scene()
 scene.add(model,new HemisphereLight(0xffffff,0xe5e2f5,2))
 const light=new DirectionalLight(0xffffff,2)
 light.position.set(2,3,4)
 scene.add(light)
 const box=new Box3().setFromObject(model)
 const size=box.getSize(new Vector3())
 model.position.sub(box.getCenter(new Vector3()))
 const r=Math.max(size.x,size.y,size.z)*.55
 const camera=new OrthographicCamera(-r,r,r,-r,.001,r*12)
 camera.position.z=r*5
 renderer.render(scene,camera)
 document.title='Ready'
},undefined,e=>console.error(e))