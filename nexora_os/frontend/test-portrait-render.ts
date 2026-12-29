import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'
import {Group,HemisphereLight,DirectionalLight,OrthographicCamera,Scene,WebGLRenderer} from 'three'
import {mountPortrait} from './src/components/miraFace'
import {mountHuman} from './src/components/humanPortrait'
import {mountKai} from './src/components/kaiPortrait'
import {speechMotion} from './src/hooks/speechMotion'

async function check(human=false){
 const renderer=new WebGLRenderer({antialias:true,preserveDrawingBuffer:true})
 renderer.setSize(400,400)
 renderer.setClearColor(0x242938)
 document.body.appendChild(renderer.domElement)
 const camera=new OrthographicCamera(-.16,.16,.16,-.16,.01,4)
 camera.position.set(0,1.449,1)
 const scene=new Scene()
 const light=new DirectionalLight(0xfff4ed,1.9)
 light.position.set(3,4,5)
 scene.add(light,new HemisphereLight(0xffffff,0xa1aaba,1.43))
 const loader=new GLTFLoader()
 const report=[]
 for(const name of ['Mira','Kai']){
   const head=new Group()
   scene.add(head)
   const glb=await loader.loadAsync('/'+name+'.glb')
   const pose=human?mountHuman(head,glb.scene):name==='Mira'?mountPortrait(head,glb.scene):mountKai(head,glb.scene,glb.animations[0])
   const audio=await (await fetch('/'+name+'.wav')).arrayBuffer()
   const ctx=new OfflineAudioContext(1,1,24000)
   const decoded=await ctx.decodeAudioData(audio)
   const sample=speechMotion(decoded.getChannelData(0),decoded.sampleRate)
   let peak=0
   for(let at=0;at<decoded.duration;at+=.01)if(sample(at).jaw>sample(peak).jaw)peak=at
   for(const [state,time] of [['quiet',decoded.duration],['talk',peak],['reset',decoded.duration],['angle',decoded.duration],['blink',decoded.duration]] as const){
     const {jaw,round}=sample(time)
     head.rotation.y=state==="angle"?.62:0
     pose(state==="blink"?1:0,0,0,jaw,0,false,false,0,0,round)
     renderer.render(scene,camera)
     const image=renderer.domElement.toDataURL()
     report.push({name,state,image,jaw,round})
   }
   scene.remove(head)
 }
 return report
}
Object.assign(window,{check})
