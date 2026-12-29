import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'
import {VRMLoaderPlugin} from '@pixiv/three-vrm'
import {Quaternion,Vector3,Scene,WebGLRenderer,OrthographicCamera,DirectionalLight,HemisphereLight} from 'three'
async function preview(){
 const renderer=new WebGLRenderer({antialias:true,preserveDrawingBuffer:true})
 renderer.setSize(960,720)
 renderer.setClearColor(0x343847)
 const camera=new OrthographicCamera(-.62,.62,.465,-.465,.01,10)
 camera.position.set(0,1.31,4)
 const scene=new Scene()
 const light=new DirectionalLight(0xfff4ed,1.9)
 light.position.set(3,4,5)
 scene.add(light,new HemisphereLight(0xffffff,0xa1aaba,1.43))
 const loader=new GLTFLoader().register(p=>new VRMLoaderPlugin(p))
 for(const name of ['Mira','Kai']){
   const asset=await loader.loadAsync('/'+name)
   const vrm=asset.userData.vrm
   const root=asset.scene
   scene.add(root)
   root.position.x=vrm?-.30:.3
   if(!vrm)root.position.y=-.22
   for(const dir of ['left','right']){
     const side=dir==='left'?'Left':'Right'
     const arm=vrm?vrm.humanoid.getNormalizedBoneNode(dir+'UpperArm'):root.getObjectByName(side+'Arm')
     if(vrm)arm.rotation.z+=(dir==='left'?-1:1)*1.38
     else{
       const axis=root.getObjectByName(side+'ForeArm')!.getWorldPosition(new Vector3()).sub(arm!.getWorldPosition(new Vector3())).normalize()
       const q=new Quaternion().setFromUnitVectors(axis,new Vector3(dir==='left'?.16:-.16,-1,.02).normalize())
       arm!.quaternion.copy(arm!.parent!.getWorldQuaternion(new Quaternion()).invert().multiply(q).multiply(arm!.getWorldQuaternion(new Quaternion())))
     }
   }
   vrm?.update(0)
 }
 renderer.render(scene,camera)
 return renderer.domElement.toDataURL()
}
Object.assign(window,{preview})
