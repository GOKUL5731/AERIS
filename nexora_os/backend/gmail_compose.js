// Isolated world. Operate only on a single blank Gmail composer, after approval.
(draft,stage)=>{
  const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'
  const all=(s,root=document)=>Array.from(root.querySelectorAll(s)).filter(visible)
  const single=(s,root)=>{const list=all(s,root);return list.length===1?list[0]:null}
  if(location.origin!=='https://mail.google.com'||!location.pathname.startsWith('/mail/u/0/'))return 'account'
  const sent=()=>all('[role="alert"],[role="status"]').some(e=>/^message sent\b/i.test(e.innerText.trim()))
  if(stage==='receipt')return sent()?'sent':'wait'
  const subject=single('input[name="subjectbox"]')
  const message=single('[contenteditable="true"][role="textbox"][aria-label="Message Body"]')
  if(!subject||!message)return 'missing'
  let root=subject.parentElement
  while(root&&root!==document.body&&!root.contains(message))root=root.parentElement
  while(root&&root!==document.body&&!single('[role="button"][data-tooltip^="Send ("], [role="button"][aria-label^="Send ("]',root))root=root.parentElement
  if(!root||root===document.body)return 'missing'
  const send=single('[role="button"][data-tooltip^="Send ("], [role="button"][aria-label^="Send ("]',root)
  if(!send||send.getAttribute('aria-disabled')==='true'||sent()||root.querySelector('[download], [data-attachment-id], [aria-label^="Remove attachment"]'))return 'unsafe'
  const chips=()=>Array.from(root.querySelectorAll('[data-hovercard-id], [email]')).filter(e=>!message.contains(e))
  const recipient=single('input[aria-label="To recipients"], textarea[name="to"], input[name="to"]',root)
  const plain=()=>message.innerText.replace(/\r\n/g,'\n').trim()
  if(stage==='prepare'){
    if(!recipient||recipient.value||subject.value||plain()||chips().length||message.querySelector('img,a,table'))return 'unsafe'
    const put=(el,v)=>{el.focus();el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))}
    put(recipient,draft.to)
    for(const type of ['keydown','keyup'])recipient.dispatchEvent(new KeyboardEvent(type,{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true}))
    put(subject,draft.subject)
    message.focus()
    message.innerText=draft.body
    message.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:draft.body}))
    subject.focus()
    return 'prepared'
  }
  if(stage!=='verify'||subject.value!==draft.subject||plain()!==draft.body.trim()||message.querySelector('img,a,table'))return 'unsafe'
  const addresses=chips().map(e=>e.getAttribute('data-hovercard-id')||e.getAttribute('email'))
  if(addresses.length!==1||addresses[0]!==draft.to||recipient?.value)return 'unsafe'
  if(Array.from(root.querySelectorAll('input,textarea')).some(e=>/^(cc|bcc|to)$/i.test(e.name)&&e.value&&!(e.name==='to'&&e.value===draft.to)))return 'unsafe'
  send.click()
  return 'clicked'
}
