 let tourSound=true,blocked=false
 function retryWelcome(e){
  if(!blocked||!playing||!tourSound||!e.isTrusted)return
  if(e.composedPath()[0].closest?.('input,textarea,select,button,a,[role=button],[contenteditable]')&&e.key!=='Tab')return
  blocked=false;tour(step,true,false,true)
 }
 for(const event of ['pointerup','click'])document.addEventListener(event,retryWelcome,true)
 document.addEventListener('keydown',retryWelcome)
 const chapters=['intro','ai-assistant','analyticsql','face-recognition','nexora-os','college-mgmt','click2fix','ml-playground']
 const clipKey={'ai-assistant':'aeris'}
 function tour(i,auto=true,resume=false,retrying=false){
  if(resume)blocked=false
  halt();current=null
  if(i>=chapters.length)return visit('contact')
  step=Math.max(0,i);playing=auto
  const key=chapters[step],card=cards.find(c=>c.dataset.modal===key)
  const text=card?title(card)+' · '+card.querySelector('p').textContent:WELCOME_TEXT
  if(!retrying&&!reduced.matches){
   if(card&&!visible().includes(card))one('[data-pf="all"]').click()
   move(card||one('#home'))
  }
  show(text,[
   ...(step?[['Back',()=>tour(step-1,playing)]]:[]),[auto?'Pause':'Resume',()=>auto?pause():tour(step)],
   [step===chapters.length-1?'Finish':'Next →',()=>tour(step+1,playing)],
   ...(card?[['Details',()=>project(card,true)]]:[]),['End tour',menu]])
  if(!auto)return
  ui('#audio').hidden=false
  const id=speakId
  const next=()=>{if(playing&&id===speakId)tour(step+1)}
  const captions=()=>{
   if(!playing||id!==speakId)return
   clearTimeout(advanceTimer);narration.pause()
   ui('#audio').hidden=tourSound
   ui('#audio').textContent='Unmute'
   ui('#audio').setAttribute('aria-pressed','false')
   advanceTimer=setTimeout(next,Math.max(8000,text.split(/\s+/).length*410))
  }
  if(!tourSound||blocked)return captions()
  ui('#audio').textContent='Mute'
  ui('#audio').setAttribute('aria-pressed','true')
  const src='narration-v3/'+(clipKey[key]||key)+(step?'.mp3':'.mp3?v=2')
  if(!resume||narration.ended||narration.error||narration.getAttribute('src')!==src)narration.src=src
  narration.onended=next
  narration.onerror=captions
  advanceTimer=setTimeout(captions,7500)
  narration.play().then(()=>{
   if(id!==speakId||!tourSound)return
   clearTimeout(advanceTimer);advanceTimer=setTimeout(next,40000)
  }).catch(err=>{
   if(id===speakId&&err.name==='NotAllowedError')blocked=true
   captions()
  })
 }

