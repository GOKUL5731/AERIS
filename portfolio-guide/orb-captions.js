// The tour keeps the full transcript for the controls. The compact caption
// follows the media clock, including seeks, pauses and changes in speed.
const orbButton=$('aToggle'),cue=document.createElement('span')
cue.id='aLiveCaption'
cue.hidden=true
cue.setAttribute('aria-live','polite')
cue.setAttribute('aria-atomic','true')
orbButton.append(cue)
const compactStyle=document.createElement('style')
compactStyle.textContent=CSS_TEXT
document.head.append(compactStyle)
let phrases=[],speaking=false,orbRetry=false
const tracks=CAPTION_TRACKS
function splitCaption({key,text}){
 const track=tracks[key]
 return track.map(([start,offset],i)=>({
  start,line:text.slice(offset,track[i+1]?.[1]).trim()
 }))
}
function hideCue(){
 speaking=false;cue.hidden=true;cue.textContent=''
 guide.classList.remove('captioning')
}
function updateCue(){
 if(!speaking||!active()||silent||muted||audio.muted||audio.paused||audio.ended||audio.seeking||!guide.contains(tray)){
  hideCue();return
 }
 const next=phrases.findLast(p=>p.start<=audio.currentTime)
 if(!next)return
 if(cue.textContent!==next.line)cue.textContent=next.line
 cue.hidden=false;guide.classList.add('captioning')
}
audio.addEventListener('playing',()=>{speaking=true;updateCue()})
audio.addEventListener('seeked',()=>{if(!audio.paused&&audio.readyState>=3){speaking=true;updateCue()}})
for(const event of ['pause','waiting','ended','error','seeking','emptied'])audio.addEventListener(event,hideCue)
for(const event of ['timeupdate','volumechange','durationchange'])audio.addEventListener(event,updateCue)
function tourControls(open){
 guide.classList.toggle('tourControls',open)
 orbButton.setAttribute('aria-expanded',String(open))
 const touring=!tray.hidden&&guide.contains(tray)
 orbButton.setAttribute('aria-controls',touring?'tourTray':'aBody')
 const label=!touring?'Open or close AERIS portfolio guide':open?'Minimize tour controls':blocked&&active()?'Play Aeris narration':'Show Aeris tour controls'
 orbButton.setAttribute('aria-label',label)
 orbButton.title=label
}
const normalToggle=orbButton.onclick
orbButton.onclick=()=>{
 if(tray.hidden||!guide.contains(tray))return normalToggle()
 if(blocked&&active()&&!muted&&!orbRetry){
  orbRetry=true
  silent=blocked=false;playAt(current,state==='follow',false,true);return
 }
 tourControls(!guide.classList.contains('tourControls'))
}
guide.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&guide.classList.contains('tourControls')){
  e.stopPropagation();tourControls(false);orbButton.focus({preventScroll:true})
 }
})
document.addEventListener('pointerdown',e=>{
 if(guide.classList.contains('tourControls')&&!guide.contains(e.target))tourControls(false)
},true)
function compactTour(){
 const refocus=tray.contains(document.activeElement)
 tourControls(false)
 if(refocus)orbButton.focus({preventScroll:true})
}
guide.classList.add('orbTour')

