// The desktop dashboard and the paired mobile page load this same controller.
type Target = 'xstream' | 'samsung' | 'display'
type Key = string | [string,string]
type Send = (command:string,signal:AbortSignal)=>Promise<{reply:string,verified?:boolean}>
const css = `
:host{color-scheme:dark}
dialog{background:#171414;color:#fcf6ef;width:min(442px,calc(100vw - 20px));max-width:none;
 max-height:calc(100dvh - 22px - env(safe-area-inset-top) - env(safe-area-inset-bottom));overflow:auto;
 border:1px solid #493b34;border-radius:25px;padding:0;margin:auto;box-sizing:border-box;
 font:14px/1.4 system-ui,sans-serif;box-shadow:0 18px 80px #0009;overscroll-behavior:contain}
dialog::backdrop{background:#080606cc;backdrop-filter:blur(7px)}
*{box-sizing:border-box}header,.row,nav,form{display:flex;align-items:center;gap:7px}
header{justify-content:space-between;margin-bottom:12px}h2{margin:0;font:600 21px/1.3 system-ui;letter-spacing:-.5px}
small{color:#fea677;font:600 10px/1.4 system-ui;letter-spacing:2px}
section{padding:15px 16px 4px;background:#171414;position:sticky;top:0;z-index:1}
main{padding:4px 16px 16px}button,input{font:500 14px system-ui;color:inherit;min-height:44px;min-width:0;
 border:1px solid #403937;background:#2b2726;border-radius:13px;padding:6px 7px;touch-action:manipulation}
button{cursor:pointer}button:active{background:#78482e;transform:scale(.97)}
button:focus-visible,input:focus-visible{outline:2px solid #ff975e}button:disabled{opacity:.52}
header button{width:44px;border-radius:50%;font-size:24px}nav{padding:4px;background:#0c0b0b;border-radius:14px;gap:2px}
nav button,.pages button{flex:1;white-space:nowrap;border:0;background:none;color:#c2b7b1;font-size:13px;min-height:40px}
nav button[aria-pressed=true]{background:#ff985f;color:#201208;font-weight:700;border-radius:11px}
.pages{gap:0;margin-bottom:5px;border-bottom:1px solid #443630}
.pages button[aria-pressed=true]{color:#ff995d;border-radius:0;border-bottom:2px solid}
.grid{display:grid;gap:7px;margin-top:8px}.grid button{line-height:1.25}
.pad{max-width:249px;margin:11px auto;padding:6px;gap:3px;border-radius:90px;background:#272322;grid-template-columns:repeat(3,1fr)}
.pad button{border:none;background:transparent;min-height:49px;font-size:21px;border-radius:36px}
.pad button:active{background:#6a4732}.pad .ok{background:#ff9356;color:#251209;font-size:16px;font-weight:750}
.danger{color:#ffa191;background:#3a211e;border-color:#64352e}
output{display:block;min-height:48px;color:#ffe4d2;padding:9px 1px 7px;font-size:13px;overflow-wrap:anywhere}
p{color:#ccbeb7;font-size:13px;margin:10px 1px}form{margin-top:10px}input{flex:1;background:#0d0c0c;font-size:16px}
form button{color:#ffad82}h3{font:600 13px system-ui;margin:14px 0 5px;color:#bdaea6}
@media(max-width:370px){section,main{padding-inline:10px}button,nav button,.pages button{font-size:12px;padding-inline:4px}}
`

export function openTV(send:Send, phone=false, nonce=''){
  if(document.getElementById('aeris-tv-host'))return
  const host=document.createElement('div')
  host.id='aeris-tv-host'
  const root=host.attachShadow({mode:'open'})
  const style=document.createElement('style')
  if(nonce)style.nonce=nonce
  style.textContent=css
  root.append(style)
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','TV remote')
  dialog.innerHTML='<section><header><div><small>AERIS / HOME</small><h2>TV remote</h2></div><button aria-label="Close remote">×</button></header><nav aria-label="Device"></nav><output aria-live="polite"></output></section><main></main>'
  root.append(dialog)
  document.body.append(host)
  const nav=dialog.querySelector('nav')!, main=dialog.querySelector('main')!, status=dialog.querySelector('output')!
  dialog.querySelector<HTMLButtonElement>('header button')!.onclick=()=>dialog.close()
  let active:AbortController|undefined
  dialog.onclose=()=>{active?.abort();host.remove()}
  let target:Target='xstream', page='Remote', pending=false
  const button=(label:string,click:()=>void)=>{
    const b=document.createElement('button')
    b.type='button';b.textContent=label;b.onclick=click
    return b
  }
  async function run(action:string){
    if(pending)return
    if((action==='off'||action==='pair')&&!confirm(action==='pair'?'Request pairing on your Samsung TV?':'Turn off the selected device?'))return
    if(target==='display' && /^(mirror|cast|duplicate|extend|external|move)/.test(action) &&
      !confirm('Change the laptop display? The TV may show open windows, notifications and audio.'))return
    pending=true
    const controller=active=new AbortController()
    const timer=setTimeout(()=>controller.abort(),target==='display'||action==='pair'?60000:25000)
    status.textContent=action==='pair'?'Select Allow on your Samsung TV…':'Waiting for Aeris…'
    const controls=dialog.querySelectorAll<HTMLButtonElement>('main button, nav button')
    controls.forEach(b=>b.disabled=true)
    try{
      const result=await send('aeris-tv/'+target+'/'+action,controller.signal)
      status.textContent=result.reply || 'No result received. Check your device.'
      return result.verified===true
    }catch(e){
      status.textContent=controller.signal.aborted?'No confirmation. Check the TV before trying again.':e instanceof Error?e.message:'Check the Windows connection.'
    }finally{
      clearTimeout(timer)
      active=undefined
      pending=false
      controls.forEach(b=>b.disabled=false)
    }
  }
  function note(text:string,heading=false){
    const n=document.createElement(heading?'h3':'p');n.textContent=text;main.append(n)
  }
  function grid(keys:Key[],cols=3,pad=false){
    const g=document.createElement('div')
    g.className=pad?'grid pad':'grid'
    g.style.gridTemplateColumns='repeat('+cols+',minmax(0,1fr))'
    for(const key of keys){
      if(!key){g.append(document.createElement('span'));continue}
      const [label,action]=typeof key==='string'?[key,key.toLowerCase()]:key
      const b=button(label,()=>void run(action))
      b.dataset.action=action
      b.setAttribute('aria-label',action)
      if(action==='ok')b.className='ok'
      if(action==='off'||action==='stop sharing')b.className='danger'
      g.append(b)
    }
    main.append(g)
  }
  function field(kind:'channel'|'type'|'volume',placeholder:string){
    const f=document.createElement('form'),input=document.createElement('input')
    input.placeholder=placeholder;input.setAttribute('aria-label',placeholder);input.autocomplete='off'
    input.maxLength=kind==='type'?160:kind==='channel'?4:3
    if(kind!=='type'){input.inputMode='numeric';input.pattern='[0-9]+'}
    const go=button('Send',()=>{});go.type='submit'
    f.onsubmit=async e=>{
      e.preventDefault()
      if(pending||!input.value.trim())return
      const original=input.value
      if(await run(kind+' '+original.trim())&&input.value===original)input.value=''
    }
    f.append(input,go);main.append(f)
  }
  function draw(){
    main.replaceChildren();nav.replaceChildren()
    for(const [id,label] of [['xstream','Xstream'],['samsung','Samsung'],['display','Share']] as const){
      const b=button(label,()=>{target=id;page='Remote';draw();void run(id==='display'?'projection status':'status')})
      b.setAttribute('aria-pressed',String(target===id));nav.append(b)
    }
    if(target==='display'){
      note('Mirror the entire laptop screen, including notifications. Use one TV input at a time.')
      grid([['Mirror Samsung','mirror screen to samsung'],['Cast to Airtel','cast screen to airtel'],['Extend Samsung','extend desktop to samsung'],['Stop sharing','stop sharing']],2)
      note('Windows displays',true)
      grid([['Duplicate','duplicate screen'],['Extend','extend display'],['Laptop only','laptop only'],['External only','external monitor only']],2)
      note('Laptop player',true)
      grid([['Move to TV','move movie to tv'],['Return to laptop','move movie to laptop'],['Pause','pause laptop movie'],['Resume','resume laptop movie']],2)
      grid([['Check Airtel','find airtel cast'],['Refresh','projection status']],2)
      note('The laptop must be online and unlocked. The TV or Chrome may ask you to allow sharing.')
      return
    }
    const samsung=target==='samsung'
    const tabs=document.createElement('div');tabs.className='row pages'
    for(const tab of samsung?['Remote','Channels','More']:['Remote','Channels','Apps','More']){
      const b=button(tab,()=>{page=tab;draw()});b.setAttribute('aria-pressed',String(page===tab));tabs.append(b)
    }
    main.append(tabs)
    if(page==='Remote'){
      grid([['Refresh','status'],'On','Off'])
      grid(['Back','Home','Menu'])
      grid(['',['▲','up'],'',['◀','left'],'OK',['▶','right'],'',['▼','down'],''],3,true)
      grid(samsung?['Rewind','Play','Pause',['Forward','fast forward']]:['Rewind',['Play / pause','play pause'],['Forward','fast forward']],samsung?4:3)
    }else if(page==='Channels'){
      grid(['1','2','3','4','5','6','7','8','9',['Last','last channel'],'0','Guide'])
      field('channel','Channel number')
      grid(['Live TV','Info',samsung?'Channel list':'OK'])
    }else if(page==='Apps'){
      grid(['YouTube','Netflix','Prime Video','Spotify','JioHotstar','SonyLIV','Zee5','YouTube Music'],2)
      note('Launches apps installed on Xstream.')
    }else{
      grid(samsung?['Input','Tools','Exit','Guide','Info','Subtitles','Play','Pause','Stop']:
        ['Settings','Input','Apps','Guide','Info','Search','Audio track','Subtitles','Recent apps','Page up','Page down','Delete letter','Previous','Next','Stop','Play','Pause','Resume'])
      grid(['Red','Green','Yellow','Blue'],4)
      if(!samsung){
        field('type','TV search text')
        note('Focus the TV search field first. Never enter passwords or PINs.')
        field('volume','Xstream volume level')
      }else if(!phone)grid([['Pair Samsung','pair']],1)
    }
    grid([['Vol −','volume down'],samsung?['Mute / unmute','toggle mute']:'Mute',['Vol +','volume up'],
      ['CH −','channel down'],samsung?'Input':'Unmute',['CH +','channel up']])
  }
  draw();dialog.showModal();void run('status')
}
