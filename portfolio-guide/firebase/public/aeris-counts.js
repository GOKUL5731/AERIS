/* One count per event per page load. No cookies, visitor IDs, form data or referral URLs. */
;(() => {
 const footer=document.querySelector('footer')
 if(footer){
  const note=document.createElement('small')
  note.textContent='Aeris counts page views, guide use, contact clicks and exits in daily totals for 30 days. No tracking cookies. Enable Do Not Track or Global Privacy Control to opt out.'
  note.style.cssText='display:block;max-width:65ch;padding:16px;margin:auto;line-height:1.6;color:#aaa;font-size:12px'
  footer.append(note)
 }
 if(navigator.doNotTrack==='1'||navigator.globalPrivacyControl||window.top!==window.self)return
 const sent=new Set()
 function count(event){
  if(sent.has(event))return
  sent.add(event)
  fetch('https://aeris-portfolio-counts.antique-bagel.workers.dev/count/'+event,{
   method:'POST',mode:'no-cors',credentials:'omit',keepalive:true,referrerPolicy:'no-referrer'
  }).catch(()=>{})
 }
 function view(){if(document.visibilityState==='visible')count('view')}
 view()
 document.addEventListener('visibilitychange',view)
 document.addEventListener('click',e=>{
  if(!sent.has('view'))return
  const target=e.target
  if(!(target instanceof Element))return
  if(e.isTrusted&&target.closest('#aeris-guide,#aGuide,#tourTray,#tryNow'))count('guide')
  if(target.closest('#contact a,#copyMail,a[href^="mailto:"],a[href^="tel:"]')&&!target.closest('[href="#home"]'))count('contact')
 },true)
 window.addEventListener('pagehide',e=>{if(!e.persisted&&sent.has('view'))count('end')})
})()
