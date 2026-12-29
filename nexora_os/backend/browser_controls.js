(action,args)=>{
 const norm=s=>(s||'').trim().replace(/\s+/g,' ').toLowerCase()
 const visible=n=>n.getClientRects().length&&n.checkVisibility({opacityProperty:true,visibilityProperty:true})&&!n.disabled&&!n.matches(':disabled')&&!n.closest('[inert],[aria-disabled=true]')
 const name=n=>(n.getAttribute('aria-label')||n.getAttribute('aria-labelledby')?.split(/\s+/).map(id=>document.getElementById(id)?.innerText).join(' ').trim()||n.labels?.[0]?.innerText||n.placeholder||n.innerText||n.title||n.name||'').trim().replace(/\s+/g,' ').slice(0,120)
 const buttons=[...document.querySelectorAll('button,[role=button],input[type=submit],input[type=button]')].filter(visible)
 const fields=[...document.querySelectorAll('input,textarea')].filter(n=>visible(n)&&!n.readOnly&&
   ['text','search','url','textarea'].includes(n.type)&&!(/pass|secret|token|one.time|credit|card|cc-|otp|password|pin|cvv|auth/i.test([name(n),n.name,n.id,n.autocomplete].join(' '))))
 const title=n=>name(n)||(['button','submit'].includes(n.type)?n.value:'')
 const label=norm(args[0])
 // Keep this snapshot in the browser's isolated script world. A page can
 // repurpose an existing node without replacing it or changing its caption.
 const owner=n=>n.form||n.closest('form,[role="form"],[role="dialog"],dialog')
 const identity=n=>[n,location.href,owner(n),n.form,n.form?.action,n.form?.method,n.form?.target,
   n.formAction,n.formMethod,n.formTarget,n.type,n.name,n.id,n.autocomplete,title(n),n.getAttribute('role')]
 const unchanged=(snapshot,n)=>Array.isArray(snapshot)&&identity(n).every((part,i)=>part===snapshot[i])
 if(action==='suggestField'||action==='resolveHint'){
   // Do not return page text, current field values or hidden form metadata.
   if(document.visibilityState!=='visible'||location.protocol!=='https:'||
     document.querySelector('input[type=password],input[autocomplete^="cc-"],input[autocomplete="one-time-code"]')||
     /\b(login|sign[-_]?in|checkout|payment|billing|banking|account|auth|reset|mail)\b/i.test(location.hostname+location.pathname))
     return [false,'No suggestion available.']
   const all=[...document.querySelectorAll('input,textarea')].filter(visible)
   const candidates=fields.filter(n=>{
     const b=n.getBoundingClientRect(),k=name(n)
     return !n.value&&n.type!=='url'&&document.activeElement!==n&&
       /^[\p{L}][\p{L}\p{M} .'-]{1,36}$/u.test(k)&&!/(?:password|secret|token|address|passport|health|diagnosis|private|payment|signature|bank|security|credit|otp|cvv|social security|identity)/i.test(k)&&
       all.filter(e=>norm(name(e))===norm(k)).length===1&&
       b.top>=0&&b.left>=0&&b.bottom<=innerHeight&&b.right<=innerWidth&&
       document.elementFromPoint(b.left+b.width/2,b.top+b.height/2)===n
   })
   const links=[...document.links].filter(a=>{
     if(!visible(a)||a.origin!==location.origin||a.href===location.href||a.search||a.hash||
       a.hasAttribute('download')||a.username||a.password||!/^https:/.test(a.href)||
       !/^(?:register(?: now)?|apply(?: now)?|registration(?: form)?|start application|application form|view (?:schedule|timetable)|event registration)$/i.test(name(a))||
       !/^\/[a-z0-9/_-]+(?:\.html?)?$/i.test(a.pathname)||/logout|delete|payment|submit|confirm|purchase|checkout|cancel|download|remove|subscribe/i.test(a.pathname))return false
     const b=a.getBoundingClientRect()
     return a.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2))
   })
   const current=candidates.find(n=>n.required)||(links.length===1&&!all.some(n=>n.form&&n.type!=='search')?links[0]:candidates[0])
   const saved=window.aerisHint
   const same=current&&saved&&unchanged(saved.identity,current)&&saved.label===name(current)&&saved.url===location.href&&
     saved.type===current.type&&saved.form===current.form&&saved.href===current.href&&performance.now()<saved.until
   if(action==='resolveHint'){
     if(!same||args[0]!==saved.token)return [false,'That suggestion expired or the field changed. Nothing entered.']
     return [true,saved.href?{destination:saved.href,label:saved.label}:saved.label]
   }
   if(!current){window.aerisHint=null;return [false,'No suggestion available.']}
   if(!same)window.aerisHint={token:crypto.randomUUID().replaceAll('-',''),item:current,label:name(current),identity:identity(current),
     url:location.href,type:current.type,href:current.href,form:current.form,until:performance.now()+120000}
   return [true,{ref:window.aerisHint.token,label:name(current),host:location.hostname,required:!!current.required,link:!!current.href}]
 }
 if(action==='dated_trains'){
   if(location.hostname!=='www.ixigo.com'||location.href!==args[0])
     return [false,'The page changed during the timetable search.']
   const text=document.body.innerText.slice(0,100000)
   const trains=text.split(/(?=^\d{5} *[A-Za-z])/m).slice(1)
   if(!trains.length||!text.includes('IRCTC Authorised Partner'))
     return [false,'pending']
   if(!trains.every(row=>/^[A-Z0-9]{1,3}\s*₹\s*[\d,]+\s*[A-Za-z]/m.test(row)))
     return [false,'pending',text]
   return [true,text]
 }

 if(action==='timetable'){
   return location.hostname==='www.ixigo.com'?[true,document.body.innerText.slice(0,100000)]:[false,'Unexpected timetable provider.']
 }
 if(['survey','populate','verifyForm'].includes(action)){
   const groups=new Map()
   const aliases={'full name':'name','email address':'email','e-mail':'email','e-mail address':'email',
     'mobile':'phone','phone number':'phone','mobile number':'phone','company':'organization','organisation':'organization',
     'attendance mode':'attendance','attendance type':'attendance','mode of attendance':'attendance','choose session':'session',
     'select session':'session','job title':'role','given name':'first name','surname':'last name','family name':'last name'}
   const key=n=>{
     let label=name(n)
     if(n.labels?.length&&!n.getAttribute('aria-label')){
       const copy=n.labels[0].cloneNode(true)
       copy.querySelectorAll('select,textarea,button,input').forEach(el=>el.remove())
       label=copy.textContent||label
     }
     const k=norm(label).replace(/[_-]+/g,' ').replace(/\s*[:*]*\s*(?:\(required\)|required)?\s*[:*]*$/,'')
     return aliases[k]||({'e mail':'email','e mail address':'email'})[k]||k
   }
   const safe=n=>n.isConnected&&visible(n)&&!n.matches(':disabled')&&!n.readOnly&&!n.multiple&&
     ['text','email','tel','select-one'].includes(n.type)&&
     !/password|secret|token|one.time|card|cc-|otp|pin|cvv|auth|billing|payment|passport/i.test([n.id,n.name,n.autocomplete].join(' '))
   const options=n=>n.type==='select-one'?[...n.options].filter(o=>o.value&&!o.matches(':disabled')&&!o.hidden)
     .map(o=>[o.label.trim().replace(/\s+/g,' '),o.value]):[]
   const describe=n=>JSON.stringify([key(n),n.id,n.name,n.autocomplete,n.type,n.form?.action,n.form?.method,n.form?.target,n.required,n.getAttribute('aria-required'),n.maxLength,n.pattern,options(n)])
   const required=n=>n.required||n.getAttribute('aria-required')==='true'
   if(action==='survey'){
     for(const n of document.querySelectorAll('input,select')){
       if(!safe(n)||n.value)continue
       const k=key(n)
       if(!['name','first name','last name','email','phone','city','organization','role','session','attendance'].includes(k))continue
       if(['session','attendance'].includes(k)&&n.type!=='select-one')continue
       if(n.type==='select-one'){
         const choices=options(n)
         if(!choices.length||choices.length>12||choices.some(([label])=>!label||label.length>65||/[,;:=]|https?:|[\u202a-\u202e]/i.test(label))||
           new Set(choices.map(([label])=>norm(label))).size!==choices.length||new Set(choices.map(([,v])=>v)).size!==choices.length)continue
       }
       const group=n.form||document.body
       if(!groups.has(group))groups.set(group,new Map())
       const fields=groups.get(group)
       fields.set(k,fields.has(k)?null:n)
     }
     const matches=[]
     for(const [group,map] of groups){
       if(![...map.values()].every(Boolean))continue
       const caption=norm([group.getAttribute('aria-label'),group.querySelector('legend,h1,h2,h3')?.textContent,
         ...buttons.filter(b=>b.form===group).map(title)].join(' '))
       if(/\b(newsletter|subscribe|sign in|log in|contact us|donate|checkout)\b/.test(caption))continue
       const register=/\b(register|registration|rsvp|attend|apply|sign up|join event|get tickets)\b/.test(caption)
       if(map.size>=2||register)matches.push({map,register})
     }
     const candidates=matches.some(m=>m.register)?matches.filter(m=>m.register):matches
     const form=candidates.length===1?candidates[0].map:new Map()
     const links=[...new Set([...document.links].filter(a=>visible(a)&&a.origin===location.origin&&a.href!==location.href&&
       /^(?:register(?: now)?|apply(?: now)?|registration|sign up|get tickets|book tickets)$/.test(norm(a.innerText))&&
       !/logout|delete|confirm|submit|payment/.test(a.href.toLowerCase())).map(a=>a.href))].slice(0,5)
     const token=crypto.randomUUID()
     const signatures=new Map([...form].map(([k,n])=>[k,describe(n)]))
     window.aerisForm={token,form,signatures,owner:form.values().next().value?.form,url:location.href}
     const meta={required:[...form].filter(([,n])=>required(n)).map(([k])=>k),
       choices:Object.fromEntries([...form].filter(([,n])=>n.type==='select-one').map(([k,n])=>[k,options(n).map(([label])=>label)])),
       ambiguous:candidates.length>1}
     return [true,[location.origin,token,[...form.keys()],links,meta]]
   }
   const saved=window.aerisForm
   const verifying=action==='verifyForm'
   if(!saved||saved.token!==args[0]||location.href!==saved.url||!!saved.filled!==verifying)
     return [false,'The form changed. Check the page before continuing.']
   window.aerisForm=null
   const entries=Object.entries(args[1])
   if(!entries.length)return [false,'No fields selected.']
   const unchanged=(k,n)=>n&&safe(n)&&n.form===saved.owner&&describe(n)===saved.signatures.get(k)&&location.href===saved.url
   const unique=()=>{
     const requested=new Set(entries.map(([k])=>k))
     for(const n of document.querySelectorAll('input,select,textarea')){
       if(n.form!==saved.owner||!visible(n))continue
       const k=key(n)
       if(requested.has(k)&&saved.form.get(k)!==n)return false
     }
     return true
   }
   if(!unique())return [false,'More than one field now matches. Review the form before continuing.']
   const values=new Map()
   for(const [k,v] of entries){
     const n=saved.form.get(k)
     if(!unchanged(k,n)||(!verifying&&n.value))return [false,'The form changed. Review the page before continuing.']
     const val=n.type==='select-one'?options(n).find(([l])=>norm(l)===norm(v))?.[1]:v
     if(!val)return [false,'An option is no longer available. Check the form.']
     const probe=n.cloneNode(true)
     probe.removeAttribute('form');probe.value=val
     if(probe.value!==val||!probe.validity.valid||(n.maxLength>=0&&val.length>n.maxLength))
       return [false,'Check the value for '+k+'. It does not meet the site requirements.']
     values.set(k,val)
   }
   if(!verifying){
     const written=new Map()
     const stable=()=>unique()&&[...written].every(([k,v])=>{
       const n=saved.form.get(k)
       return unchanged(k,n)&&n.value===v
     })
     const interrupted=[false,'The form changed during entry. Check the partially filled fields. I stopped without submitting.']
     for(const [k,v] of values){
       const n=saved.form.get(k)
       if(!unchanged(k,n)||n.value)return [false,'The form changed. Review any partially filled fields.']
       const proto=n.type==='select-one'?HTMLSelectElement.prototype:HTMLInputElement.prototype
       Object.getOwnPropertyDescriptor(proto,'value').set.call(n,v)
       written.set(k,v)
       n.dispatchEvent(new Event('input',{bubbles:true}))
       if(!stable())return interrupted
       n.dispatchEvent(new Event('change',{bubbles:true}))
       if(!stable())return interrupted
     }
     window.aerisForm={...saved,filled:true}
     return [true,'Checking the filled fields.']
   }
   for(const [k,v] of values){
     const n=saved.form.get(k)
     if(!unchanged(k,n)||n.value!==v||!n.validity.valid)return [false,'Some fields changed or need review. I did not click submit.']
   }
   const first=saved.form.get(entries[0][0])
   const remaining=[...(first.form?.elements||[])].filter(n=>visible(n)&&required(n)&&!n.validity?.valid).length
   return [true,'Filled and checked '+[...values.keys()].join(', ')+'. '+(remaining?remaining+' required '+(remaining===1?'control still needs':'controls still need')+' review. ':'')+'Review the form before submitting. I did not click submit.']
 }
 if(action==='controls'){
   const list=items=>items.map(title).filter(Boolean).slice(0,25).join(', ')||'none'
   return [true,'Text fields — '+list(fields)+'\nButtons — '+list(buttons)]
 }
 const hasResult=()=>{
   const regions='output,[role=status],[role=alert],[aria-live],p,li,h1,h2,h3,h4,h5,h6,td,th,button,div'
   for(const n of document.querySelectorAll(regions)){
     if(n.childElementCount>10||!visible(n))continue
     if(norm(n.innerText)===norm(args[1]))return true
   }
   return false
 }
 if(action==='verify'){
   if(args[1])return [location.origin===args[2]&&hasResult(),'Checked for '+args[1]]
   return [false,'I sent one click but have no specific outcome to verify.']
 }
 if(!label)return [false,'Choose a labelled control.']
 const isField=['fill','verifyField','markField','prepareField','focusField'].includes(action)
 const hits=(isField?fields:buttons).filter(n=>norm(title(n))===label)
 if(hits.length!==1)return [false,'I need one visible match. Say List controls on this page.']
 const item=hits[0]
 if(args[4]&&action!=='verifyField'){
   const previous=window.aerisControl
   const anchor=args[7]?previous?.identity?.[0]:item
   if(!previous||previous.id!==args[4]||!anchor?.isConnected||!unchanged(previous.identity,anchor)||
      previous.owner!==owner(item)||performance.now()>=previous.until||(args[6]&&document.activeElement!==item))
     return [false,'That control or its focus changed. Nothing sent.']
 }
 const bindControl=()=>{
   if(args[5])window.aerisControl={id:args[5],identity:identity(item),owner:owner(item),until:performance.now()+90000}
 }
 if(args[3]&&action!=='verifyField'){
   const saved=window.aerisHint
   if(!saved||saved.token!==args[3]||!unchanged(saved.identity,item)||
      saved.form!==item.form||saved.type!==item.type||saved.label!==name(item)||item.value||performance.now()>=saved.until)
     return [false,'The suggested field changed. Nothing entered.']
   if(action==='fill')window.aerisHint=null
 }
 const exposed=()=>{
   const b=item.getBoundingClientRect()
   const hit=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2)
   return item.isConnected&&visible(item)&&hit&&item.contains(hit)&&norm(title(item))===label
 }
 if(action==='verifyField'){
   const previous=window.aerisEdited
   window.aerisEdited=null
   if(!unchanged(previous,item)||!exposed()||item.value!==args[1]||!item.validity.valid)
     return [false,"I entered text once but couldn't verify that it stayed in the field."]
   return [true,'Verified the exact text in '+args[0]+'. I did not press Submit.']
 }
 if(isField&&action!=='markField'&&item.value!=='')return [false,"That field already contains text. I left it unchanged."]
 item.scrollIntoView({block:'center',behavior:'instant'})
 if(!exposed())return [false,'That control is covered or no longer visible.']
 if(action==='markField'||action==='markButton'){
   const rect=item.getBoundingClientRect()
   const overlay=document.createElement('div')
   overlay.style.cssText='position:fixed;pointer-events:none;z-index:2147483647;outline:3px solid #ffa848;border-radius:5px;box-shadow:0 0 0 5px #351a04;'
   const right=rect.left<60
   const arrow=document.createElement('span')
   arrow.textContent=right?'⟵':'⟶'
   arrow.style.cssText='position:absolute;top:50%;transform:translateY(-50%);font:900 34px sans-serif;color:#ffa848;text-shadow:0 1px 3px black;'+(right?'left':'right')+':calc(100% + 8px)'
   overlay.append(arrow)
   Object.assign(overlay.style,{left:rect.left+'px',top:rect.top+'px',width:rect.width+'px',height:rect.height+'px'})
   window.aerisMarker?.remove()
   window.aerisMarker=overlay
   document.documentElement.append(overlay)
   const end=performance.now()+4000
   const tick=()=>{
     const b=item.getBoundingClientRect()
     if(!overlay.isConnected||performance.now()>end||!exposed()||['left','top','width','height'].some(k=>b[k]!==rect[k]))overlay.remove()
     else requestAnimationFrame(tick)
   }
   requestAnimationFrame(tick)
   bindControl()
   return [true,'Highlighted '+args[0]+' on this page.']
 }
 if(action==='prepareField'){
   window.aerisBlank=identity(item)
   return [true,location.origin]
 }
 if(action==='fill'||action==='focusField'){
   if(action==='fill'&&(!args[1]||item.maxLength>=0&&args[1].length>item.maxLength))return [false,'Check the field length. Nothing entered.']
   const original=identity(item)
   const stillBlank=()=>unchanged(original,item)&&!item.value&&item.isConnected&&!item.readOnly&&
     exposed()&&[...document.querySelectorAll('textarea,input')].filter(n=>visible(n)&&norm(title(n))===label).length===1
   if(!stillBlank())return [false,'I could not verify a unique blank field.']
   const url=location.href
   if(action==='focusField'||args[2]){
     const saved=window.aerisBlank
     window.aerisBlank=null
     if(!unchanged(saved,item)||location.origin!==args[2])return [false,'The target changed before the click.']
     if(!args[6])item.click()
   }
   if(!stillBlank()||url!==location.href)return [false,'The field changed. No text entered.']
   item.focus({preventScroll:true})
   if(document.activeElement!==item||!stillBlank()||url!==location.href)return [false,'I could not verify focus in a blank field.']
   if(action==='focusField'){
     bindControl()
     return [true,'Verified focus in '+args[0]+'.']
   }
   window.aerisEdited=original
   const proto=item.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype
   Object.getOwnPropertyDescriptor(proto,'value').set.call(item,args[1])
   item.dispatchEvent(new Event('input',{bubbles:true}))
   const retained=()=>unchanged(original,item)&&exposed()&&item.value===args[1]
   if(retained())item.dispatchEvent(new Event('change',{bubbles:true}))
   if(!retained())return [false,"I entered text once but the field changed. Check it before retrying."]
   return [true,'Checked the value in '+args[0]+'.']
 }
 if(args[1]&&hasResult())return [false,'That text already appears on this page.']
 if(action==='prepare'){
   window.aerisButton=identity(item)
   return [true,location.origin]
 }
 if(action!=='press'||!unchanged(window.aerisButton,item)||args[2]!==location.origin)
    return [false,'The button or page changed. Request the action again.']
 window.aerisButton=null
 item.click()
 return [true,'Clicked']
}
