import {useEffect,useRef,useState} from 'react'

export type Gaze={x:number,y:number,pose:string,tilt:number,expression:string}|null
type Hand={x:number,y:number,gesture:string}
type Observation={face:Gaze,hands:Hand[],count:number,vector?:number[]}
export const gestures:Record<string,string>={Victory:'Walk',Closed_Fist:'Sit',Thumb_Up:'Stand',Open_Palm:'Quiet',Pointing_Up:'Pointing',Thumb_Down:'Thumb down',ILoveYou:'I love you'}


export function useLiveCamera(){
  const [enabled,changeEnabled]=useState(false)
  const [attempt,setAttempt]=useState(0)
  const [fault,setFault]=useState('')
  const [ready,setReady]=useState(false)
  function setEnabled(value:boolean){
    setFault('')
    changeEnabled(value)
  }
  const [present,setPresent]=useState(false)
  const [observation,setObservation]=useState<Observation>({face:null,hands:[],count:0})
  const [identity,setIdentity]=useState('')
  const [gesture,setGesture]=useState({value:'',id:0})
  const profile=useRef<number[]|null>(null)
  const enroll=useRef(false)
  function forget(){
    enroll.current=false
    profile.current=null
    setIdentity('')
  }
  function remember(){
    if(identity){forget();return}
    enroll.current=true
    setIdentity('Look forward')
  }
  const gaze=useRef<Gaze>(null)
  const preview=useRef<HTMLVideoElement>(null)
  useEffect(()=>{
    if(!enabled){setAttempt(0);return}
    if(document.hidden){setEnabled(false);return}
    const video=preview.current!
    const controller=new AbortController()
    const canvas=document.createElement('canvas')
    canvas.width=320
    canvas.height=240
    const context=canvas.getContext('2d',{willReadFrequently:true})!
    let stream:MediaStream|undefined,timer=0,hits=0,misses=0
    let candidate='',streak=0,fired=false,release=0,frame=0
    const stop=()=>{setEnabled(false);setPresent(false);gaze.current=null}
    const visibility=()=>{if(document.hidden)stop()}
    let timeout=0,lastFrame=-1,lastChange=performance.now()
    function close(){
      controller.abort()
      clearTimeout(timer)
      clearTimeout(timeout)
      stream?.getTracks().forEach(t=>{t.onended=null;t.stop()})
      video.srcObject=null
      forget()
      setReady(false)
      setObservation({face:null,hands:[],count:0})
      setGesture({value:'',id:0})
      gaze.current=null
      setPresent(false)
    }
    const failed=(error?:unknown)=>{
      if(controller.signal.aborted)return
      close()
      const name=error instanceof DOMException?error.name:''
      const denied=name==='NotAllowedError'||name==='SecurityError'
      const reason=denied?'Camera permission denied.':name==='NotFoundError'?'Camera disconnected.':
        name==='NotReadableError'?'Camera busy.':stream?'Camera feed or detector stopped.':'Camera unavailable.'
      if(!denied&&attempt<3&&!document.hidden){
        const delay=[2,6,15][attempt]
        setFault(reason+' Retrying in '+delay+'s.')
        timer=window.setTimeout(()=>{if(!document.hidden)setAttempt(attempt+1)},delay*1000)
      }else{
        setFault(reason+' Check access and try again.')
        changeEnabled(false)
      }
    }
    setFault('')
    async function sample(){
      if(controller.signal.aborted)return
      try{
        if(video.readyState>=2&&video.currentTime!==lastFrame){
          lastFrame=video.currentTime
          lastChange=performance.now()
          context.drawImage(video,0,0,320,240)
          const rgba=context.getImageData(0,0,320,240).data
          const rgb=new Uint8Array(320*240*3)
          for(let i=0,j=0;i<rgba.length;i+=4){
            rgb[j++]=rgba[i];rgb[j++]=rgba[i+1];rgb[j++]=rgba[i+2]
          }
          const match=enroll.current||!!profile.current&&++frame%4===0
          timeout=window.setTimeout(failed,15000)
          const response=await fetch('/api/presence/signals?match='+match,{method:'POST',headers:{'X-Aeris':'live'},body:rgb,signal:controller.signal})
          if(!response.ok)throw Error()
          const {face,hands,count,vector}:Observation=await response.json()
          if(controller.signal.aborted)return
          clearTimeout(timeout)
          setReady(true)
          setObservation({face,hands,count})
          if(enroll.current&&vector&&face?.pose==='Forward'&&count===1){
            profile.current=vector
            enroll.current=false
            setIdentity('Me · session')
          }else if(profile.current){
            if(count!==1)setIdentity('No match')
            else if(match){
              const ref=profile.current
              const score=vector?.reduce((v,x,i)=>v+x*ref[i],0)||0
              setIdentity(score>.52?'Possible match':'No match')
            }
          }
          const current=hands.length===1&&count===1?hands[0].gesture:'None'
          if(current==='None'){
            if(++release>=3)fired=false
            streak=0
          }else{
            release=0
            if(candidate===current)streak++
            else{candidate=current;streak=1}
            if(streak>=5&&!fired){
              fired=true
              setGesture(old=>({value:current,id:old.id+1}))
            }
          }
          if(face){
            gaze.current=face
            misses=0
            if(++hits>=3)setPresent(true)
          }else{
            hits=0
            if(++misses>=5){setPresent(false);gaze.current=null}
          }
        }else if(performance.now()-lastChange>6000){failed();return}
        timer=window.setTimeout(sample,135)
      }catch{failed()}
    }
    async function start(){
      try{
        const source=await navigator.mediaDevices.getUserMedia({video:{width:640,height:480,facingMode:'user'},audio:false})
        if(controller.signal.aborted){source.getTracks().forEach(t=>t.stop());return}
        stream=source
        source.getVideoTracks()[0].onended=()=>failed()
        video.srcObject=source
        timeout=window.setTimeout(failed,10000)
        await video.play()
        if(controller.signal.aborted)return
        clearTimeout(timeout)
        lastChange=performance.now()
        void sample()
      }catch(error){failed(error)}
    }
    document.addEventListener('visibilitychange',visibility)
    void start()
    return ()=>{
      close()
      document.removeEventListener('visibilitychange',visibility)
    }
  },[enabled,attempt])
  return {enabled,setEnabled,ready,fault,preview,present,gaze,observation,gesture,identity,remember}
}

export function cameraQuestion(text:string,live=false,followUp=false){
  const q=text.trim().toLowerCase().replace(/^(?:(?:hey )?(?:kai|kia|mira|aeris|g|மீரா|காய்)[, ]+)?(?:please )?/,'').replace(/[.!?]+$/,'').replace(/\s+/g,' ')
  if(/^(?:(?:can|could|do|are) (?:you|u) (?:see|seeing) (?:me|my face)|am i (?:visible|in (?:the )?frame|centered)|how many faces (?:are there|can you see)|(?:naan|naa|en face|enna) (?:unakku )?(?:theriyutha|theriyudha|theriyudhaa|teriyudha)|நான் தெரியுதா)(?: (?:right )?now)?$/.test(q))return 'face'
  if(/^(?:what (?:am i holding|am i showing you|is in my hand)(?: (?:right now|up|to the camera))?|what's in my hand|en kai la enna irukku|enna pudichiruken)$/.test(q))return 'holding'
  if(/^what colou?r is (?:the (?:object|thing) (?:i'm|i am) holding|this object in my hand|the object in my hand)$/.test(q))return 'color'
  if(/^(?:read (?:the )?(?:text|writing|sign|label|document) (?:i'm holding|i am holding|in front of (?:my |the )?camera|on camera)|what does (?:the |this )?(?:sign|label) (?:i'm|i am) holding say)$/.test(q))return 'text'
  if(/^(?:what (?:can |do )?you see (?:through|on|in|with) (?:my |the |your )?(?:webcam|camera)|describe (?:my surroundings|the camera view|what you see (?:through|on) (?:my |the )?camera)|what(?: is|'s) (?:in front of (?:my |the )?(?:webcam|camera)|behind me))(?: (?:right )?now)?$/.test(q))return 'scene'
  if(/^am i smiling(?: now)?$/.test(q))return 'smile'
  if(/^(?:what (?:hand )?gesture am i (?:making|showing)|can you see my hands?|what sign am i making)$/.test(q))return 'hand'
  if(live&&/^(?:what (?:do|can) you see|describe what you see|enna theriyu(?:thu|dhu)|என்ன தெரியுது)(?: (?:right )?now)?$/.test(q))return 'scene'
  if(live&&text.trim().length<=320&&!/\b(?:screen|desktop|window|browser|video|file|website|password|pin|otp|token)\b/.test(q)){
    const question=/^(?:what|which|where|how many|is|are|does|do you see|can you (?:see|tell|count)|count|describe|என்ன|எத்தனை|enna|ethanai)\s/.test(q)
    const visible=/\b(?:webcam|camera|frame|behind me|next to me|beside me|my (?:hands?|left|right|shirt|desk|room)|i(?:'m| am) (?:wearing|showing|holding)|visible|in front of me)\b/.test(q)
    const continuation=followUp&&/^(?:what colou?r (?:is|are)|how many (?:are there|can you see|do you see)|where (?:is|are) (?:it|they)|is it|are they|which (?:side|one)|can you see)\b/.test(q)
    if(question&&(visible||continuation))return 'question'
  }
  return ''
}

export async function checkCamera(intent:string,preview:HTMLVideoElement|null,signal:AbortSignal,question=''){
  const video=preview||document.createElement('video')
  const controller=new AbortController()
  const cancel=()=>controller.abort()
  let stream:MediaStream|undefined
  const close=()=>stream?.getTracks().forEach(t=>t.stop())
  const visual=['holding','color','scene','text','question'].includes(intent)
  const timeout=window.setTimeout(cancel,visual?50000:15000)
  signal.addEventListener('abort',cancel)
  document.addEventListener('visibilitychange',cancel)
  const aborted=new Promise<never>((_,reject)=>controller.signal.addEventListener('abort',()=>{
    close()
    reject(new DOMException('Camera stopped','AbortError'))
  }))
  try{
    if(document.hidden||signal.aborted)return 'Bring Aeris to the front to check the camera.'
    if(!preview){
      if(!navigator.mediaDevices?.getUserMedia)return 'Camera access is unavailable in this window. Open Aeris on Windows.'
      video.muted=true
      video.playsInline=true
      const opening=navigator.mediaDevices.getUserMedia({video:{facingMode:'user',width:640,height:480},audio:false})
      opening.then(source=>{if(controller.signal.aborted)source.getTracks().forEach(t=>t.stop())},()=>{})
      stream=await Promise.race([opening,aborted])
      video.srcObject=stream
      await Promise.race([video.play(),aborted])
    }
    if(video.readyState<2||!(video.srcObject as MediaStream)?.active)return 'The camera isn’t ready yet. Please try again.'
    const canvas=document.createElement('canvas')
    if(visual){
      canvas.width=640;canvas.height=480
      const ctx=canvas.getContext('2d')!
      const scale=Math.min(640/video.videoWidth,480/video.videoHeight)
      const w=video.videoWidth*scale,h=video.videoHeight*scale
      ctx.drawImage(video,(640-w)/2,(480-h)/2,w,h)
      close()
      const pixels=ctx.getImageData(0,0,640,480).data
      const rgb=new Uint8Array(640*480*3)
      for(let i=0,j=0;i<pixels.length;i+=4){
        rgb[j++]=pixels[i];rgb[j++]=pixels[i+1];rgb[j++]=pixels[i+2]
      }
      if(controller.signal.aborted||document.hidden)return 'Camera check cancelled.'
      const body=intent==='question'?new Blob([rgb,question.trim()]):rgb
      const response=await fetch('/api/presence/scene?task='+intent,{method:'POST',headers:{'X-Aeris':'live'},body,signal:controller.signal})
      if(!response.ok)return response.status===429?'Local vision is busy. Try again shortly.':'I couldn’t analyze the frame with the local vision model.'
      const {reply}=await response.json()
      return reply as string
    }
    canvas.width=320;canvas.height=240
    const ctx=canvas.getContext('2d',{willReadFrequently:true})!
    const rgb=new Uint8Array(320*240*3)
    for(let attempt=0;attempt<3;attempt++){
      if(attempt)await Promise.race([new Promise(resolve=>setTimeout(resolve,180)),aborted])
      ctx.drawImage(video,0,0,320,240)
      const rgba=ctx.getImageData(0,0,320,240).data
      for(let i=0,j=0;i<rgba.length;i+=4){
        rgb[j++]=rgba[i];rgb[j++]=rgba[i+1];rgb[j++]=rgba[i+2]
      }
      const response=await fetch('/api/presence/signals?match=false',{method:'POST',headers:{'X-Aeris':'live'},body:rgb,signal:controller.signal})
      if(!response.ok)return 'The local camera check failed. Check that Aeris is running and camera detection is available.'
      const {count,face,hands}:Observation=await response.json()
      if(intent==='hand'){
        if(!hands.length)continue
        const sign=hands.find(h=>h.gesture&&h.gesture!=='None')
        return sign?'I see a hand gesture — '+sign.gesture.replaceAll('_',' ')+'.':'I see a hand, but the gesture is unclear.'
      }
      if(count>1)return 'I see at least two faces in the frame.'
      if(!face||count!==1)continue
      if(intent==='smile')return face.expression==='Smile'?'I see a smile.':'I don’t see a clear smile right now.'
      return Math.abs(face.x)<.33?'I see one face near the center of the frame.':'I see one face near the '+(face.x<0?'left':'right')+' of the mirrored preview.'
    }
    return intent==='hand'?'I don’t see a hand in the frame.':'I checked the camera but couldn’t detect a face. Try facing the camera in better light.'
  }catch(err){
    const name=err instanceof DOMException?err.name:''
    if(name==='NotAllowedError')return 'Camera access was denied. Allow camera access for Aeris in Windows camera privacy settings and try again.'
    if(name==='NotFoundError')return 'I couldn’t find a camera. Connect or enable one and try again.'
    if(name==='NotReadableError')return 'The camera may be in use. Close other camera apps and try again.'
    return 'I couldn’t get a current camera reading. Keep Aeris visible and try again.'
  }finally{
    clearTimeout(timeout)
    signal.removeEventListener('abort',cancel)
    document.removeEventListener('visibilitychange',cancel)
    close()
    if(!preview)video.srcObject=null
  }
}
