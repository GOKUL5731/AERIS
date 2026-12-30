let silent=false,watchdog,blocked=false
function retryWelcome(e){
 if(!blocked||!active()||muted||!e.isTrusted)return
 if(e.target.closest?.('input,textarea,select,button,a,[role=button],[contenteditable]')&&e.key!=='Tab')return
 blocked=false;silent=false;playAt(current,state==='follow',false,true)
}
for(const event of ['pointerup','click','keydown'])document.addEventListener(event,retryWelcome,true)
function playAt(index=0,follow=false,resume=false,retrying=false){
 clearTimeout(advance);clearTimeout(settle);clearTimeout(watchdog);stopSpeech();cancelMove()
 if(!body.hidden)expand(false)
 const token=++pending
 guide.classList.remove('mini');tray.hidden=false
 state=follow?'follow':'auto'
 current=index
 hideCue();compactTour();phrases=splitCaption(stops[index])
 describe(index,!retrying&&!follow&&!reduce.matches)
 function fallback(){
  if(token!==pending||!active())return
  clearTimeout(watchdog);audio.pause();silent=true;hideCue();ui();tourControls(guide.classList.contains('tourControls'))
  if(!follow)advance=setTimeout(()=>{if(token===pending&&active())finished()},Math.max(8000,stops[index].text.split(/\s+/).length*405))
 }
 if(silent||muted){fallback();return}
 audio.muted=false
 if(!resume||audio.ended||audio.error||audio.src!==clip(index))audio.src=clip(index)
 ui()
 watchdog=setTimeout(fallback,7000)
 audio.play().then(()=>{
  if(token!==pending||silent)return
  orbRetry=false
  clearTimeout(watchdog)
  watchdog=setTimeout(fallback,40000)
 }).catch(err=>{
  if(token===pending&&err.name==='NotAllowedError')blocked=true
  fallback()
 })
}
function finished(){
 hideCue();compactTour()
 clearTimeout(watchdog)
 if(!active())return
 phase='idle'
 if(state==='follow'){if(one('dialog[open]')){dismissTour();return}title.textContent='Following your scroll';return}
 if(current===stops.length-1){halt('done');title.textContent='Tour complete';note.textContent='Thanks for visiting. Ask me about Gokul’s work.';return}
 advance=setTimeout(()=>{if(state==='auto')playAt(current+1)},520)
}
audio.onended=()=>{if(!silent)finished()}
$('resumeTour').onclick=()=>playAt(current)
toggle.onclick=()=>{
 if(active()){pauseTour();return}
 if(state==='paused'){
  if(blocked){blocked=false;silent=false}
  playAt(current,!!one('dialog[open]'),true)
 }
 else playAt(0)
}
$('tourMute').onclick=()=>{
 if(silent||muted){
  silent=false;muted=false;playAt(current,state==='follow'||!!one('dialog[open]'))
 }else{muted=true;audio.muted=true;hideCue();compactTour();ui()}
}

