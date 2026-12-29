// Dedicated worker. Only coarse labels leave this worker.
import {FaceLandmarker,GestureRecognizer,FilesetResolver} from '@mediapipe/tasks-vision'

const labels={Open_Palm:'open palm',Closed_Fist:'closed fist',Victory:'peace sign',
  Thumb_Up:'thumbs up',Thumb_Down:'thumbs down',Pointing_Up:'pointing up',ILoveYou:'I love you sign'}
let face,hand
async function setup(){
  const base=location.origin+'/assets/call'
  const files=await FilesetResolver.forVisionTasks(base)
  const options=name=>({baseOptions:{modelAssetPath:base+'/'+name+'.task'},runningMode:'VIDEO'})
  face=await FaceLandmarker.createFromOptions(files,{...options('face_landmarker'),numFaces:2,outputFaceBlendshapes:true})
  hand=await GestureRecognizer.createFromOptions(files,options('gesture_recognizer'))
  postMessage({ready:true})
}
function sample(bitmap,time){
  const result=face.detectForVideo(bitmap,time)
  const count=result.faceLandmarks.length
  let position='',smile=false
  if(count===1){
    const nose=result.faceLandmarks[0][1]
    position=nose.x<.32?'right':nose.x>.68?'left':nose.y<.25?'top':nose.y>.75?'bottom':'center'
    const scores=result.faceBlendshapes[0]?.categories||[]
    smile=scores.filter(x=>x.categoryName.startsWith('mouthSmile')&&x.score>.55).length===2
  }
  const candidate=hand.recognizeForVideo(bitmap,time).gestures[0]?.[0]
  const gesture=candidate?.score>=.65?labels[candidate.categoryName]||'':''
  postMessage({count,position,smile,gesture})
}
onmessage=({data})=>{
  try{sample(data.bitmap,data.time)}
  catch{postMessage({error:true})}
  finally{data.bitmap.close()}
}
setup().catch(()=>postMessage({error:true}))
