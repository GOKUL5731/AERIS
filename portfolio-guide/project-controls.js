function presentProject(card,details=false,answer=''){
 const list=Array.from(document.querySelectorAll('article.project'))
 if(card.hidden)one('[data-filter="all"]').click()
 const shown=list.filter(c=>!c.hidden)
 const index=shown.indexOf(card)
 if(index<0)return tell('That project is hidden. Choose a different filter.')
 selected=card
 const data=JSON.parse($('data').textContent)[card.id]
 const button=card.querySelector('.actions button')
 tell(answer||data.title+' · '+data.idea+' '+data.measured)
 choices([['← Previous',()=>question('previous project')],['Next →',()=>question('next project')],
  ['Details',()=>presentProject(card,true)],['Hear results',()=>{if(!voice)$('aAudio').click();say(data.measured)}],
  ['All projects',()=>question('show all projects')]])
 point(details?button:card.querySelector('.tile'),details?()=>{if(!card.hidden&&button.isConnected)button.click()}:null,'start')
}
document.addEventListener('click',event=>{
 if(event.target.closest('[data-filter],article.project'))comparison=[]
 if(event.target.closest('[data-filter]'))selected=null
 const card=event.target.closest('article.project')
 if(card&&!card.hidden)selected=card
})

