// No request interception or offline caching. Never put private titles on the lock screen.
self.addEventListener('push',event=>{
  const kind=event.data?.text()
  if(kind==='portfolio-aws'||kind==='portfolio-firebase'){
    const site=kind==='portfolio-aws'?'AWS':'Firebase'
    event.waitUntil(self.registration.showNotification('Aeris · Portfolio visit',{
      body:'Someone opened your '+site+' portfolio.',icon:'/aeris-192.png',tag:kind,renotify:true
    }))
    return
  }
  const briefing=kind==='briefing'
  event.waitUntil(self.registration.showNotification(briefing?'Aeris briefing':'Aeris reminder',{
    body:briefing?'Your cloud briefing is ready.':'A reminder is due. Open Aeris to see it.',
    icon:'/aeris-192.png',tag:briefing?'aeris-briefing':'aeris-due',renotify:true
  }))
})
self.addEventListener('notificationclick',event=>{
  const briefing=event.notification.tag==='aeris-briefing'
  event.notification.close()
  event.waitUntil((async()=>{
    const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true})
    const home=windows.find(client=>new URL(client.url).pathname==='/')
    if(!home)return self.clients.openWindow(briefing?'/?briefing=1':'/?reminders=1')
    await home.focus()
    home.postMessage(briefing?'aeris-briefing':'aeris-reminders')
  })())
})
