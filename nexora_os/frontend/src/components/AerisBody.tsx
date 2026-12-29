import React, {Suspense, useRef, useMemo, useEffect} from 'react'
import {Canvas, useFrame, useThree, useLoader} from '@react-three/fiber'
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js'
import {VRM, VRMLoaderPlugin, VRMHumanBoneName} from '@pixiv/three-vrm'
import {clone} from 'three/examples/jsm/utils/SkeletonUtils.js'
import {Group, Object3D, Quaternion} from 'three'
import type {Gaze} from '../hooks/useLiveCamera'
import {Mesh, Vector3} from 'three'

export type Mood = 'warm'|'bright'|'calm'|'focused'
export type Motion='stand'|'walk'|'run'|'sit'|'draw'
type State = {activity?:string,motion:Motion, direction:number, gaze:React.MutableRefObject<Gaze>, man:boolean, phase:string, mood:Mood, level:React.MutableRefObject<number>, rounding?:React.MutableRefObject<number>, full:boolean}

// Preserve each rig's bind orientation. The two avatars have different local bone axes.
function joint(find:(name:string)=>Object3D,name:string,child:string){
  const bone=find(name)
  const end=find(child)
  const base=bone.getWorldQuaternion(new Quaternion())
  const axis=end.getWorldPosition(new Vector3()).sub(bone.getWorldPosition(new Vector3())).normalize()
  const aim=new Vector3(), q=new Quaternion(), parent=new Quaternion()
  return (x:number,y:number,z:number)=>{
    aim.set(x,y,z).normalize()
    q.setFromUnitVectors(axis,aim).multiply(base)
    bone.parent!.getWorldQuaternion(parent)
    bone.quaternion.copy(parent.invert().multiply(q))
  }
}

function Person({activity='',gaze,phase,mood,level,rounding,full,man,motion,direction}:State){
  const group=useRef<Group>(null!)
  const chair=useRef<Group>(null!)
  const pose=useRef({sit:0,walk:0,phase:0})

  const model=useLoader(GLTFLoader,man?'/aeris-man.glb':'/aeris-mira.vrm?original=1',
    loader=>loader.register(parser=>new VRMLoaderPlugin(parser)))
  const vrm=model.userData.vrm as VRM|undefined
  const scene=useMemo(()=>vrm?.scene??clone(model.scene),[model,vrm])
  const rig=useMemo(()=>{
    vrm?.humanoid.resetNormalizedPose()
    function find(id:string):Object3D{
      if(!vrm){
        const bone=id.replace(/(Left|Right)(Index|Middle|Ring|Little)(Proximal|Intermediate|Distal)/,
          (_,side,digit,part)=>side+'Hand'+(digit==='Little'?'Pinky':digit)+
            (['Proximal','Intermediate','Distal'].indexOf(part)+1))
        return scene.getObjectByName(bone)!
      }
      const names:Record<string,string>={Head:'head',Spine2:'upperChest',UpLeg:'UpperLeg',
        Leg:'LowerLeg',ToeBase:'Toes',Arm:'UpperArm',ForeArm:'LowerArm'}
      const prefix=id.startsWith('Left')?'Left':id.startsWith('Right')?'Right':''
      const part=id.slice(prefix.length)
      return vrm.humanoid.getNormalizedBoneNode((prefix.toLowerCase()+(names[part]||part)) as VRMHumanBoneName)!
    }
    const head=find('Head')
    const spine=find('Spine2')
    scene.updateMatrixWorld(true)
    const limbs=['Left','Right'].map(side=>({
      sign:Math.sign(find(side+'Arm').getWorldPosition(new Vector3()).x)||1,
      thigh:joint(find,side+'UpLeg',side+'Leg'),
      shin:joint(find,side+'Leg',side+'Foot'),
      foot:joint(find,side+'Foot',side+'ToeBase'),
      arm:joint(find,side+'Arm',side+'ForeArm'),
      wrist:find(side+'Hand'),
      fingers:['Index','Middle','Ring','Little'].map(digit=>
        ['Proximal','Intermediate','Distal'].map(part=>find(side+digit+part))),
      upper:new Vector3(),lower:new Vector3(),
      elbow:joint(find,side+'ForeArm',side+'Hand')
    }))
    const outfit=man?'rpm-original':'vrm-original'
    const facial:Mesh[]=[]
    if(man)scene.traverse(node=>{
      if(node instanceof Mesh && node.morphTargetInfluences)facial.push(node)
    })
    const eyes=man?[find('LeftEye'),find('RightEye')].map(bone=>({bone,y:bone.rotation.y})):[]
    return {facial,eyes,head,spine,limbs,outfit,height:head.getWorldPosition(new Vector3()).y,
      neckRest:head.rotation.clone(),chest:spine.rotation.clone()}
  },[scene,vrm,man])
  const pen=useRef({x:0,y:0})
  const frames=useRef(0)
  useFrame(({clock,camera,pointer,gl},dt)=>{
    if(++frames.current===3 && !gl.getContext().isContextLost() && gl.info.render.calls>0)
      gl.domElement.dataset.character=man?'Kai':'Mira'
    const t=clock.elapsedTime, ease=1-Math.exp(-dt*6)
    const {head,limbs,spine,height:h,neckRest,chest}=rig
    camera.rotation.set(0,0,0)
    camera.position.y+=((full?h*(.55-.059*pose.current.sit):h*(.90))-camera.position.y)*ease
    camera.position.z+=((full?h*(2.08+.09*pose.current.sit):h*(.94))-camera.position.z)*ease
    const speaking=phase==='Speaking'
    const aim=gaze.current||(window as Window & {aerisCursor?:{x:number,y:number}}).aerisCursor||pointer
    const action=activity||phase
    const data=gl.domElement.dataset
    if(data.activity!==action)data.activity=action
    if(data.motion!==motion)data.motion=motion
    if(data.outfit!==rig.outfit)data.outfit=rig.outfit
    const working=['learning','research','comparison','planning','model','memory','Thinking'].includes(action)
    const happy=action==='success'||action==='celebrate'
    const nodding=happy||action==='nod'
    const pointing=action==='point left'?-1:action==='point right'?1:0
    const cue=gaze.current
    const yawCue=cue?.pose==='Left'?-.19:cue?.pose==='Right'?.19:0
    const nod=cue?.pose==='Up'?-.14:cue?.pose==='Down'?.14:0
    const smile=cue?.expression==='Smile'

    head.rotation.x+=(neckRest.x+(full?.175:0)+nod-aim.y*.22+.024*Math.sin(t*2)+(working?.14:nodding?.19*Math.sin(t*7):0)+(speaking?.034*Math.sin(t*5):0)-head.rotation.x)*ease
    head.rotation.y+=(neckRest.y+yawCue+(pointing?pointing*.61:action==='error'?.29*Math.sin(t*6):aim.x*.47)+.042*Math.sin(t*.86)-head.rotation.y)*ease
    head.rotation.z+=(neckRest.z+(cue?Math.max(-.32,Math.min(.32,cue.tilt)):0)+(phase==='Listening'||action==='waiting'?.14:0)+.023*Math.sin(t*1.4)-head.rotation.z)*ease
    spine.rotation.x=chest.x+.013*Math.sin(t*1.9)
    spine.rotation.y=chest.y+.042*Math.sin(t*.8)
    const state=pose.current
    state.sit+=((motion==='sit'?1:0)-state.sit)*ease
    state.walk+=((motion==='walk'||motion==='run'?1:0)-state.walk)*ease
    state.phase+=Math.min(.08,dt)*(motion==='run'?9:5.5)
    const {sit,walk,phase:cycle}=state
    // Compute limb directions in character space before turning the entire rig.
    const yaw=group.current.rotation.y
    group.current.rotation.y=0
    group.current.position.y=-sit*(man?.33:.27)-walk*(.035+.023*Math.cos(cycle*2))
    for(const leg of limbs){
      const s=leg.sign, swing=s*Math.cos(cycle)*walk
      const waving=action==='celebrate'||(s<0&&(action==='wave'||action==='success'))
      // Relax the knuckles at rest and open the hand toward the viewer to wave.
      leg.wrist.rotation.x+=((waving?-1.36:0)-leg.wrist.rotation.x)*ease
      leg.fingers.forEach((bones,digit)=>{
        const curl=waving||pointing===s&&digit===0?.025:
          motion==='run'||pointing===s?.84:.15+.04*digit
        bones.forEach((bone,joint)=>{
          if(!bone)return
          const v=-s*curl*(joint===1?1.18:joint===0?.63:.73)
          bone.rotation.z+=(v-bone.rotation.z)*ease
          if(joint===0)bone.rotation.y+=(s*(digit-1.5)*(waving?.13:.018)-bone.rotation.y)*ease
        })
      })
      const flex=Math.max(0,s*Math.sin(cycle))*walk
      const hip=(motion==='run'?.59:.36)*(swing+flex)+sit*1.25
      const knee=hip-(motion==='run'?1.21:.77)*flex-.075*walk-sit*1.25
      leg.thigh(s*.065,-Math.cos(hip),Math.sin(hip))
      leg.shin(0,-Math.cos(knee),Math.sin(knee))
      leg.foot(0,-.47-flex*.5,1)
      const talk=speaking&&s<0?.45+.16*Math.sin(4*t):0
      if(motion==='draw' && s<0){
        const [px,py]=(window as Window & {aerisPen?:number[]}).aerisPen??[0,0]
        const tip=pen.current
        tip.x+=(px-tip.x)*ease
        tip.y+=(py-tip.y)*ease
        leg.arm(-.65+.3*tip.x,-.32+.36*tip.y,.62)
        leg.elbow(-.42+.74*tip.x,.24+.63*tip.y,.81)
        continue
      }
      let ax=s*(.36-.15*sit), ay=-1, az=-.34*swing-.015+talk*.3
      let ex=-s*(.015+sit*.50), ey=-1+sit*.68+talk, ez=.18-.31*swing+sit*.84+talk
      if(motion==='run'){
        az=-.7*swing; ey=-.1-.6*swing; ez=.85
      }else if(waving){
        ax=s*.83; ay=action==='celebrate'?.48:-.21; az=.23
        ex=s*(.07+.45*Math.sin(t*10)); ey=1; ez=.16
      }else if(pointing===s){
        ax=s; ay=-.23; az=.25; ex=s; ey=.29; ez=.2
      }else if(working&&s<0){
        ax=s*.21; az=man?.45:.79; ex=-s*(man?.45:.52); ey=.95; ez=man?-.42:-.15
      }else if(action==='waiting'||action==='permission'||action==='error'){
        ax=s*.43; ex=s*.45; ey=.3; ez=1
      }else if(['execution','document','saving','verification','Editing video'].includes(action)){
        az=.59; ex=-s*.26; ey=.16+.19*Math.sin(t*12+s); ez=.95
      }
      const a=leg.upper,b=leg.lower,k=1-Math.exp(-dt*12)
      a.set(a.x+(ax-a.x)*k,a.y+(ay-a.y)*k,a.z+(az-a.z)*k)
      b.set(b.x+(ex-b.x)*k,b.y+(ey-b.y)*k,b.z+(ez-b.z)*k)
      leg.arm(a.x,a.y,a.z)
      leg.elbow(b.x,b.y,b.z)
    }
    group.current.rotation.y=yaw+(direction*walk*1.24+sit*(phase==='Watching'?-1.12:-.96)-yaw)*ease
    chair.current.scale.setScalar(Math.max(.0001,sit))
    chair.current.visible=sit>.02
    const round=speaking?(rounding?.current??0):0
    const expression=vrm?.expressionManager
    expression?.setValue('blink',Math.max(0,1-Math.abs(t%3.8-.2)*10))
    expression?.setValue('happy',happy||smile||mood==='bright'?.52:mood==='warm'?.19:0)
    expression?.setValue('sad',action==='error'?.46:0)
    expression?.setValue('relaxed',mood==='calm'?.22:0)
    expression?.setValue('aa',speaking?level.current*.85:0)
    expression?.setValue('oh',round*.5)
    // The eyes lead the head, with smaller movements during conversation.
    if(vrm?.lookAt){
      const track=1-Math.exp(-dt*13)
      vrm.lookAt.yaw+=((pointing?pointing*47:aim.x*34)+3*Math.sin(.91*t)-vrm.lookAt.yaw)*track
      vrm.lookAt.pitch+=(-aim.y*25+(working?15:0)-vrm.lookAt.pitch)*track
    }
    for(const eye of rig.eyes)eye.bone.rotation.y+=(eye.y+aim.x*.18-eye.bone.rotation.y)*ease
    for(const mesh of rig.facial){
      const set=(key:string,value:number)=>{
        const i=mesh.morphTargetDictionary?.[key]
        if(i!==undefined)mesh.morphTargetInfluences![i]=Math.max(0,Math.min(1,value))
      }
      set('eyesClosed',Math.max(0,1-Math.abs(t%3.8-.2)*10))
      set('mouthSmile',happy||smile?.8:mood==='bright'?.46:mood==='warm'?.19:0)
      set('mouthOpen',speaking?level.current*.82+round*.14:0)
      set('eyesLookUp',aim.y*.55)
      set('eyesLookDown',working?.4:-aim.y*.55)
    }
    data.portrait=man?'original-kai':'original-mira'
    vrm?.update(Math.min(dt,.05))
    // Reset long strands after a quick posture change to avoid flinging them upwards.
    if(vrm && Math.abs(sit-(motion==='sit'?1:0))>.015)vrm.springBoneManager?.reset()
  })
  return <>
    <group ref={group}><primitive object={scene} dispose={null}/></group>
    <group ref={chair} visible={false} position={[0,man?.033:0,-.025]}>
      <mesh position={[0,.445,0]}><cylinderGeometry args={[.24,.22,.09,36]}/><meshStandardMaterial color="#305265"/></mesh>
      <mesh position={[0,.405,0]}><cylinderGeometry args={[.22,.22,.017,36]}/><meshBasicMaterial color="#75e6db"/></mesh>
      <mesh position={[0,.212,0]}><cylinderGeometry args={[.042,.05,.40,18]}/><meshStandardMaterial color="#566d79"/></mesh>
      <mesh position={[0,.018,0]}><cylinderGeometry args={[.195,.21,.035,32]}/><meshStandardMaterial color="#244358"/></mesh>
    </group>
  </>
}

// Keep the small movie overlay independent of high-refresh displays.
function MovieFrames(){
  const invalidate=useThree(state=>state.invalidate)
  useEffect(()=>{
    const timer=window.setInterval(()=>{if(!document.hidden) invalidate()},1000/24)
    return ()=>window.clearInterval(timer)
  },[invalidate])
  return null
}

export default class AerisBody extends React.Component<State> {
  state={failed:false}
  static getDerivedStateFromError(){return {failed:true}}
  render(){
    if(this.state.failed) return <p>3D unavailable. Chat is still active.</p>
    const watching=this.props.phase==='Watching'
    return <Canvas frameloop={watching?'demand':'always'} camera={{position:[0,1.15,2.75], fov:36}} gl={{antialias:true,alpha:true}} dpr={watching?1.6:[1.35,2]} fallback={<span>WebGL unavailable</span>}>
      {watching && <MovieFrames/>}
      <hemisphereLight intensity={1.43} groundColor="#a1aaba"/>
      <directionalLight position={[3,4,5]} color="#fff4ed" intensity={1.9}/>
      <directionalLight position={[-3,1,-3]} color="#b5dbff" intensity={1.72}/>
      <Suspense fallback={null}><Person key={String(this.props.man)} {...this.props}/></Suspense>
    </Canvas>
  }
}
