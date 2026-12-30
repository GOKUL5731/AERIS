import PreviewTest,{type PreviewForm} from '../components/PreviewTest'
import PriceResults,{type Prices} from '../components/PriceResults'
import Registration,{type RegistrationData} from '../components/Registration'
import SitePreview, {type CheckedPage} from '../components/SitePreview'
import AerisOrb from '../components/AerisOrb'
import {openTV} from '../lib/tvRemote'
import {Tv} from 'lucide-react'
import RoutineEditor from '../components/RoutineEditor'
import {useEffect, useRef, useState} from 'react'
import {cameraQuestion,checkCamera,gestures,useLiveCamera} from '../hooks/useLiveCamera'
import {Waypoints,Video,VideoOff,AudioLines,Move,Monitor,MessageCircle,Minus,X,PersonStanding} from 'lucide-react'
import AerisBody, {type Motion} from '../components/AerisBody'

import {useLiveVoice,type VoiceLine} from '../hooks/useLiveVoice'
import {Search, ArrowUp, Mic, Paperclip, Volume2, VolumeX, Expand, Shrink, Square, Sparkles, Play, RotateCcw, PanelsTopLeft} from 'lucide-react'
import './presence.css'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {Globe,Bookmark,Copy,Check,Plus,ArrowDown} from 'lucide-react'
import {memo} from 'react'

const ReplyText=memo(function ReplyText({text}:{text:string}){
  return <div className="reply-prose"><Markdown remarkPlugins={[remarkGfm]} skipHtml
    components={{
      img:({alt})=><span>{alt}</span>,
      a:({href,children})=>/^https?:\/\//i.test(href||'')?<a href={href} target="_blank" rel="noopener noreferrer">{children}</a>:<span>{children}</span>,
      table:({children})=><div className="reply-table"><table>{children}</table></div>
    }}>{text}</Markdown></div>
})
function ProjectNote({answer,disabled,save}:{answer:string;disabled:boolean;save:(note:string)=>void}){
  const modal=useRef<HTMLDialogElement>(null)
  const [draft,setDraft]=useState('')
  const note=draft.trim().replace(/\s+/g,' ')
  return <>
    <button type="button" title="Save to project" aria-label="Save to project" disabled={disabled}
      onClick={()=>{setDraft(answer);modal.current?.showModal()}}><Bookmark/></button>
    <dialog className="project-note" ref={modal} aria-label="Save to project" onClose={()=>setDraft('')}>
      <form onSubmit={e=>{
        e.preventDefault()
        if(disabled||!note||note.length>500)return
        modal.current?.close()
        save(note)
      }}>
        <label>Project note<textarea value={draft} onChange={e=>setDraft(e.target.value)} rows={6}/></label>
        <span aria-live="polite">{note.length} / 500 characters</span>
        <p>Choose a folder next. Aeris saves this note and a snapshot of source file hashes on this PC.</p>
        <div><button type="button" onClick={()=>modal.current?.close()}>Cancel</button>
        <button type="submit" disabled={disabled||!note||note.length>500}>Choose folder</button></div>
      </form>
    </dialog>
  </>
}

function CopyReply({text}:{text:string}){
  const [feedback,setFeedback]=useState('')
  useEffect(()=>{if(feedback){const timer=setTimeout(()=>setFeedback(''),2000);return ()=>clearTimeout(timer)}},[feedback])
  return <button type="button" aria-label={feedback||'Copy reply'} title={feedback||'Copy reply'} onClick={async()=>{
    try{await navigator.clipboard.writeText(text);setFeedback('Copied')}catch{setFeedback('Select the text to copy')}
  }}>{feedback==='Copied'?<Check/>:<Copy/>}{feedback}</button>
}


import SavedTasks,{type SavedTask} from '../components/SavedTasks'
import WorkflowProgress,{runLabel,type RunProgress} from '../components/WorkflowProgress'
type AgentCheck = {sources:string[],verified:boolean}
function DrawingImage({src,label,caption}:{src:string,label:string,caption:string}){
  const modal=useRef<HTMLDialogElement>(null)
  return <figure>
    <button type="button" className="zoom-art" aria-label={'Enlarge '+label} onClick={()=>modal.current?.showModal()}>
      <img src={src} alt={label}/>
    </button>
    <figcaption>{caption}</figcaption>
    <dialog ref={modal} aria-label={label} onClick={()=>modal.current?.close()}>
      <img src={src} alt=""/>
      <button type="button" onClick={()=>modal.current?.close()}>Close</button>
    </dialog>
  </figure>
}
function positionLayout(options:string[]){
  if(options.length<2||options.length>5)return
  const corners=['Top left','Top right','Bottom left','Bottom right']
  if(options.length>=3&&options.every((option,i)=>corners.includes(option)&&(!i||corners.indexOf(options[i-1])<corners.indexOf(option))))return 'corners'
  for(const [first,last,layout] of [['Top','Bottom','vertical'],['Left','Right','horizontal']]){
    if(options[0]===first&&options.at(-1)===last&&options.slice(1,-1).every((s,i)=>
      s===(options.length===3?'Middle':(i+2)+' from '+first.toLowerCase())))return layout
  }
}

type Line = {screenPreview?:string,libraryRefs?:string,libraryChoices?:{id:number,title:string}[],libraryQuery?:string,libraryWorkbook?:boolean,librarySheets?:{name:string,number:number}[],libraryRef?:string,canDefer?:boolean,savedTasks?:SavedTask[],artwork?:{preview:string,label:string,file?:string,original?:string},prices?:Prices,registration?:RegistrationData,pdfToken?:string,pdfPreviews?:{image:string,page:number}[],reportDevices?:string[],workbookHasRows?:boolean,calculationRef?:string,mathRef?:string,workbookRef?:string,performanceRef?:string,reportChoice?:string,briefingRef?:string,downloadRef?:string,reportRef?:string,savedResearch?:number[],webRef?:string,browserRef?:string,sourceCount?:number,browserOpen?:boolean,canPreview?:boolean,reactReplay?:string,reactPreviews?:{form?:PreviewForm,width:number,height:number,image:string,issues:string[]}[],drawingRef?:string,drawing?:{token?:string,revised?:boolean,undo?:boolean,output:string,reference:string,source:string,paths:number,width:number,height:number},table?:{choices:string[],devices?:string[],sharing?:boolean},agents?:AgentCheck[],repairAction?:string,projectChoices?:string[],agentProfile?:{name:string,version:number,versions:number[],names:string[]},networkOptions?:string,serviceRef?:string,serviceChecked?:boolean,namedSourceRef?:string,moreMatches?:boolean,mailRef?:string,fileSearch?:{ref:string,count:number,label:string},projectSearch?:{ref:string,labels:string[],reviewed:boolean},testRecent?:boolean,inspectRecent?:boolean,workflow?:RunProgress,buildWatch?:boolean,research?:{save:string,history:string[]},sitePreview?:CheckedPage,routineDraft?:string,choices?:string[],private?:boolean,role:'user'|'assistant'|'system', content:string, name?:string, delivery?:VoiceLine[]}
const skills = {
  'Travel and events': ['Find trains from Chennai to Bengaluru','Compare cheapest trains from Chennai to Madurai','Register me for this event'],
  'Windows settings': ['Check my desktop settings','Get my laptop ready for a meeting','Set up my laptop for late night work','Make my screen easier to read','Save battery','My screen is too bright','I can’t hear anything','My mouse is too fast','Undo my settings changes'],
  'Keyboard': ['Press Tab in Notepad','Press Shift Tab in Notepad','Select all in Notepad','Select all and copy in Notepad','Paste in Notepad','Type in Notepad: Meeting notes','Press Ctrl+F in Chrome','Next tab in Chrome'],
  'Mouse and browser': ['Open Chrome','Open Chrome profile 2','Open Chrome last profile','Forget Chrome profile','Move mouse to 120, 120 in Paint','Scroll down in Chrome','Hover over Brushes in Paint','Mouse click Brushes in Paint','Right click Downloads in File Explorer','Double click Documents in File Explorer','Drag Draft onto Ready in Planner','Mouse click File in Notepad and verify Print appears','Click at 120, 120 in Paint','Drag from 150, 150 to 250, 250 in Paint'],
  'Document library': ['Resume my last research','Resume research on ','Learn this document','Learn FastAPI','Learn from https://','Show my library','Show document #','Search my library for ','Ask my library ','Forget document #'],
  'Personal memory': ['Show my memories','Remember that I prefer short meetings','Search memories for meetings','Using my preferences, suggest a meeting schedule','Forget memory #'],
  'App workflows': ['List build tools','Open VS Code','Use Codex to build a timer with keyboard controls','Use Antigravity to build a notes app','Use VS Code to build a portfolio','Use Devin to build an expense tracker','Use Canva to design a music festival poster','Check Codex build','Switch Codex account to work','Sign in to Codex','Open Calculator and list controls then open Notepad and list controls','Copy field Project name from Editor to field Title in Studio','Open Calculator and list controls','Open Paint and verify Brushes is visible','Use Paint to select option Brushes','Open Calculator and click Open Navigation and verify Close Navigation appears','Open Notepad and list controls','Use Editor to fill Project name with Spring then check Preview'],
  'Circuit lab': ['Simulate superposition','Simulate a Bell pair','Simulate a GHZ state','Demonstrate interference','Simulate circuit H0 CX01 Z1'],
  'Workbench': ['List my workbooks','Resume my latest workbook','Create a spreadsheet for ','Convert my Word document to PDF','Export my PowerPoint to PDF','Save my Excel workbook as PDF','Explain this research paper','Transcribe this recording','Read the text in this image','Check whether my backend is running','Preview Downloads organization','Organize my Downloads folder','Undo Downloads organization','Why is my laptop slow?','List Windows services','Analyze this Excel file and create a report','Compare two documents','Inspect my project','Back up my project files','Read the error on my screen','Describe my screen'],
  'Research': ['Research the latest AI frameworks, compare them, create a report and save it on my desktop','Research the latest AI frameworks, compare them, create a Word report and save it on my desktop','Research PyTorch, JAX and Keras and save a PowerPoint presentation on my desktop','Search GitHub for FastAPI','Find papers on robotics','Compare sources https://example.org and https://example.com','Show research_','Compare SQLite, MySQL and PostgreSQL','Show research history','Find related notes about travel','Research robotics','Search notes for robotics'],
  'Agents': ['List agents','Create agent Engineer for performance and services and windows','Create agent Morning for tasks and reminders','Run agent Morning','Update agent Morning for tasks and health','Rollback agent Morning'],
  'Plugins': ['Show MCP tools','Install diagnostics plugin','Run diagnostics plugin','Run diagnostics tool cpu_status','Run diagnostics tool disk_status','Install GitHub plugin','Run GitHub tool repository_info fastapi/fastapi','Disable diagnostics plugin','Remove diagnostics plugin'],
  'Paint': ['Draw a flower line by line','Draw a heart with the mouse','Draw a flower','Draw a yellow sunflower','Draw a bouquet in Paint','Draw a purple heart','Draw a blue star'],
  'Projects': ['Document my project','Document my previous project','Preview my React app','Find my coding projects','Find my Python project','Find my TypeScript project','Find my JavaScript project','Show my saved projects','Test my Python project','Debug my Python project','Open VS Code and fix my Python repository','Open VS Code and create a Python program that calculates student marks','Open Antigravity and build a student management system','Debug my Python function','Open VS Code and debug my Python function','Remember for this project: finish the settings page','Resume my project','Build a complete website for a ceramics studio','Build me a student management system','Create a book tracker with author, genre, shelf','Create a website for Aeris','Write a Python function to sum even numbers in a list | tests: [[[1,2,4],6],[[],0],[[-2,3],-2]]','Create a Python marks calculator','Create file ideas.txt containing My first idea','Show my projects'],
  'Daily': ['Plan my day','Review my computer','Daily briefing','System health','Firewall status','Open Calculator then open Notepad'],
  'Organize': ['Remember my favorite color is teal','List notes','Search notes for teal','Add task review project','List tasks','Complete task 1','Remind me in 5 minutes to stretch','List reminders'],
  'Automation': ['Show my latest PDF summary','Show my latest Word summary','Show my latest PowerPoint summary','Show my latest spreadsheet report','Show my latest daily report','Compare my last two weekly system reports','List schedules','Schedule routine morning check daily at 09:00','Show history for routine morning check','Unschedule routine morning check','Watch Codex build Aeris and report','Aeris build status','Stop watching Codex','Show automation history','Retry failed automations','Analyze new spreadsheets','Generate a daily performance report','Stop tables automation','Stop daily report','Monitor my Downloads folder','Summarize new PDF downloads','Summarize new Word downloads','Summarize new PowerPoint downloads','Generate a weekly system report','List automations','Stop PDF automation','Stop Word automation','Stop PowerPoint automation','Stop downloads monitor','Stop weekly report'],
  'Models': ['Ask Groq, explain how rainbows form','Show learning status','Enable action learning','Disable action learning','Train local candidates','Benchmark my available models','Show model benchmarks','Review model selection','Show response times','Apply model recommendations','Rollback model selection'],
  'Routines': ['When I say work mode, open Notepad then list tasks then remind me in 25 minutes to take a break','Run routine work mode','List routines','Remove routine work mode'],
  'Applications': ['List installed apps','Find app Office','List running apps','List controls in Notepad','In Notepad, select the Settings tab','List controls in Calculator','Switch to Chrome','Minimize Notepad','Restore Notepad','Maximize Notepad'],
  'Wireless': ['Check Wi-Fi and Bluetooth status','List paired Bluetooth devices','Open Wi-Fi settings','Open Bluetooth settings','Turn on Bluetooth'],
  'Video': ['Edit my video','Analyze my raw MP4','Edit my video with cinematic effects','Create a 30 second highlight reel','Edit my video with vibrant colors','Edit my video without audio'],
  'Files': ['Read this file','Copy this file','Move this file','Rename this file to Project notes','Append to file: Review the first draft','Extract this ZIP','Move file to trash','Undo last file move'],
  'Studio': ['Open file','Type in Notepad: Hello from Aeris','Trim video from 5 seconds for 15 seconds','Trim video from 0 seconds for 30 seconds muted'],
  'Desktop': ['Open Chrome','Open Edge','Open VS Code','Open Calculator','Open Notepad','Open Paint','Open Task Manager','Open File Explorer','Find files named report','Search the web for robotics'],
  'Media': ['Volume up','Volume down','Toggle mute','Play or pause','Next track','Previous track'],
  'Reasoning': ['Help me decide between two options. Ask me about my priorities first.','Break my project into milestones and identify dependencies.','Review the attached text for contradictions and missing details.']
}
const desktopMode=window.document.body.dataset.mode
const poseCommands:Record<string,Motion>={
  'run':'run','run around':'run','stop running':'stand','run across the desktop':'run',
  'sit':'sit','sit down':'sit','take a seat':'sit','walk':'walk','walk around':'walk',
  'walk across the desktop':'walk','stand':'stand','stand up':'stand','stop walking':'stand','stay still':'stand'
}
const activityLabels:Record<string,string>={
  research:'Research agent · Finding sources',comparison:'Comparison agent · Checking evidence',
  document:'Document agent · Writing report',saving:'Saving a new desktop file',
  planning:'Planning',learning:'Learning',execution:'Working',permission:'Waiting for approval',
  model:'Thinking',memory:'Checking memory',verification:'Checking the result',
  success:'Verified',waiting:'Waiting for your choice',error:'Needs attention'
}
function pendingResearch(stage:string){
  return ['research','comparison','document','saving','verification','model'].includes(stage)
}
const control='live-btn'

export default function Presence({remote=false,home=false}:{remote?:boolean;home?:boolean}) {
  const [language,setLanguage]=useState(window.document.body.dataset.language||localStorage.getItem('aeris-language')||'auto')
  const [register,setRegister]=useState(window.document.body.dataset.register||localStorage.getItem('aeris-register')||'auto')
  const [tanglish,setTanglish]=useState(false)
  const tamil=language==='tanglish'||language==='auto'&&tanglish
  const formal=register==='professional'
  function preferences(lang:string,style:string){
    setLanguage(lang)
    setRegister(style)
    localStorage.setItem('aeris-language',lang)
    localStorage.setItem('aeris-register',style)
    if(desktopMode)void fetch('/api/desk/preferences?language='+encodeURIComponent(lang)+'&register='+encodeURIComponent(style),{method:'POST'}).then(r=>{
      if(!r.ok)throw Error()
    }).catch(()=>setError('Preferences apply to this session only.'))
  }
  const [person,setPerson]=useState(()=>(window.document.body.dataset.desktop||localStorage.getItem('aeris-person'))==='woman'?'woman':'man')
  const name=person==='woman'?'Mira':'Kai'
  const [suggestion,setSuggestion]=useState('')
  const [fieldHelp,setFieldHelp]=useState(()=>localStorage.getItem('aeris-field-help')!=='off')
  const [fieldOffer,setFieldOffer]=useState<{ref:string,label:string,host:string,message:string,link?:boolean}>()
  const offeredField=useRef('')
  const offerUntil=useRef(0)
  const fieldShown=useRef('')
  const nextOffer=useRef(0)
  const listenKey=desktopMode?'aeris-desk-talk':'aeris-dashboard-talk'
  const voiceHost=window as Window & {aerisVoiceHost?:string,aerisCameraHost?:string}
  const nativeTalk=!remote&&voiceHost.aerisVoiceHost!==undefined
  const canHear=()=>nativeTalk?voiceHost.aerisVoiceHost==='on':!window.document.hidden
  const [handsFree,setHandsFree]=useState(()=>nativeTalk?canHear():!remote&&!window.document.hidden&&localStorage.getItem(listenKey)==='on')
  const [standby,setStandby]=useState(handsFree)
  const [sharingReport,setSharingReport]=useState(false)
  useEffect(()=>{
    if(remote)return
    let cancelled=false,timer:number|undefined
    const refresh=async()=>{
      window.clearTimeout(timer)
      try{
        const response=await fetch('/api/presence/report-sharing',{headers:{'X-Aeris':'live'},cache:'no-store'})
        if(!response.ok)return
        const {seconds}=await response.json()
        if(cancelled||typeof seconds!=='number')return
        setSharingReport(seconds>0)
        if(seconds>0)timer=window.setTimeout(refresh,Math.min(30000,(seconds+1)*1000))
      }catch{/* Keep the stop control available if Windows is temporarily busy. */}
    }
    void refresh()
    window.addEventListener('focus',refresh)
    return ()=>{cancelled=true;window.clearTimeout(timer);window.removeEventListener('focus',refresh)}
  },[remote,sharingReport])
  const [sharingTable,setSharingTable]=useState(false)
  const tableActive=useRef(false)
  function clearTable(){
    if(!remote&&tableActive.current){
      tableActive.current=false
      setSharingTable(false)
      void fetch('/api/presence/turn',{method:'POST',headers:{'X-Aeris':'live','Content-Type':'application/json'},body:JSON.stringify({text:'Forget this spreadsheet'})}).catch(()=>{})
    }
  }
  const choice=useRef('')
  const profilePrompt=useRef<{token:string,controller:AbortController}|null>(null)
  const windowRef=useRef('')
  const controlRef=useRef('')
  const fieldQuestion=useRef('')
  const controlUntil=useRef(0)
  const resultRef=useRef('')
  const voiceOnset=useRef(0)
  const followUntil=useRef(0)
  const wakeUntil=useRef(0)
  const [heard,setHeard]=useState('')
  const [scanning,setScanning]=useState(false)
  async function openScanner(){
    setScanning(true)
    const closed=()=>setScanning(false)
    try{
      const bundle='/assets/scan/scan.js'
      const scanner=await import(/* @vite-ignore */ bundle)
      window.addEventListener('aeris-scan-closed',closed,{once:true})
      scanner.openScanner()
    }catch{
      window.removeEventListener('aeris-scan-closed',closed)
      setScanning(false)
      setError('Scanner unavailable. Check the desktop build.')
    }
  }
  const [findingSkill,setFindingSkill]=useState(false)
  const captureRef=useRef<AbortController|null>(null)

  const greeted=useRef(false)
  function choosePerson(value:string){
    setPerson(value)
    localStorage.setItem('aeris-person',value)
    if(window.document.body.dataset.desktop)void fetch('/api/presence/avatar?person='+value,{method:'POST'}).then(r=>{
      if(!r.ok)throw Error()
    }).catch(()=>setError('Avatar changed for this session only.'))
  }
  const [automatic,setAutomatic]=useState(!!desktopMode && window.document.body.dataset.auto==='1')
  const autoSpeaking=useRef(false)
  const [floating,setFloating]=useState(desktopMode==='float')
  const [motion,setMotion]=useState<Motion>('stand')
  const [direction,setDirection]=useState(-1)
  const [lines,setLines]=useState<Line[]>([])
  const showBuild=!!lines.at(-1)?.buildWatch&&!remote&&!floating
  const [buildFeed,setBuildFeed]=useState<{active:boolean,paused?:boolean,events:{time:string,message:string}[]}|null>(null)
  useEffect(()=>{
    if(!showBuild){setBuildFeed(null);return}
    const controller=new AbortController()
    let timer:number
    const poll=async()=>{
      try{
        if(window.document.hidden)return
        const response=await fetch('/api/presence/build-watch',{cache:'no-store',signal:controller.signal})
        if(!response.ok)throw Error()
        const feed=await response.json()
        if(!controller.signal.aborted)setBuildFeed(feed)
      }catch{if(!controller.signal.aborted)setBuildFeed(null)}
      finally{if(!controller.signal.aborted)timer=window.setTimeout(poll,3000)}
    }
    void poll()
    return ()=>{controller.abort();window.clearTimeout(timer)}
  },[showBuild])
  const [routineName,setRoutineName]=useState<string|null>(null)
  const routineDraft=lines.at(-1)?.routineDraft
  const validRoutineName=(value:string)=>/^[a-z][a-z0-9 -]{1,39}$/i.test(value.trim())
  function saveRoutine(value:string){
    if(!validRoutineName(value)||!routineDraft)return
    setRoutineName(null)
    void request('Save routine '+value.trim()+': '+routineDraft)
  }
  const [bubble,setBubble]=useState('')
  const [quick,setQuick]=useState(false)
  const quickInput=useRef<HTMLInputElement>(null)
  const grab=useRef<{x:number,y:number}|null>(null)
  function openQuick(){
    cancelDictation()
    setQuick(true)
    quickInput.current?.focus()
  }
  useEffect(()=>{
    if(!floating){setQuick(false);return}
    if(!quick)return
    void desk('compose')
    quickInput.current?.focus()
    return ()=>{void desk('dismiss')}
  },[floating,quick])
  useEffect(()=>{
    if(!desktopMode)return
    function move(event:Event){
      const detail=(event as CustomEvent).detail
      if(typeof detail.floating==='boolean')setFloating(detail.floating)
      setDirection(detail.direction)
      setMotion(detail.motion)
    }
    window.addEventListener('aeris-motion',move)
    return ()=>window.removeEventListener('aeris-motion',move)
  },[])
  useEffect(()=>{
    if(!floating||!lines.length)return
    setBubble(lines[lines.length-1].content)
    const timer=setTimeout(()=>setBubble(''),9000)
    return ()=>clearTimeout(timer)
  },[lines,floating])
  async function desk(action:string){
    if(!desktopMode)return
    try{
      const send=async(op:string)=>{
        const res=await fetch('/api/desk/'+op,{method:'POST'})
        if(!res.ok)throw Error()
      }
      if(!floating&&['sit','walk','run','stand','larger','smaller','normal'].includes(action)){
        await send('float')
        setFloating(true)
      }
      await send(action)
      if(action==='panel'||action==='float'){
        setMotion('stand');setFloating(action==='float');setExpanded(false);setCompact(false)
      }
    }catch{setError('Desktop controls unavailable. Check the emergency stop or reopen Aeris.')}
  }
  const skillPicker=useRef<HTMLDialogElement>(null)
  const composer=useRef<HTMLTextAreaElement>(null)
  const [filter,setFilter]=useState('')
  const groups=(Object.keys(skills) as (keyof typeof skills)[]).filter(k=>!remote||!['App workflows','Document library','Personal memory','Circuit lab','Workbench','Automation','Models','Routines','Applications','Wireless','Video','Files','Studio','Paint','Agents','Research','Plugins','Projects'].includes(k))
  const matches=groups.flatMap(group=>skills[group].filter(command=>(group+' '+command).toLowerCase().includes(filter.toLowerCase().trim())).map(command=>({group,command})))
  function pick(group:keyof typeof skills,command:string){
    skillPicker.current?.close()
    setCategory(group)
    setText(command)
    composer.current?.focus()
  }
  const [category,setCategory]=useState<keyof typeof skills>(()=>groups.find(group=>group===new URLSearchParams(window.location.search).get('skills'))||'Daily')
  const [video,setVideo]=useState<File|null>(null)
  const [document,setDocument]=useState('')
  const [desktopSaved,setDesktopSaved]=useState(false)
  const [desktopPending,setDesktopPending]=useState(false)
  const [due,setDue]=useState<[number,string][]>([])
  const [key,setKey]=useState('')
  const [text,setText]=useState('')
  const [activity,setActivity]=useState('')
  const [sourceCount,setSourceCount]=useState<number|null>(null)
  const [run,setRun]=useState<RunProgress>()
  const progress=run?runLabel(run):sourceCount!==null && pendingResearch(activity)
    ? (activityLabels[activity]||'Research')+' · '+sourceCount+(sourceCount===1?' source':' sources')
    : ''
  const resetReaction=useRef(0)
  useEffect(()=>()=>clearTimeout(resetReaction.current),[])
  function reactTo(action:string){
    clearTimeout(resetReaction.current)
    setActivity(action)
    if(action)resetReaction.current=window.setTimeout(()=>setActivity(''),2400)
  }
  const [phase,setPhase]=useState('Ready')

  const [compact,setCompact]=useState(!home&&location.hash==='#portrait')
  const [pending,setPending]=useState('')
  const [imageJob,setImageJob]=useState('')
  const [desktopJob,setDesktopJob]=useState<{id:string,label:string,stopping:boolean}>()
  async function stopTask(){
    const id=desktopJob?.id
    if(!id||desktopJob?.stopping)return
    setDesktopJob(job=>job?.id===id?{...job,stopping:true}:job)
    try{
      const res=await fetch('/api/presence/activity/'+id+'/stop',{method:'POST',headers:{'X-Aeris':'live'}})
      if(!res.ok||!(await res.json()).requested)throw Error()
    }catch{
      setDesktopJob(job=>job?.id===id?{...job,stopping:false,label:'Stop unconfirmed. Check the app.'}:job)
    }
  }
  const [stoppingImage,setStoppingImage]=useState('')
  const [expanded,setExpanded]=useState(false)
  const [error,setError]=useState('')
  const scroll=useRef<HTMLDivElement>(null)
  const dictation=useRef<AbortController|null>(null)
  function cancelDictation(reason=''){
    const current=dictation.current
    if(!current)return
    dictation.current=null
    current.abort()
    setPhase('Ready')
    setStreamPhase('starting')
    setPending('')
    setError(reason)
  }
  const active=useRef<AbortController|null>(null)
  const {wakeCue,finishedSpeaking,spokenLines,level,rounding,voice,setVoice,volume,setVolume,clearVoiceCache,mood,tone,setTone,prepare,stop,speak,pauseForQuestion,discardPaused,resumePaused,holdSpeech,continueSpeech,releaseSpeech,speechPaused}=useLiveVoice(setPhase,setError,key,person,register)
  const camera=useLiveCamera()
  const [micFault,setMicFault]=useState('')
  const [streamPhase,setStreamPhase]=useState<'starting'|'checking'|'listening'|'transcribing'>('starting')
  const streamReady=streamPhase==='listening'
  const sensorFault=[micFault,camera.fault].filter(Boolean).join(' ')
  const visualUntil=useRef(0)
  const visualRequest=useRef<AbortController|null>(null)
  useEffect(()=>{
    if(!camera.enabled){
      visualUntil.current=0
      if(visualRequest.current){
        visualRequest.current.abort()
        setPhase('Ready')
      }
    }
  },[camera.enabled])
  useEffect(()=>{
    if(!desktopMode||!nativeTalk)return
    const sync=()=>camera.setEnabled(voiceHost.aerisCameraHost==='on'&&!window.document.hidden)
    sync()
    window.addEventListener('aeris-camera-host',sync)
    return ()=>window.removeEventListener('aeris-camera-host',sync)
  },[nativeTalk])
  function toggleCamera(){
    prepare()
    setError('')
    if(desktopMode&&nativeTalk){
      voiceHost.aerisCameraHost=camera.enabled?'stopped':'requested'
      if(camera.enabled)camera.setEnabled(false)
    }else camera.setEnabled(!camera.enabled)
  }
  const [gesturing,setGesturing]=useState(true)
  const [editing,setEditing]=useState(false)
  const [showStyle,setShowStyle]=useState(false)
  useEffect(()=>{
    if(!camera.enabled||!gesturing||!camera.gesture.id)return
    const sign=camera.gesture.value
    if(sign==='Open_Palm'){
      if(handsFree&&!nativeTalk)endTalk()
      if(phase==='Speaking'||phase==='Preparing voice')stop()
      return
    }
    if(desktopMode&&floating){
      if(sign==='Victory')void desk('walk')
      if(sign==='Closed_Fist')void desk('sit')
      if(sign==='Thumb_Up')void desk('stand')
    }
  },[camera.gesture.id])
  useEffect(()=>{
    if(!home)return
    const focus=(e:KeyboardEvent)=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!window.document.querySelector('dialog[open]')){
        e.preventDefault();composer.current?.focus()
      }
    }
    window.addEventListener('keydown',focus)
    return ()=>window.removeEventListener('keydown',focus)
  },[home])
  const busy=phase!=='Ready'
  const playing=phase==='Speaking'||phase==='Preparing voice'
  useEffect(()=>{
    const token=choice.current
    if(remote||!/^chrome-[a-f0-9]{32}$/.test(token)||!lines.at(-1)?.choices||(busy&&!playing))return
    const controller=new AbortController()
    let timer=0
    async function checkChooser(){
      try{
        const response=await fetch('/api/presence/chrome-choice',{cache:'no-store',signal:controller.signal,
          headers:{'X-Aeris':'live','X-Choice':token}})
        if(response.status===404)return
        if(response.ok&&(await response.json()).pending===false){
          if(controller.signal.aborted||choice.current!==token)return
          choice.current=''
          if(profilePrompt.current?.token===token){
            profilePrompt.current.controller.abort()
            profilePrompt.current=null
            followUntil.current=0
          }
          setLines(old=>old.map((line,i)=>i===old.length-1&&line.choices?
            {...line,choices:undefined,content:'Chrome profile selection ended.'}:line))
          return
        }
      }catch{/* A connection error is not evidence of a completed choice. */}
      if(!controller.signal.aborted&&choice.current===token)timer=window.setTimeout(checkChooser,800)
    }
    timer=window.setTimeout(checkChooser,500)
    return ()=>{controller.abort();window.clearTimeout(timer)}
  },[lines,busy,playing,remote])
  useEffect(()=>()=>{active.current?.abort()},[])
  const [aboveLatest,setAboveLatest]=useState(false)
  useEffect(()=>{
    const pane=scroll.current
    if(!home||!pane)return
    const observer=new ResizeObserver(()=>{
      setAboveLatest(pane.scrollHeight-pane.scrollTop-pane.clientHeight>50)
    })
    observer.observe(pane)
    for(const child of Array.from(pane.children))observer.observe(child)
    return ()=>observer.disconnect()
  },[home,lines,pending])
  useEffect(()=>{
    const area=scroll.current
    if(!area)return
    const frame=requestAnimationFrame(()=>{
      const last=area.lastElementChild
      if(home&&last&&last.clientHeight>area.clientHeight-32){
        area.scrollTop+=last.getBoundingClientRect().top-area.getBoundingClientRect().top-12
      }else area.scrollTop=area.scrollHeight
      setAboveLatest(area.scrollHeight-area.scrollTop-area.clientHeight>50)
    })
    return ()=>cancelAnimationFrame(frame)
  },[lines,pending,home])

  useEffect(()=>{
    if(remote) return
    const controller=new AbortController()
    async function refresh(){
      try{
        const res=await fetch('/api/presence/due',{headers:{'X-Aeris':'live'},cache:'no-store',signal:controller.signal})
        const data=res.ok?await res.json():null
        if(!controller.signal.aborted){
          setDue(data?.items||[])
          setDesktopPending(data?.desktop_pending===true)
          setDesktopSaved(data?.desktop_saved===true)
        }
      } catch {if(!controller.signal.aborted){setDue([]);setDesktopPending(false);setDesktopSaved(false)}}
    }
    void refresh()
    const timer=setInterval(refresh,15000)
    return ()=>{controller.abort();clearInterval(timer)}
  },[remote,lines])

  function say(reply:string,command=''){
    setSuggestion(command)
    setLines(old=>[...old.slice(-38),{role:'assistant',name,content:reply}])
    void speak(reply)
  }

  async function setAuto(enabled:boolean){
    try{
      const response=await fetch('/api/desk/automatic?enabled='+enabled,{method:'POST'})
      if(!response.ok)throw Error()
      setAutomatic(enabled)
      if(!enabled&&autoSpeaking.current)stop()
      setError('')
      setBubble(enabled?'Automatic help is on.':'Automatic help paused.')
      setTimeout(()=>setBubble(''),2800)
    }catch{setError('Unable to change Auto. Check the emergency stop.')}
  }

  const occupied=quick||busy||!!video||handsFree||!!text||!!document||!!suggestion
  const occupiedRef=useRef(occupied)
  occupiedRef.current=occupied
  const canOffer=useRef(false)
  canOffer.current=!busy&&!text&&!document&&!suggestion&&!video&&!choice.current&&!showStyle&&!quick
  const offerVoice=useRef((line:string)=>{})
  offerVoice.current=line=>{
    if(voice&&handsFree&&!autoSpeaking.current){
      autoSpeaking.current=true
      void speak(line).finally(()=>{autoSpeaking.current=false;offerUntil.current=Date.now()+20000})
    }
  }
  useEffect(()=>{
    if(remote||(!home&&!(desktopMode&&automatic))||!fieldHelp){setFieldOffer(undefined);return}
    const controller=new AbortController()
    let timer=0
    const check=async()=>{
      try{
        if(window.document.hidden){setFieldOffer(undefined);return}
        if(!canOffer.current||autoSpeaking.current||(controlRef.current&&Date.now()<controlUntil.current))return
        const res=await fetch('/api/presence/field-suggestion',{headers:{'X-Aeris':'live'},signal:controller.signal,cache:'no-store'})
        const data=res.ok?await res.json():{}
        if(controller.signal.aborted||!canOffer.current||window.document.hidden||(controlRef.current&&Date.now()<controlUntil.current))return
        if(!data.ref||!data.label||!data.host){setFieldOffer(undefined);return}
        const key=data.host+'|'+data.label
        if(key===offeredField.current||Date.now()<nextOffer.current){
          setFieldOffer(old=>old?.ref===data.ref?old:undefined)
          return
        }
        offeredField.current=key
        nextOffer.current=Date.now()+30000
        const message=data.link?(tamil?'“'+data.label+'” link irukku. Open pannavaa?':'I found “'+data.label+'” on this page. Shall I open it for you?'):
          tamil?'“'+data.label+'” field kaaliya irukku. Naan kaattavaa?':
          'The '+(data.required?'required ':'')+'“'+data.label+'” field is empty. Want me to show you where it is or fill it for you?'
        setFieldOffer({...data,message})
        offerVoice.current(message)
      }catch{if(!controller.signal.aborted)setFieldOffer(undefined)}
      finally{if(!controller.signal.aborted)timer=window.setTimeout(check,3200)}
    }
    timer=window.setTimeout(check,2400)
    return ()=>{controller.abort();clearTimeout(timer)}
  },[remote,home,fieldHelp,tamil,automatic,floating])
  const movieController=useRef<AbortController|null>(null)
  const movieSpeech=useRef((line:string)=>{})
  movieSpeech.current=(line:string)=>{
    if(!voice||occupiedRef.current||autoSpeaking.current)return
    prepare()
    autoSpeaking.current=true
    const controller=new AbortController()
    movieController.current=controller
    void speak(line,undefined,controller.signal).finally(()=>{
      if(movieController.current===controller){
        movieController.current=null
        autoSpeaking.current=false
      }
    })
  }
  useEffect(()=>{
    if(remote||!home)return
    const reaction=(event:Event)=>{
      const line=(event as CustomEvent).detail
      if(line===null)movieController.current?.abort()
      else if(typeof line==='string'&&line.length<=360)movieSpeech.current(line)
    }
    window.addEventListener('aeris-film',reaction)
    return ()=>{movieController.current?.abort();window.removeEventListener('aeris-film',reaction)}
  },[remote,home])
  const announce=useRef((message:string)=>{})
  announce.current=(message:string)=>{
    prepare()
    setLines(old=>[...old.slice(-38),{role:'assistant',name,content:message}])
    autoSpeaking.current=true
    void speak(message).finally(()=>{autoSpeaking.current=false})
  }
  useEffect(()=>{
    if(!desktopMode||!automatic)return
    let timer=0
    const controller=new AbortController()
    async function check(){
      try{
        if(!window.document.hidden){
          const response=await fetch('/api/desk/observe?busy='+(!canOffer.current||autoSpeaking.current||!!fieldOffer),
            {method:'POST',signal:controller.signal})
          if(response.status===423){
            if(autoSpeaking.current)stop()
          }else if(response.ok){
            const data=await response.json()
            if(!controller.signal.aborted&&!window.document.hidden&&canOffer.current&&!autoSpeaking.current&&!fieldOffer&&data.message)
              announce.current(data.message)
          }
        }
      }catch{/* A failed observation must never trigger an action. */}
      if(!controller.signal.aborted)timer=window.setTimeout(check,4000)
    }
    timer=window.setTimeout(check,2300)
    return ()=>{controller.abort();clearTimeout(timer)}
  },[automatic,fieldOffer])

  // Keep a capture that began during playback until decoding completes.
  // Explicit Stop, typing, locking and changing tasks still cancel immediately.
  const [inFlight,setInFlight]=useState(false)
  const duringSpeech=playing||(!busy&&inFlight&&finishedSpeaking.current)
  useEffect(()=>{
    if(remote||!handsFree||!duringSpeech||!canHear())return
    const controller=new AbortController()
    const signal=controller.signal
    let timer:number
    const listen=async()=>{
      try{
        if(finishedSpeaking.current){setInFlight(false);return}
        setInFlight(true)
        const pendingProfile=/^chrome-[a-f0-9]{32}$/.test(choice.current)?choice.current:''
        const field=!choice.current&&fieldQuestion.current===controlRef.current?fieldQuestion.current:''
        const response=await fetch('/api/presence/interrupt?language='+encodeURIComponent(language)+(pendingProfile?'&profile=true':choice.current||field?'':'&commands=true'),{
          method:'POST',headers:{'X-Aeris':'live',...(field?{'X-Aeris-Field':field}:{})},signal
        })
        if(signal.aborted||!canHear())return
        if(response.status===409){timer=window.setTimeout(listen,300);return}
        if(!response.ok){timer=window.setTimeout(listen,1000);return}
        const {action,text:question}=await response.json()
        if(signal.aborted||!canHear())return
        if(action==='field_answer'&&field&&field===fieldQuestion.current&&field===controlRef.current&&
            !choice.current&&question&&!quick&&!text&&!document&&!video&&!findingSkill&&!editing&&routineName===null){
          followUntil.current=Date.now()+30000
          void request(question,false,true,true,field)
          return
        }
        if(action==='profile'&&pendingProfile&&pendingProfile===choice.current&&!quick&&!text&&!document&&!video&&!findingSkill&&!editing&&routineName===null){
          const count=lines.at(-1)?.choices?.length||0
          if(question==='cancel'||(/^[1-9]\d?$/.test(question)&&Number(question)<=count)){
            followUntil.current=Date.now()+30000
            void request(question,false,true)
            return
          }
        }
        if((action==='command'||action==='question')&&question){
          const words=(line:string)=>' '+line.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu,' ').trim()+' '
          const playback=words(spokenLines.current.join(' '))
          const echo=action==='command'?playback.includes(words(question)):
            ['Aeris','Mira','Kai','G','Gee','Aris','Meera','மீரா','காய்','ஜி','ஏரிஸ்'].some(name=>playback.includes(words(name+' '+question)))
          if((action==='command'&&choice.current)||echo){
            timer=window.setTimeout(listen,100)
            return
          }
        }
        if((action==='question'||action==='command')&&question&&!quick&&!text&&!document&&!video&&!findingSkill&&!editing&&routineName===null&&canHear()){
          pauseForQuestion()
          followUntil.current=Date.now()+30000
          setHeard('Aeris, '+question)
          return
        }
        if(action==='pause_speech'){
          holdSpeech()
          followUntil.current=Date.now()+30000
          return
        }
        if(action==='end_talk'||action==='stop_speech'){
          stop()
          if(action==='end_talk')endTalk()
          else followUntil.current=Date.now()+30000
          return
        }
        timer=window.setTimeout(listen,80)
      }catch{if(!signal.aborted)timer=window.setTimeout(listen,1000)}
    }
    void listen()
    return ()=>{controller.abort();clearTimeout(timer);setInFlight(false)}
  },[handsFree,duringSpeech,language,remote,quick,text,document,video,findingSkill,editing,routineName])

  function endTalk(pause=false){
    setStreamPhase('starting')
    setMicFault('')
    discardPaused()
    releaseSpeech()
    captureRef.current?.abort()
    if(!pause){
      localStorage.removeItem(listenKey)
      if(nativeTalk)voiceHost.aerisVoiceHost='stopped'
    }
    followUntil.current=0
    wakeUntil.current=0
    setStandby(true)
    setHandsFree(false)
    setHeard('')
    cancelDictation()
  }

  useEffect(()=>{
    if(!camera.enabled)greeted.current=false
    if(!camera.present||greeted.current||busy||video||text||suggestion||handsFree||document)return
    greeted.current=true
    say(tamil?'Vanakkam! Innaiku unga tasks-um reminders-um kaattava?':"Hi, I'm "+name+". Would you like me to bring up your daily briefing?",'Daily briefing')
  },[camera.present,camera.enabled,busy,handsFree])

  useEffect(()=>{
    if(remote)return
    if(nativeTalk){
      const sync=()=>{
        if(!canHear()){endTalk(true);return}
        setHandsFree(true)
        setStandby(true)
        followUntil.current=0
      }
      sync()
      window.addEventListener('aeris-voice-host',sync)
      return ()=>window.removeEventListener('aeris-voice-host',sync)
    }
    const hide=()=>{
      if(!canHear())endTalk(true)
      else if(localStorage.getItem(listenKey)==='on')setHandsFree(true)
    }
    window.document.addEventListener('visibilitychange',hide)
    return ()=>window.document.removeEventListener('visibilitychange',hide)
  },[remote,listenKey,nativeTalk,nativeTalk?null:phase])

  // Standby listening never owns the foreground request or disables the composer.
  const taskMic=handsFree&&!duringSpeech&&!scanning&&!remote&&busy&&!quick&&!editing&&!findingSkill&&
    routineName===null&&(!text||text.trim()===pending.trim())&&!document&&!video&&desktopJob&&!desktopJob.stopping?desktopJob.id:''
  useEffect(()=>{
    if(!taskMic||!canHear())return
    const controller=new AbortController()
    const {signal}=controller
    let timer:number
    async function listenForStop(){
      if(signal.aborted||!canHear())return
      let delay=1000
      try{
        const response=await fetch('/api/presence/interrupt?language='+encodeURIComponent(language)+'&task='+taskMic,{
          method:'POST',headers:{'X-Aeris':'live'},signal
        })
        if(response.ok){
          const {action}=await response.json()
          if(signal.aborted||!canHear())return
          if(action==='end_talk'){endTalk();return}
          if(action==='stop_task'){
            setDesktopJob(job=>job?.id===taskMic?{...job,stopping:true}:job)
            return
          }
          delay=50
        }else if(response.status===409)delay=300
      }catch{/* A busy device must never prevent the manual Stop control. */}
      if(!signal.aborted)timer=window.setTimeout(listenForStop,delay)
    }
    void listenForStop()
    return ()=>{controller.abort();clearTimeout(timer)}
  },[taskMic,language])
  function watchMicrophone(id:string,signal:AbortSignal,delay:number,manual=false){
    let probe:AbortController|undefined
    let timer:number|undefined
    let running=true
    async function check(){
      if(!running||signal.aborted||!id)return
      const current=new AbortController()
      probe=current
      const timeout=window.setTimeout(()=>{
        if(running&&!signal.aborted)setStreamPhase('checking')
        current.abort()
      },1800)
      try{
        const status=await fetch('/api/presence/listen-ready?capture='+id,{headers:{'X-Aeris':'live'},signal:current.signal,cache:'no-store'})
        const state=status.ok?await status.json():null
        if(!running||signal.aborted)return
        if(current.signal.aborted||!state)throw Error('Readiness unavailable.')
        const next=state?.phase==='transcribing'?'transcribing':state?.ready===true?'listening':'starting'
        setStreamPhase(next)
        if(next!=='starting')setMicFault('')
        if(next==='transcribing')return
        // Long standby reads can outlast the wake and follow-up windows.
        if(!manual&&next==='listening')setStandby(Date.now()>Math.max(followUntil.current,wakeUntil.current))
      }catch{
        if(running&&!signal.aborted)setStreamPhase('checking')
      }finally{clearTimeout(timeout)}
      if(running&&!signal.aborted)timer=window.setTimeout(check,750)
    }
    timer=window.setTimeout(check,delay)
    return ()=>{running=false;clearTimeout(timer);probe?.abort()}
  }
  const canListen=handsFree&&!duringSpeech&&!scanning&&!remote&&!busy&&!quick&&!editing&&!findingSkill&&
    routineName===null&&!text&&!document&&!video
  useEffect(()=>{
    if(!canListen||!canHear()){
      if(phase!=='Listening')setStreamPhase('starting')
      setMicFault('')
      wakeUntil.current=0
      if(heard)setHeard('')
      return
    }
    if(heard){
      setHeard('')
      const now=Date.now()
      const began=voiceOnset.current||now
      voiceOnset.current=0
      const afterWake=began<wakeUntil.current
      wakeUntil.current=0
      // A single letter in background conversation needs a pause or "Hey".
      if(nativeTalk&&/^(?:g|gee)\b/i.test(heard)&&!/^(?:g|gee)[,!.?…]/i.test(heard))return
      const command=heard.replace(/^(?:(?:hey|ஹே)[,!.?…\s]+)?(?:aeris|aris|mira|meera|kai|gee|g|மீரா|காய்|ஜி|ஏரிஸ்)(?:[,.!?…\s]+|$)/i,'')
      // Always honor an explicit microphone stop. Ambient farewells must
      // not persist the Windows voice-paused flag across sign-ins.
      if(/^(stop listening|கேட்பதை நிறுத்து)[.!?]*$/i.test(command)){endTalk();return}
      if(!command){
        wakeUntil.current=now+8000
        followUntil.current=0
        setStandby(false)
        wakeCue()
        return
      }
      const answeringOffer=fieldOffer&&began<=offerUntil.current&&/^(?:(?:yes|show me|no|no thanks|not now|aama|seri|vendam)[.!?]*|fill (?:it|this|that) with .+)$/i.test(command)
      if(command===heard&&!afterWake&&!answeringOffer&&began>followUntil.current){setStandby(true);return}
      if(/^(end conversation|goodbye)[.!?]*$/i.test(command)){endTalk();return}
      if(speechPaused){
        const control=command.toLowerCase().replace(/[,!.?…\s]+/g,' ').trim()
        if(/^(?:please )?(?:resume|continue|go on|keep going|resume speaking|continue speaking|continue where you left off|continue pannu(?:nga)?|thodaru(?:nga)?|தொடரு|தொடருங்கள்|தொடரவும்|தொடர்ந்து பேசு)$/.test(control)){
          followUntil.current=now+30000
          continueSpeech()
          return
        }
        if(/^(?:stop|forget it|stop speaking|cancel speech|podhum|pothum|நிறுத்து|போதும்)$/.test(control)){
          releaseSpeech()
          return
        }
      }
      followUntil.current=now+30000
      setStandby(false)
      void request(command,false,true,command!==heard||afterWake)
      return
    }
    const controller=new AbortController()
    captureRef.current=controller
    const {signal}=controller
    let timer:number
    let contention=0
    let retryAt=0
    function retry(){
      if(!retryAt||signal.aborted||Date.now()<retryAt)return
      retryAt=0
      clearTimeout(timer)
      void capture()
    }
    function schedule(ms:number){
      retryAt=Date.now()+ms
      timer=window.setTimeout(()=>{retryAt=0;void capture()},ms)
    }
    async function capture(){
      if(signal.aborted||!canHear())return
      setStreamPhase('starting')
      const started=Date.now()
      const id=crypto.randomUUID?.().replace(/-/g,'')||''
      const attempt=new AbortController()
      const stopChecking=watchMicrophone(id,attempt.signal,contention?350:150)
      const cancel=()=>attempt.abort()
      signal.addEventListener('abort',cancel,{once:true})
      // Standby lasts up to 58s plus a late utterance and local decoding.
      const deadline=window.setTimeout(cancel,120000)
      try{
        const focused=nativeTalk&&!window.document.hidden&&window.document.hasFocus()
        const res=await fetch('/api/presence/listen?language='+encodeURIComponent(language)+(nativeTalk?'&standby=true':'')+(focused?'&foreground=true':''),{
          method:'POST',headers:{'X-Aeris':'live','X-Aeris-Capture':id},signal:attempt.signal
        })
        if(signal.aborted||!canHear())return
        if(attempt.signal.aborted)throw Error('Capture expired.')
        if(res.status===409){
          contention++
          setMicFault('Microphone busy. Retrying.')
          schedule(Math.min(1500,120*2**Math.min(4,contention-1)))
          return
        }
        const data=await res.json()
        if(signal.aborted||!canHear())return
        if(attempt.signal.aborted)throw Error('Capture expired.')
        if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Microphone unavailable.')
        contention=0
        setMicFault('')
        const words=data.text?.trim()
        if(words){
          if(words.length>2000){
            wakeUntil.current=followUntil.current=0
            setStandby(true)
            setError('Voice message too long. Nothing submitted. Say Aeris and try a shorter request.')
            schedule(500)
            return
          }
          voiceOnset.current=Number.isFinite(data.speech_age_ms)?Math.max(started,Date.now()-Math.max(0,data.speech_age_ms)):Date.now()
          setHeard(words)
          return
        }
        if(Date.now()>Math.max(followUntil.current,wakeUntil.current))setStandby(true)
        if(nativeTalk&&Date.now()-started>=500)void capture()
        else schedule(250)
      }catch(e){
        if(signal.aborted)return
        if(nativeTalk||attempt.signal.aborted){
          contention++
          setMicFault('Microphone unavailable. Retrying in 5s.')
          schedule(5000)
        }else{
          endTalk()
          setError(e instanceof Error?e.message:'Microphone unavailable.')
        }
      }finally{
        clearTimeout(deadline)
        stopChecking()
        signal.removeEventListener('abort',cancel)
        if(!signal.aborted)setStreamPhase('starting')
      }
    }
    // Native hidden pages can have their JS timers throttled by Chromium.
    if(nativeTalk){
      window.addEventListener('aeris-voice-tick',retry)
      void capture()
    }
    else timer=window.setTimeout(capture,40)
    return ()=>{
      window.removeEventListener('aeris-voice-tick',retry)
      controller.abort()
      clearTimeout(timer)
      if(captureRef.current===controller)captureRef.current=null
    }
  },[canListen,heard,language,speechPaused])

  async function showImageFile(handle:string){
    setError('')
    try{
      const response=await fetch('/api/presence/artwork/'+handle+'/reveal',{
        method:'POST',headers:{'X-Aeris':'live'}
      })
      const result=await response.json()
      if(!response.ok||!result.selected)setError(result.detail||'Couldn’t locate the image in Pictures.')
    }catch{setError('Couldn’t connect to Windows to show this file.')}
  }

  async function cancelImage(){
    const job=imageJob
    if(!job||stoppingImage)return
    setStoppingImage(job)
    try{
      const response=await fetch('/api/presence/activity/'+job+'/cancel-image',{
        method:'POST',headers:{'X-Aeris':'live'}
      })
      if(!response.ok)throw Error()
      const result=await response.json()
      if(!result.cancelled)setImageJob(current=>current===job?'':current)
    }catch{
      setStoppingImage(current=>current===job?'':current)
      if(active.current&&!active.current.signal.aborted)setError('Couldn’t confirm cancellation. Check the result before retrying.')
    }
  }

  async function request(message?:string, planning=false, spoken=false, wakeDetected=false, interruptField=''){
    function playAnswer(reply:string,delivery?:Parameters<typeof speak>[1],signal?:AbortSignal,windowMs=30000){
      const original=followUntil.current
      void speak(reply,delivery,signal).then(()=>{
        // Only extend this spoken turn. Ignore replay, superseded output,
        // interruptions and a microphone that was paused during playback.
        if(spoken&&handsFree&&original&&original===followUntil.current&&finishedSpeaking.current&&
            !signal?.aborted&&canHear())followUntil.current=Date.now()+windowMs
      })
    }
    if(interruptField&&(interruptField!==controlRef.current||interruptField!==fieldQuestion.current||choice.current))return
    // Match only direct local requests before any suggestion expansion.
    const preview=!remote&&!planning&&!document&&!video&&!choice.current&&(!spoken||wakeDetected)&&message&&
      /^(?:(?:hey )?(?:aeris|kai|mira)[, ]+)?(?:(?:can|could|would) you )?(?:please )?(?:(?:take|grab|capture|show me) (?:a |one )?screen(?:shot| shot| capture)(?: of (?:my |the )?(?:screen|desktop))?|(?:capture|preview) (?:my |the )?(?:desktop|screen))(?: now| please)?[.!?]*$/i.test(message.trim())
    const interruptChoice=playing&&choice.current&&message&&/^(?:\d{1,2}|cancel)$/i.test(message)
    if((busy&&!interruptChoice&&!(interruptField&&playing)) || (message!==undefined && !message.trim())) return
    if(interruptChoice||interruptField)stop()
    const fieldInput=!!controlRef.current&&!choice.current&&!remote&&!planning&&!document&&!video&&
      /^(?:["“]|the[, ]+(?:value|text)[, ]+is[,: ]+|(?:type|enter|insert|write|put|fill|set)\s)/i.test(message?.trim()||'')
    prepare()
    const fieldReply=fieldOffer&&!choice.current&&!document&&!video&&!suggestion&&!planning&&message?
      message.trim().replace(/^(?:(?:hey )?(?:kai|kia|mira|aeris|g)[, ]+)?(?:please )?/i,''):''
    const showField=/^(?:yes(?: please)?|ok(?:ay)?|sure|show me|point it out|highlight it|aama|seri)[.!?]*$/i.test(fieldReply)
    const fieldRef=showField||/^fill(?: it| that| this| the field)? (?:with|as) .+/i.test(fieldReply)||
      (fieldShown.current===fieldOffer?.ref&&/^(?:use|put|enter|type) .+/i.test(fieldReply))?fieldOffer?.ref:undefined
    if(fieldOffer&&message&&(!showField||fieldOffer.link)){
      setFieldOffer(undefined)
      if(/^(?:no|no thanks|not now|dismiss|cancel|vendam|venam)[.!?]*$/i.test(fieldReply)){setText('');return}
    }
    if(video && !remote && message && !planning){
      const controller=new AbortController()
      active.current=controller
      setPending(message);setError('');setPhase('Editing video')
      try{
        const response=await fetch('/api/presence/video?instruction='+encodeURIComponent(message.trim()),{
          method:'POST',body:video,signal:controller.signal,headers:{'X-Aeris':'live','Content-Type':'video/mp4'}
        })
        const data=await response.json()
        if(!response.ok)throw new Error(data.detail||'Video processing failed.')
        setLines(old=>[...old.slice(-38),{role:'user',content:message!},{role:'system',content:data.reply}])
        setText('');setVideo(null)
      }catch(e){
        setError(controller.signal.aborted?'Video request stopped.':e instanceof Error?e.message:'Video processing failed.')
      }finally{setPending('');setPhase('Ready')}
      return
    }
    if(message&&routineDraft&&!remote&&!planning&&!document){
      const save=message.trim().match(/^(?:please )?(?:remember|save) (?:that|this|these steps|this workflow|that workflow) as (?:a )?(?:routine )?(.+?)[.!?]*$/i)
      if(save){
        if(!validRoutineName(save[1])){setError('Use a name with 2 to 40 letters, numbers, spaces or hyphens. Start with a letter.');return}
        message='Save routine '+save[1].trim()+': '+routineDraft
        spoken=false // The Windows owner prompt still reviews the exact command.
      }
    }
    if(message&&!planning&&!document){
      const mode=message.toLowerCase().trim().replace(/[.!?]+$/,'').replace(/\bthanglish\b/g,'tanglish')
      if(['speak tanglish','tanglish la pesu','tanglish pesu','speak english','professional mode','friendly mode','automatic style'].includes(mode)){
        const lang=mode.includes('tanglish')?'tanglish':mode.includes('english')?'english':language
        const style=mode==='professional mode'?'professional':mode==='friendly mode'?'friendly':mode==='automatic style'?'auto':register
        preferences(lang,style)
        setText('')
        say(lang==='tanglish'?'Seri, Tanglish-la pesalaam.':style==='professional'?'Understood. I’ll keep it professional.':'Sure, let’s talk.')
        return
      }
      if(/[\u0b80-\u0bff]/.test(message)||/\b(vanakkam|enna|eppadi|irukka|naan|pannu|romba|pesu|sollu|venum|seri|aama)\b/i.test(message))setTanglish(true)
    }
    if(message && suggestion && !planning && !document){
      const webClarification=/^Open [a-z][a-z -]{1,72} website$/i.test(suggestion)&&
        /^(?:(?:no|i meant|i mean|yes)[, ]+)?(?:open )?(?:the )?(?:official )?(?:web ?page|web ?site|site|homepage)[.!?]*$/i.test(message.trim())
      if(webClarification||/^(ஆம்|ஆமா|சரி|aama|seri|sari|yes|yes please|sure|please do|go ahead|do it|okay|ok)[.!?]*$/i.test(message.trim())){
        message=suggestion
        spoken=false
      }else if(/^(இல்லை|வேண்டாம்|vendam|venam|no|no thanks|not now|cancel)[.!?]*$/i.test(message.trim())){
        setText('')
        setError('')
        say(tamil?'Seri, appo enna pesalaam?':formal?'Understood. Is there anything else?':"Okay, I'll leave it there. What's on your mind?")
        return
      }
    }
    if(!home && message && !planning && !document && !choice.current){
      const input=message.toLowerCase().trim().replace(/^(?:(?:hey )?(?:kai|kia|mira|aeris)[, ]+)?(?:please )?/,'').replace(/[.!?]+$/,'')
      if(['wave','wave at me','nod','point left','point right','celebrate'].includes(input)){
        setText('');setError('');reactTo(input==='wave at me'?'wave':input)
        return
      }
      if(desktopMode&&['pause auto','pause automatic mode','pause automation','resume auto','resume automatic mode','resume automation'].includes(input)){
        setText('');await setAuto(input.startsWith('resume'));return
      }
      const walkTamil:Record<string,Motion>={'நட':'walk','உட்காரு':'sit','நில்':'stand',nadakku:'walk',nadanga:'walk',utkaaru:'sit',ukkaru:'sit',nillu:'stand'}
      const pose=Object.prototype.hasOwnProperty.call(poseCommands,input)?poseCommands[input]:Object.prototype.hasOwnProperty.call(walkTamil,input)?walkTamil[input]:null
      const action=pose||(input==='desktop mode'?'float':input==='open chat'?'panel':null)
      const size=/^(?:make (?:yourself|the character) )?(bigger|smaller|normal size)$/.exec(input)?.[1]
      if(size&&desktopMode){
        setText('');await desk(size==='bigger'?'larger':size==='smaller'?'smaller':'normal');return
      }
      if(action&&desktopMode){
        if(action==='run'||action==='walk')setQuick(false)
        setText('');setSuggestion('');setError('')
        await desk(action)
        return
      }
    }
    setPending(lines.at(-1)?.registration?'Registration details':message||'')
    const listening=message===undefined
    const controller=new AbortController()
    const captureId=listening?crypto.randomUUID?.().replace(/-/g,''):''
    if(listening){
      dictation.current=controller
      setStreamPhase('starting')
    }
    const dictationDeadline=listening?window.setTimeout(()=>{
      if(dictation.current===controller)cancelDictation('Dictation timed out. Your draft is unchanged.')
    },45000):undefined
    const stopChecking=captureId?watchMicrophone(captureId,controller.signal,100,true):undefined
    active.current=controller
    setError('')
    setPhase(listening?'Listening':'Thinking')
    reactTo('')
    setSourceCount(null)
    setRun(undefined)
    const activityId=!remote&&!planning&&!listening?crypto.randomUUID?.().replace(/-/g,''):undefined
    let finished=false,timer=0
    async function observe(){
      try{
        const res=await fetch('/api/presence/activity/'+activityId,{signal:controller.signal,cache:'no-store'})
        const data=await res.json()
        if(!finished&&!controller.signal.aborted&&data.phase){
          setActivity(data.phase)
          if(data.desktop&&activityId){
            const label=data.phase==='permission'&& !data.operation?'Waiting for approval':
              data.operation||activityLabels[data.phase]||'Working on the desktop'
            setDesktopJob(job=>({id:activityId,label,stopping:!!data.stopping||!!(job?.id===activityId&&job.stopping)}))
          }else setDesktopJob(undefined)
          if(data.cancel_image&&activityId)setImageJob(activityId)
          if(data.workflow)setRun(data.workflow)
          if(Number.isInteger(data.sources))setSourceCount(data.sources)
        }
      }catch{/* Animation is optional when the desktop service is unavailable. */}
      if(!finished&&!controller.signal.aborted)timer=window.setTimeout(observe,320)
    }
    if(activityId)timer=window.setTimeout(observe,250)
    const history=lines.filter((l,i)=>!l.private && l.role!=='system' && lines[i+1]?.role!=='system' && l.content).slice(-10)
      .map(({role,content})=>({role,content:content.length>4000?Array.from(content).slice(0,3999).join('')+'…':content}))
    try{
      if(preview&&message){
        const response=await fetch('/api/desktop/preview',{method:'POST',headers:{'X-Aeris':'live','Content-Type':'application/json'},body:'{}',signal:controller.signal,cache:'no-store'})
        const data=await response.json()
        if(controller.signal.aborted)return
        if(!response.ok||!data.image)throw Error(data.detail||'No desktop preview was returned.')
        setLines([...lines.filter(l=>!l.private).slice(-38),{role:'user',private:true,content:message},
          {role:'system',private:true,content:'Desktop preview · '+data.width+' × '+data.height,screenPreview:'data:image/jpeg;base64,'+data.image}])
        setText('')
        setSuggestion('')
        setPhase('Ready')
        resumePaused()
        return
      }
      const vision=!fieldInput&&!remote&&!planning&&!document&&message&&cameraQuestion(message,camera.enabled,Date.now()<visualUntil.current)
      visualUntil.current=0
      if(vision&&message){
        clearTimeout(timer)
        setPhase('Checking camera')
        if(camera.enabled)visualRequest.current=controller
        const reply=spoken&&!wakeDetected&&!camera.enabled
          ?'Say Aeris before the camera question to take a fresh frame.'
          :await checkCamera(vision,camera.preview.current,controller.signal,message)
        if(visualRequest.current===controller)visualRequest.current=null
        if(controller.signal.aborted)return
        if(camera.enabled)visualUntil.current=Date.now()+30000
        setPhase('Ready');setText('');setSuggestion('')
        const keep=choice.current&&lines.length?1:0
        setLines([...lines.slice(-36,lines.length-keep),
          {role:'user',content:message,private:true},
          {role:'assistant',name,content:reply,private:true},
          ...lines.slice(lines.length-keep)])
        if(handsFree&&(!nativeTalk||spoken))followUntil.current=Date.now()+30000
        if(vision==='text')discardPaused()
        else playAnswer(reply)
        return
      }
      const drawingRef=!remote&&!planning&&!listening&&!choice.current&&!document&&(lines.at(-1)?.drawing?.token||lines.at(-1)?.drawingRef)||undefined
      const siteRef=!remote&&!planning&&!listening&&!choice.current&&!document&&lines.at(-1)?.sitePreview?.sha256||undefined
      const revising=siteRef&&/^(?:change|set|update|replace|make|turn|undo|revert)\b/i.test(message||'')
      const workbookRequest=/^(?:(?:hey )?(?:kai|kia|mira|aeris|g)[, ]+)?(?:(?:can|could|would) you )?(?:please )?(?:make|prepare|build|create|generate|set up|i need|i want|resume|continue|pick up|go back to|list|show|forget|clear)\b.*\b(?:excel|workbooks?|spreadsheets?|xlsx)\b/i.test(message||'')||
        (!!lines.at(-1)?.workbookRef&&/^(?:add|insert|append|change|update|set|rename)\b/i.test(message||''))
      const memory=!fieldInput&&!workbookRequest&&!revising&&!remote && !planning && /^(?:(?:hey )?(?:kai|mira|aeris|g)[, ]+)?(?:please )?(?:resume|reopen|continue) (?:my )?(?:(?:last|latest|previous) )?(?:saved |browser )?research\b|\b(?:remember|memories|memory|nyabagam|preferences|library|learn|forget document|show document)\b/i.test(message||'')
      const response=await fetch('/api/presence/'+(memory&&!choice.current?'memory-turn':listening?'listen?language='+encodeURIComponent(language):planning?'plan':'turn'),{
        method:'POST',signal:controller.signal,
        headers:{'X-Aeris':'live',...(captureId?{'X-Aeris-Capture':captureId}:{}),'Content-Type':'application/json',...(remote?{Authorization:'Bearer '+key.trim()}:{})},
        body:listening?undefined:JSON.stringify({
          image_brief:!remote&&!planning&&!listening&&!memory&&!choice.current&&!document&&!video&&
            /^Generate (?:an|a 4K) image of /.test(suggestion)&&message!==suggestion?suggestion:undefined,
          activity_id:activityId,field_ref:fieldRef,control_ref:!remote&&!fieldRef&&!document&&!choice.current&&!planning&&!memory&&!listening?controlRef.current:undefined,text:message,library_refs:!remote&&!planning&&!listening&&!choice.current&&!document?lines.at(-1)?.libraryRefs:undefined,library_query:!remote&&!planning&&!listening&&!choice.current&&!document?lines.at(-1)?.libraryQuery:undefined,library_ref:!remote&&!planning&&!listening&&!choice.current&&!document?lines.at(-1)?.libraryRef:undefined,math_ref:!remote&&!planning&&!choice.current&&!document&&!memory?lines.at(-1)?.mathRef:undefined,calculation_ref:!remote&&!planning&&!choice.current&&!document&&!memory?lines.at(-1)?.calculationRef:undefined,workbook_ref:!remote&&!planning&&!choice.current&&!document&&!memory?lines.at(-1)?.workbookRef:undefined,performance_ref:!remote&&!planning&&!listening&&!choice.current&&!document&&!memory?lines.at(-1)?.performanceRef:undefined,report_choice:!remote?lines.at(-1)?.reportChoice:undefined,briefing_ref:!remote&&!planning&&!choice.current&&!document&&!memory?lines.at(-1)?.briefingRef:undefined,download_ref:!remote&&!planning&&!choice.current&&!document&&!memory?lines.at(-1)?.downloadRef:undefined,report_ref:!remote&&!planning&&!choice.current&&!document?lines.at(-1)?.reportRef:undefined,web_ref:!remote&&!planning&&!choice.current&&!document?lines.at(-1)?.webRef:undefined,browser_ref:!remote&&!planning&&!listening&&!choice.current&&!document?lines.at(-1)?.browserRef:undefined,service_ref:!remote&&!planning&&!choice.current&&!document?lines.at(-1)?.serviceRef:undefined,named_source_ref:!remote&&!planning&&!choice.current&&!document?lines.at(-1)?.namedSourceRef:undefined,mail_ref:!remote&&!planning&&!listening&&!choice.current&&!document?lines.at(-1)?.mailRef:undefined,file_search_ref:!remote&&!planning&&!choice.current&&!document?lines.at(-1)?.fileSearch?.ref:undefined,project_search_ref:!remote&&!planning&&!listening&&!choice.current&&!document?lines.at(-1)?.projectSearch?.ref:undefined,last_reply_visible:lines.at(-1)?.role==='assistant'&&!lines.at(-1)?.private,drawing_ref:drawingRef,site_ref:siteRef,choice:choice.current,result_ref:!remote&&lines.length&&!choice.current&&!document&&!planning&&!listening?resultRef.current:undefined,window_ref:!remote&&!choice.current&&!document&&!memory&&!planning&&!listening?windowRef.current:undefined,history,document,person,language,register,conversation_only:spoken,wake_detected:spoken&&wakeDetected&&!remote,camera:camera.enabled?(camera.present?'present':'searching'):'off'})
      })
      if(memory&&[404,405].includes(response.status)) throw new Error('Restart the Windows dashboard to enable personal memory.')
      const data=await response.json()
      if(controller.signal.aborted)return
      if(!response.ok) throw new Error(typeof data.detail==='string'?data.detail:data.reason||'Request failed.')
      setPhase('Ready')
      finished=true
      reactTo(data.reaction||'')
      if(data.aside&&choice.current&&message&&lines.length){
        const waiting=lines[lines.length-1]
        setLines([...lines.slice(0,-1).slice(-36),
          {role:'user',content:message,private:true},
          {role:'assistant',content:data.reply,private:true,name},waiting])
        setText('')
        if(handsFree&&(!nativeTalk||spoken))followUntil.current=Date.now()+30000
        playAnswer(data.reply,data.delivery)
        return
      }
      if(planning){
        setText(data.draft)
        setError('Draft only. Check every step, edit as needed, then press Send.')
      } else if(listening){
        if(typeof data.text!=='string'||!data.text.trim())setError('No words detected. Try again.')
        else if(data.text.length>2000)setError('Dictation too long. Your draft is unchanged.')
        else setText(previous=>previous||data.text)
      } else {
        setRoutineName(null)
        if('report_sharing' in data)setSharingReport(!!data.report_sharing)
        if('table' in data){tableActive.current=!!data.table;setSharingTable(!!data.table?.sharing)}
        windowRef.current=data.window_ref||''
        controlRef.current=data.control_ref||''
        fieldQuestion.current=data.awaiting_field_value?controlRef.current:''
        if(controlRef.current){
          controlUntil.current=Date.now()+90000
          setFieldOffer(undefined)
        }
        resultRef.current=data.result_ref||''
        if(showField&&fieldRef){
          if(data.verified)fieldShown.current=fieldRef
          else setFieldOffer(undefined)
        }
        choice.current=data.choice||''
        const replyWindow=data.choice||data.mail_ref?90000:30000
        if(handsFree&&(!nativeTalk||spoken))followUntil.current=Date.now()+replyWindow
        setSuggestion(data.suggestion||'')
        setLines([...lines.filter(l=>!l.private).slice(-38),{role:'user',private:data.private,content:data.private?(data.saved_tasks?'Saved desktop tasks':['saved_task','agent'].includes(data.input_kind)?message!:data.input_kind==='screen'?'Local screen check':data.input_kind==='diagnostics'?'Aeris diagnostics':data.input_kind==='performance'?'PC performance':data.input_kind==='image'?'Image generation':data.input_kind==='helper'?'New capability':data.input_kind==='calculation'?'Local calculation':data.input_kind==='office'?'Office export':data.input_kind==='comparison'?'Document comparison':data.input_kind==='downloads'?'Downloads':data.input_kind==='automation_report'?'Automation report':data.input_kind==='table'?'Table question':data.input_kind==='schedule'?'Routine schedule':data.input_kind==='library'?'Document library':data.input_kind==='window'?'Window selection':data.input_kind==='typing'?'Text entry':data.input_kind==='browser'?'Aeris browser':data.input_kind==='project'?'Project memory':'Personal memory'):message!},{private:data.private,role:data.kind==='chat'?'assistant':'system',content:data.reply,libraryQuery:remote?undefined:data.library_query,libraryWorkbook:!remote&&data.library_workbook,librarySheets:remote?undefined:data.library_sheets,libraryRefs:remote?undefined:data.library_refs,libraryChoices:remote?undefined:data.library_choices,libraryRef:remote?undefined:data.library_ref,savedTasks:remote?undefined:data.saved_tasks,canDefer:!remote&&data.can_defer,artwork:remote?undefined:data.artwork,drawingRef:data.drawing_ref,drawing:remote?undefined:data.drawing,table:remote?undefined:data.table,agents:remote?undefined:data.agents,reportDevices:remote?undefined:data.report_devices,workbookHasRows:!remote&&data.workbook_has_rows,calculationRef:remote?undefined:data.calculation_ref,mathRef:remote?undefined:data.math_ref,workbookRef:remote?undefined:data.workbook_ref,performanceRef:remote?undefined:data.performance_ref,reportChoice:remote?undefined:data.report_choice,briefingRef:remote?undefined:data.briefing_ref,downloadRef:remote?undefined:data.download_ref,reportRef:remote?undefined:data.report_ref,savedResearch:remote?undefined:data.saved_research,prices:remote?undefined:data.prices,registration:remote?undefined:data.registration,webRef:remote?undefined:data.web_ref,browserRef:remote?undefined:data.browser_ref,sourceCount:data.source_count,browserOpen:!remote&&data.browser_open,canPreview:!remote&&data.can_preview_react,reactReplay:!remote&&data.react_replay,pdfToken:!remote&&data.verified?data.pdf_token:undefined,pdfPreviews:!remote&&data.verified?data.pdf_previews:undefined,reactPreviews:!remote&&data.react_previews,agentProfile:remote?undefined:data.agent_profile,networkOptions:remote?undefined:data.network_options,serviceRef:remote?undefined:data.service_ref,serviceChecked:!!data.service_checks?.length,namedSourceRef:remote?undefined:data.named_source_ref,moreMatches:!remote&&data.more_matches,mailRef:!remote&&data.mail_ref,fileSearch:!remote&&data.file_search,projectSearch:!remote&&data.project_search,projectChoices:!remote&&data.project_choices,inspectRecent:!remote&&data.inspect_recent,repairAction:!remote&&data.repair_action,testRecent:!remote&&data.test_recent,workflow:data.workflow,buildWatch:!remote&&data.build_watch,research:!remote?data.research:undefined,sitePreview:!remote&&data.verified?data.sitePreview:undefined,routineDraft:!remote&&data.verified?data.routine_draft:undefined,choices:data.choice?data.choices:undefined,name,delivery:data.delivery}])
        setDocument('')
        setText('')
        const prompt=/^chrome-[a-f0-9]{32}$/.test(choice.current)&&!remote?
          {token:choice.current,controller:new AbortController()}:null
        profilePrompt.current=prompt
        if(data.spoken_summary)playAnswer(data.spoken_summary,data.delivery,prompt?.controller.signal,replyWindow)
        else if(!data.silent)playAnswer(data.reply,data.delivery,prompt?.controller.signal,replyWindow)
        else resumePaused()
      }
    }catch(e){
      if(!controller.signal.aborted){
        reactTo('')
        setPhase('Ready')
        if(!resumePaused()&&spoken&&!nativeTalk)endTalk()
        setError(e instanceof Error?e.message:'Connection failed.')
      }
    }finally{
      clearTimeout(dictationDeadline)
      if(dictation.current===controller)dictation.current=null
      stopChecking?.()
      finished=true
      clearTimeout(timer)
      if(active.current===controller){
        setRun(undefined)
        setDesktopJob(undefined)
        if(controller.signal.aborted)setActivity('')
        setPending('')
        setImageJob('')
        setStoppingImage('')
      }
    }
  }

  function toggleTalk(){
    if(handsFree){endTalk();return}
    if(nativeTalk){voiceHost.aerisVoiceHost='requested';setVoice(true);setError('');return}
    setVoice(true);setError('');localStorage.setItem(listenKey,'on');setStandby(false);followUntil.current=Date.now()+30000;greeted.current=true;setHandsFree(true)
    if(!suggestion)say(tamil?(formal?'Vanakkam. Innaiku ungalukku enna help venum?':'Vanakkam! Eppadi irukka?'):formal?'Hello. What would you like to work on?':"Hi, I'm "+name+". How's your day going?")
  }

  const disabled=busy||!text.trim()||(remote&&!key.trim())
  const quickChoices=quick&&choice.current&&!pending?lines.at(-1)?.choices:undefined
  const avatarMood=tone==='auto'?mood:tone
  const chatOpen=home&&!!(lines.length||pending)
  const micLabel=streamPhase==='checking'?'Checking microphone…':streamPhase==='transcribing'?'Transcribing…':streamReady?'Listening':'Starting microphone…'
  const displayPhase=phase==='Listening'?micLabel:phase
  const orbStatus=<div className="orb-status">
        <span role="status">{canListen?(micFault?'Waiting for microphone…':streamReady&&standby?'Listening · Say Aeris':micLabel):
          playing||phase==='Listening'?displayPhase:progress||activityLabels[activity]||(busy?phase:handsFree?'Listening paused':name+' · Ready')}</span>
        {playing&&<button onClick={stop}><Square/> Stop</button>}
        {speechPaused&&!busy&&<button onClick={continueSpeech} title="Say Aeris, continue">Resume speech</button>}

      </div>
  const tvButton=<button type="button" disabled={remote&&!key.trim()} title={remote&&!key.trim()?'Enter the pairing key first':'TV remote and screen sharing'} aria-label="TV remote" onClick={()=>openTV(async (text,signal)=>{
    const res=await fetch('/api/presence/turn',{method:'POST',signal,headers:{'Content-Type':'application/json','X-Aeris':'live',...(remote?{Authorization:'Bearer '+key.trim()}:{})},body:JSON.stringify({text})})
    const data=await res.json()
    if(!res.ok)throw Error(data.detail||'Check the TV connection.')
    return data
  },remote)}><Tv/>TV</button>
  const orbActions=<div className="orb-actions">
        {tvButton}
        <button title="Remember hands-free mode here. Say Aeris after a pause, or stop listening to turn off." onClick={toggleTalk} aria-pressed={handsFree} disabled={!handsFree&&(busy||!!text||!!document||!!video)}><AudioLines/>{handsFree?'End talk':'Talk'}</button>
        {!remote&&navigator.userAgent.includes('QtWebEngine')&&<button title="Open Aeris browser (Ctrl+L)" aria-label="Open Aeris browser" disabled={busy||!!text||!!document||!!video} onClick={()=>void request("Open Aeris browser")}><Globe/>Browser</button>}
        <a href="/brain" title="Brain"><Waypoints/>Brain</a>
        <a href="/presence" title="Aeris Live"><PersonStanding/>Aeris Live</a>
        <button aria-label="Speak replies" title={voice?'Mute replies':'Speak replies'} aria-pressed={voice} onClick={()=>{if(playing)stop();setVoice(!voice)}}>{voice?<Volume2/>:<VolumeX/>}<span>{voice?'Replies on':'Replies muted'}</span></button>
      </div>
  return <section className={'live-room' +(home?' orb-home'+(lines.length||pending?' has-chat':''):'')+(compact?' portrait-only':'')+(expanded?' immersive':'')+(floating?' live-float':'')+(desktopMode?' live-native':'')}>
    {home?<div className="orb-dock">
      <div className="orb-center">
      <AerisOrb activity={activity} level={level} phase={busy?displayPhase:canListen&&streamReady&&!micFault?'Listening':'Ready'} problem={!!error&&!error.startsWith('Draft only')}/>
      </div>
      {chatOpen&&orbStatus}
      {chatOpen&&<div className="thread-head">
        <h2 className="sr-only">Conversation</h2>
        {!!lines.length&&<button disabled={busy} aria-label="Clear conversation" title="Clear conversation" onClick={()=>{if(!nativeTalk)endTalk();stop();clearVoiceCache();reactTo('');choice.current='';windowRef.current='';controlRef.current='';resultRef.current='';setRoutineName(null);clearTable();setLines([]);setSuggestion('');setError('')}}><Plus/><span>New chat</span></button>}
      </div>}
    </div>:<div className="live-stage">
      <div className="live-grid"/>
      <div className="live-orbit"/>
      <div className="live-person"><AerisBody activity={error?'error':activity} motion={motion} direction={direction} gaze={camera.gaze} man={person==='man'} phase={phase} level={level} rounding={rounding} mood={avatarMood} full={true}/></div>
      {desktopMode&&<div className="desk-bar">
        <button title="Drag Aeris" aria-label="Drag Aeris" onPointerDown={()=>desk('drag')}><Move/></button>
        <button title={floating?'Open conversation':'Float on desktop'} onClick={()=>desk(floating?'panel':'float')}>{floating?<MessageCircle/>:<Monitor/>}{floating?'':'Float'}</button>
        {<button disabled={busy} title="Identify the current app" onClick={()=>request('What app am I using?')}>{floating?'App':'Current app'}</button>}
        <button className="desk-auto" aria-pressed={automatic} aria-label="Automatic help"
          title={automatic?'Pause automatic movement and check-ins':'Resume automatic help'}
          onClick={()=>setAuto(!automatic)}>{automatic?'Auto':'Paused'}</button>
        <button aria-label="Minimize Aeris"  onClick={()=>desk('hide')}><Minus/></button>
        <button aria-label="Close Aeris" onClick={()=>desk('exit')}><X/></button>
      </div>}
      {floating&&<>
        <div className="desk-body" title="Click to chat · Drag to move" role="button" tabIndex={0}
          aria-label={'Chat with '+name} aria-expanded={quick}
          onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openQuick()}}}
          onPointerDown={e=>{
            if(e.button!==0)return
            e.currentTarget.setPointerCapture(e.pointerId)
            grab.current={x:e.clientX,y:e.clientY}
          }}
          onPointerMove={e=>{
            const start=grab.current
            if(start&&Math.hypot(start.x-e.clientX,start.y-e.clientY)>5){
              grab.current=null
              void desk('drag')
            }
          }}
          onPointerCancel={()=>{grab.current=null}}
          onPointerUp={()=>{if(grab.current)openQuick();grab.current=null}}/>
        {quickChoices?.length?<div className="desk-options" role="group" aria-label="Choose an option">
          <WorkflowProgress run={lines.at(-1)?.workflow}/><strong>{lines.at(-1)?.content.split('\n')[0]}</strong>
          {quickChoices.map((option,i)=><button key={i} type="button" disabled={!!text||busy&&!playing}
            onClick={()=>void request(String(i+1))}><b>{i+1}</b>{option}</button>)}
          {lines.at(-1)?.canDefer&&<button type="button" disabled={!!text||busy} onClick={()=>void request('Save this task for later')}>Save for later</button>}
          <button type="button" disabled={!!text||busy&&!playing} onClick={()=>void request('cancel')}>Cancel</button>
        </div>:(bubble||error||fieldOffer||busy||quick&&choice.current)&&<button className="desk-bubble" onClick={()=>playing?stop():openQuick()}>{(quick&&bubble&&error.startsWith('Local speech')?bubble:error)||progress||bubble||fieldOffer?.message||(quick&&choice.current?lines.at(-1)?.content:phase)}</button>}
        {quick?<form className="desk-quick" onSubmit={e=>{
          e.preventDefault()
          if(!disabled)void request(text)
          quickInput.current?.focus()
        }}>
          <input ref={quickInput} value={text} maxLength={2000} placeholder={'Ask '+name+'…'} aria-label={'Message '+name}
            autoComplete="off" onChange={e=>setText(e.target.value)}
            onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();setQuick(false)}}}/>
          {playing?<button type="button" aria-label="Stop speaking" onClick={stop}><Square size={14}/></button>:
            <button aria-label="Send message" type="submit" disabled={disabled}><ArrowUp size={17}/></button>}
          <button type="button" aria-label="Close quick chat" onClick={()=>setQuick(false)}><X size={15}/></button>
        </form>:<div className="desk-controls">
          <button className={automatic?'auto-character':''} title="Switch character"  disabled={busy} onClick={()=>choosePerson(person==='man'?'woman':'man')}>{name}</button>
          <button title="Quick chat" aria-label="Open chat" onClick={openQuick}><MessageCircle/></button>
          <button title={handsFree?'End talk':'Talk'} aria-pressed={handsFree} disabled={!handsFree&&(busy||!!text||!!document)} onClick={toggleTalk}><Mic/></button>
        </div>}
      </>}
      <div className="live-tools">
        <span className="live-status"><i/>{displayPhase}</span>
        <select className="live-character" disabled={busy} aria-label="Avatar and voice" value={person} onChange={e=>choosePerson(e.target.value)}>
          <option value="man">Kai</option><option value="woman">Mira</option>
        </select>

        <button title="Show or hide conversation" aria-label="Show or hide conversation" onClick={()=>setCompact(!compact)}><PanelsTopLeft/></button>
        {!remote && <button title="Toggle focus view" aria-label="Toggle focus view" onClick={()=>setExpanded(!expanded)}>{expanded?<Shrink/>:<Expand/>}</button>}
      </div>
      {!remote&&<div className="live-senses">
        <button aria-pressed={camera.enabled} title="Local face tracking. Stops when hidden." onClick={toggleCamera}>{camera.enabled?<VideoOff/>:<Video/>}{camera.enabled?'Stop camera':'Camera'}</button>
        <button aria-pressed={handsFree} disabled={!handsFree&&(busy||!!document||!!text)} title="Keep listening while visible on this device. Say stop listening to turn off." onClick={toggleTalk}><AudioLines/>{handsFree?'End talk':'Talk'}</button>
        {floating&&nativeTalk&&<div className="desk-sensors">
          {sensorFault&&<span role="status">{sensorFault}</span>}
          <button aria-label={handsFree?'Pause microphone':'Enable microphone'} aria-pressed={handsFree} onClick={toggleTalk}>
            <AudioLines/>{!handsFree?'Off':micFault?'Pause':!canListen?'Wait':streamReady?'Mic':streamPhase==='transcribing'?'STT':'Wait'}
          </button>
          <button aria-label={camera.enabled?'Stop camera':'Enable camera'} aria-pressed={camera.enabled} onClick={toggleCamera}>
            {camera.enabled?<Video/>:<VideoOff/>}{camera.enabled?(camera.fault?'Stop':!camera.ready?'Wait':camera.present?'Face':'Cam'):camera.fault?'Fix':'Off'}
          </button>
        </div>}
        {camera.enabled&&<div className="live-preview"><video autoPlay playsInline muted ref={camera.preview}/>
          {camera.observation.hands.map((hand,i)=><i key={i} style={{left:hand.x*100+'%',top:hand.y*70+'%'}}/>)}
          <small>{camera.observation.face?[camera.observation.face.expression,camera.observation.face.pose].join(' · '):'Looking'}</small>
          {camera.observation.hands.map((hand,i)=><small key={i}>{gestures[hand.gesture]||'Hand'}</small>)}
          {camera.identity&&<small>{camera.identity}</small>}</div>}
      </div>}
      <div className="live-caption">
        <div className="live-waves">{Array.from({length:21},(_,i)=><i key={i} style={{height:5+Math.abs(Math.cos(i*2.7))*15,animationDelay:i*.08+'s',animationPlayState:busy?'running':'paused'}}/>)}</div>
        <h1>{name}</h1>
        <span>{remote?'Paired workspace':'Local assistant'} · {avatarMood}</span>
        {compact && <><p>{error||pending||lines.at(-1)?.content}</p>
        {playing?<button onClick={stop}>Stop speech</button>:!remote&&<button disabled={busy||handsFree||!!text} onClick={()=>{setCompact(false);void request()}}><Mic/> Dictate</button>}</>}
      </div>
    </div>}
    <div className="live-panel">
      {home&&!chatOpen&&orbStatus}
      <header><div><small>{remote?'COMPANION':'AERIS LIVE'}</small><h2>Conversation</h2></div>
        <button aria-label="Clear session" title="Clear session" disabled={busy} onClick={()=>{setSuggestion('');if(!nativeTalk)endTalk();choice.current='';windowRef.current='';controlRef.current='';resultRef.current='';setRoutineName(null);clearTable();setLines([]);setVideo(null);setDocument('');setText('');setError('');setKey('')}}><RotateCcw/></button></header>
      {remote && <input className="live-key" type="password" autoComplete="off" placeholder="Private pairing key" aria-label="Private pairing key" value={key} onChange={e=>setKey(e.target.value)}/>}
      {!remote&&sharingReport&&<div className="live-alert">
        <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Stop sharing report')}>Stop sharing report</button>
      </div>}
      {!remote&&sharingTable&&<div className="live-alert">
        <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Stop sharing table')}>Stop sharing table</button>
      </div>}
      {!remote&&desktopSaved&&!choice.current&&!pending&&!lines.at(-1)?.savedTasks&&<div className="live-alert saved-shortcut">
        <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Show my saved desktop tasks')}>Saved desktop tasks</button>
      </div>}
      {!remote&&desktopPending&&!choice.current&&!pending&&<div className="live-alert">
        <button type="button" disabled={busy||!!text||!!document||!!video}
          onClick={()=>{setDesktopPending(false);void request('Resume my last desktop task')}}>
          Resume paused desktop task
        </button>
      </div>}
      {due.length>0 && <div role="alert" className="live-alert">{due.map(([id,title])=><button key={id} disabled={busy} onClick={()=>setText('Dismiss reminder '+id)}>Reminder #{id} · {title} · Dismiss</button>)}</div>}
      <div ref={scroll} aria-live="polite" className="live-thread" onScroll={e=>{
        const area=e.currentTarget
        setAboveLatest(area.scrollHeight-area.scrollTop-area.clientHeight>50)
      }}>
        {!home&&!lines.length&&!pending&&<div className="live-welcome">
          <Sparkles size={26}/><h3>Hi, I’m {name}.</h3>
          <p>{remote?'What would you like to talk about?':'Type a request, choose a skill or select Talk to start a hands-free conversation.'}</p>
        </div>}
        {lines.map((l,i)=><article key={i} className={l.role}>
          <small>{l.role==='user'?'You':l.role==='system'?'Desktop':l.name||name}
            {home&&!remote&&l.role==='assistant'&&!l.private&&<ProjectNote answer={l.content}
              disabled={busy||!!text||!!document||!!video||!!choice.current} save={note=>void request('Remember for my project: '+note)}/>}
            {home&&l.role!=='user'&&!l.private&&<CopyReply text={l.content}/>}
            {l.role!=='user'&&!l.private&&voice&&<button aria-label="Replay reply" disabled={busy} onClick={()=>{prepare();void speak(l.content,l.delivery)}}><Play/></button>}
          </small><WorkflowProgress run={l.workflow}/>{i===lines.length-1&&l.choices?.length&&choice.current?<>{l.content.split('\n')[0]}
            <div className="live-choices" data-layout={positionLayout(l.choices)} role="group" aria-label="Choose an option">
              {l.choices.map((option,index)=><button data-position={option} key={index} type="button" disabled={(busy&&!playing)||!!text||!!document||!!video} onClick={()=>void request(String(index+1))}>
                <b>{index+1}</b><span>{option}</span>
              </button>)}
              {l.canDefer&&<button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Save this task for later')}>Save for later</button>}
              {!l.choices.includes('Cancel')&&<button type="button" disabled={(busy&&!playing)||!!text||!!document||!!video} onClick={()=>void request('cancel')}>Cancel</button>}
            </div></>:i===lines.length-1&&l.savedTasks?.length&&!remote?
              <SavedTasks tasks={l.savedTasks} disabled={busy||!!text||!!document||!!video||!!choice.current} send={value=>void request(value)}/>
              :i===lines.length-1&&l.prices&&!remote?
              <PriceResults data={l.prices} disabled={busy||!!text||!!document||!!video||!!choice.current}
                send={value=>void request(value)}/>:i===lines.length-1&&l.registration&&!remote?
              <Registration key={l.webRef} data={l.registration} disabled={busy||!!text||!!document||!!video||!!choice.current}
                send={value=>void request(value)}/>:home&&l.role==='assistant'?<ReplyText text={l.content}/>:l.content}
            {i===lines.length-1&&/^(portal|chain)-/.test(choice.current)&&!l.choices?.length&&
              <div className="live-choices"><button type="button" disabled={(busy&&!playing)||!!text||!!document||!!video}
                onClick={()=>void request('cancel')}>Cancel</button></div>}
            {i===lines.length-1&&l.reportRef&&!remote&&<div className="research-actions" role="group" aria-label="Automation report actions">
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>{setText("Ask this report ");composer.current?.focus()}}>Ask this report</button>
              {l.reportRef.startsWith("pdf-")&&<button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>{setText("Ask original PDF ");composer.current?.focus()}}>Ask original PDF</button>}
              {["Word","PowerPoint"].filter(kind=>l.reportRef?.startsWith(kind.toLowerCase()+"-")).map(kind=>
                <button key={kind} type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>{setText("Ask original "+kind+" ");composer.current?.focus()}}>Ask original {kind}</button>)}
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request("Compare with the previous report")}>Compare with previous</button>
              {/^(pdf|word|powerpoint)-/.test(l.reportRef)&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Compare originals")}>Compare originals</button>}
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request("Show the previous report")}>Previous report</button>
              {l.reportDevices?.length?l.reportDevices.map((label,i)=><button key={i} type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Share report with device "+(i+1))}>{label}</button>):
                <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request("Share this report with phone")}>Share with phone</button>}
              <button type="button" disabled={busy} onClick={()=>{setLines(old=>old.filter(line=>!line.private));composer.current?.focus()}}>Close report</button>
              <small>Follow-up questions use this saved report. Close it to return to chat.</small>
            </div>}
            {i===lines.length-1&&l.table&&!remote&&<div className="live-choices" role="group" aria-label="Table analysis">
              {l.table.devices?.length?l.table.devices.map((label,index)=><button key={index} type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Share table with device '+(index+1))}>{label}</button>):l.table.choices.length?l.table.choices.map((label,index)=><button key={index} type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Use sheet number '+(index+1))}>{label}</button>):
                ['Open data report','List sheets','List columns','Count rows','Compare options','Share table with phone'].map(action=><button key={action} type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request(action)}>{action}</button>)}
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Forget this spreadsheet')}>Forget table</button>
            </div>}
            {i===lines.length-1&&!remote&&l.agentProfile&&(l.agentProfile.name||l.agentProfile.names.length>0)&&<div className="live-choices" role="group" aria-label="Report agent">
              {l.agentProfile.names.map(agent=><button key={agent} type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Inspect agent '+agent)}>Inspect {agent}</button>)}
              {l.agentProfile.name&&['Run','Benchmark','Inspect'].map(task=><button key={task} type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request(task+' agent '+l.agentProfile!.name)}>{task} {l.agentProfile!.name}</button>)}
              {l.agentProfile.versions.map(version=><button key={version} type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Restore agent '+l.agentProfile!.name+' version '+version)}>Restore v{version}</button>)}
            </div>}
            {i===lines.length-1&&!!l.agents?.length&&<div className="live-choices" role="group" aria-label="Agent report">
              {l.agents.some(check=>!check.verified)&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request(l.briefingRef?'Retry failed checks':'Team briefing on '+l.agents!.filter(c=>!c.verified).flatMap(c=>c.sources).join(' and '))}>Retry failed checks</button>}
              {l.briefingRef&&l.agents.every(c=>c.verified)&&['Word','PDF'].map(format=>
                <button key={format} type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>void request('Save this briefing as '+format)}>Save as {format}</button>)}
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Show agent history')}>Agent history</button>
            </div>}
            {i===lines.length-1&&!remote&&l.savedResearch?.length&&<div className="research-actions" role="group" aria-label="Saved comparisons">
              {l.savedResearch.map(id=><button key={id} type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Resume research #"+id)}>Resume #{id}</button>)}
            </div>}
            {i===lines.length-1&&!remote&&l.browserRef&&<div className="research-actions" role="group" aria-label="Browser sources">
              <button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>{setText("Ask these sources ");composer.current?.focus()}}>Ask these sources</button>
              {(l.sourceCount??0)>1&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Do these sources agree?")}>Check agreement</button>}
              <button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Recheck these sources")}>Check for changes</button>
              <button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Save these sources to my library")}>Save excerpts to my library</button>
              {['Word','PowerPoint'].map(format=><button key={format} type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Save this research as a "+format+" on my desktop")}>Save {format} to Desktop</button>)}
              <small>Available for 10 minutes</small>
            </div>}
            {i===lines.length-1&&!remote&&l.browserOpen&&<div className="live-choices" role="group" aria-label="Browser actions">
              {['Read this page','Summarize this page','List links on this page','List controls on this page','Hide Aeris browser'].map(action=>
                <button key={action} type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request(action)}>{action}</button>)}
            </div>}
            {!remote&&l.pdfPreviews&&<div className="drawing-result react-preview"><div>
              {l.pdfPreviews.map(view=><DrawingImage key={view.page} src={'data:image/jpeg;base64,'+view.image}
                label={'PDF page '+view.page} caption={'Page '+view.page}/>)}
            </div></div>}
            {!remote&&i===lines.length-1&&l.workbookRef&&/^[a-f0-9]{32}$/.test(l.workbookRef)&&<div className="live-choices">
              <button type="button" disabled={busy||!!text||!!document||!!video||!!choice.current}
                onClick={()=>void request('Open this workbook')}>Open workbook</button>
              <button type="button" disabled={busy||!!text||!!document||!!video||!!choice.current}
                onClick={()=>void request('Show workbook versions')}>Versions</button>
              {l.workbookHasRows&&<button type="button" disabled={busy||!!text||!!document||!!video||!!choice.current}
                onClick={()=>void request('Create a Word report and PowerPoint presentation from this workbook')}>Report and slides</button>}
            </div>}
            {!remote&&l.pdfToken&&/^[a-f0-9]{32}$/.test(l.pdfToken)&&<div className="live-choices">
              <button type="button" disabled={busy||!!text||!!document||!!video||!!choice.current}
                onClick={()=>void request('Open exported PDF #'+l.pdfToken)}>Open PDF</button>
            </div>}
            {!remote&&l.reactPreviews&&<div className="drawing-result react-preview"><div>
              {l.reactPreviews.map(view=><DrawingImage key={view.width} src={'data:image/jpeg;base64,'+view.image}
                label={view.width>600?'Desktop preview':'Phone preview'}
                caption={view.width+' px '+(view.issues.length?'needs attention':'passed')}/>)}
            </div></div>}
            {i===lines.length-1&&!remote&&l.reactReplay&&/^[0-9a-f]{32}$/.test(l.reactReplay)&&<div className="live-choices" role="group" aria-label="Saved interaction">
              <button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Rerun my React test #'+l.reactReplay)}>Rerun interaction</button>
              <button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Forget my React test #'+l.reactReplay)}>Forget test</button>
            </div>}
            {i===lines.length-1&&!remote&&l.reactPreviews?.[0]?.form&&<div className="live-choices">
              <PreviewTest form={l.reactPreviews[0].form} disabled={busy||!!text||!!document||!!video||!!choice.current}
                run={scenario=>void request(scenario)}/>
            </div>}
            {i===lines.length-1&&!remote&&l.networkOptions&&<div className="live-choices" role="group" aria-label="Network help">
              {(l.networkOptions==='platform'?['Remote help for Windows','Remote help for Mac or Linux','Remote help for a phone']:['Check network security','Diagnose my network','Check Ubuntu health','Fix my PC network']).map(label=>
                <button type="button" key={label} disabled={busy||!!text||!!document||!!video} onClick={()=>void request(label)}>{label}</button>)}
            </div>}
            {i===lines.length-1&&!remote&&l.serviceRef&&l.serviceChecked&&<div className="live-choices" role="group" aria-label="Service checks">
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Check again')}>Check again</button>
            </div>}
            {i===lines.length-1&&!remote&&l.namedSourceRef&&<div className="live-choices" role="group" aria-label="Document source">
              {l.moreMatches&&<button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Show more matches')}>Show more matches</button>}
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>{setText('In this document, ');composer.current?.focus()}}>Ask about this file</button>
              <button type="button" disabled={busy||!!text||!!document||!!video}
                title="Find deadlines, action items, decisions, risks, costs and results"
                onClick={()=>void request('Extract deadlines, action items, decisions, risks, costs and results from this document')}>Review key details</button>
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Close source')}>Close source</button>
            </div>}
            {i===lines.length-1&&!remote&&l.fileSearch&&<div className="live-choices" role="group" aria-label="Matching files">
              {Array.from({length:l.fileSearch.count},(_,index)=><button key={index} type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Use file number '+(index+1))}>{l.fileSearch?.label||'Open'} {index+1}</button>)}
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Cancel file search')}>Cancel</button>
            </div>}
            {i===lines.length-1&&!remote&&l.projectSearch&&<div className="live-choices" role="group" aria-label="Project search">
              {l.projectSearch.reviewed&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Link this project')}>Link this project</button>}
              {l.projectSearch.labels.map((label,index)=><button key={index} type="button"
                disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Inspect project number '+(index+1))}>
                <b>{index+1}</b><span>Inspect {label}</span></button>)}
              <button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Cancel project search')}>Cancel</button>
            </div>}
            {i===lines.length-1&&!remote&&!!l.projectChoices?.length&&<div className="live-choices" role="group" aria-label="Saved projects">
              {l.projectChoices.filter(id=>/^[1-9][0-9]{0,18}$/.test(id)).map(id=><button key={id} type="button"
                disabled={busy||!!text||!!document||!!video||!!choice.current}
                onClick={()=>void request('Resume saved project number '+id)}>Resume #{id}</button>)}
            </div>}
            {i===lines.length-1&&(l.inspectRecent||l.testRecent||l.repairAction)&&<div className="live-choices">
              {l.repairAction&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request(l.repairAction!)}>{l.repairAction}</button>}
              {l.inspectRecent&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Inspect my previous project")}>Inspect last project</button>}
              {l.testRecent&&<>
                <button type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>void request("Which tests are affected since my last checkpoint?")}>Find affected tests</button>
                <button type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>void request("Document my previous project")}>Create project guide</button>
                {l.canPreview&&<button type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>void request("Preview my React app")}>Preview React app</button>}
                <button type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>void request("Test my previous project")}>Run project tests</button>
                <button type="button" disabled={busy||!!text||!!document||!!video}
                  onClick={()=>void request("Test and fix my previous project")}>Test and repair a copy</button>
              </>}
            </div>}
            {i===lines.length-1&&l.buildWatch&&buildFeed&&<div className="build-feed" aria-label="Aeris build activity">
              <strong>{!buildFeed.active?'Watch stopped':buildFeed.paused?'Monitoring paused':'Live build activity'}</strong>
              {buildFeed.events.map((event,n)=><div key={n}><time>{event.time}</time>{event.message}</div>)}
              {buildFeed.active&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Stop watching Codex")}>Stop watching</button>}
            </div>}
            {l.research&&<div className="research-actions">
              {l.research.history.map((id,index)=><button type="button" key={id} disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Show "+id)}>Open report {index+1}</button>)}
              {l.research.save&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request("Save "+l.research!.save+" to my library")}>Save source excerpts to my library</button>}
            </div>}
            {l.screenPreview&&<div className="drawing-result react-preview">
              <DrawingImage src={l.screenPreview} label="Desktop preview" caption="One local capture. No file saved."/>
              <button type="button" onClick={()=>setLines(rows=>rows.filter(row=>row!==l))}>Clear preview</button>
            </div>}
            {l.artwork&&<div className="drawing-result react-preview">
              <DrawingImage src={l.artwork.preview} label="Generated image" caption={l.artwork.label}/>
              {l.artwork.file&&<div className="drawing-edits" role="group" aria-label="Show image in File Explorer">
                <button type="button" disabled={busy} onClick={()=>void showImageFile(l.artwork!.file!)}>{l.artwork.original?'Show 4K in folder':'Show in folder'}</button>
                {l.artwork.original&&<button type="button" disabled={busy} onClick={()=>void showImageFile(l.artwork!.original!)}>Show original in folder</button>}
              </div>}
            </div>}
            {l.drawing&&<figure className="drawing-result">
              <figcaption>{l.drawing.source} · {l.drawing.paths} paths</figcaption>
              <div>
                <DrawingImage src={l.drawing.reference} label="Drawing reference"
                  caption={l.drawing.revised?'Previous drawing':l.drawing.source.startsWith('Your selected')?'Reference image':'Construction plan'}/>
                <DrawingImage src={l.drawing.output} label="Finished drawing"
                  caption={`Final drawing · ${l.drawing.width} × ${l.drawing.height}`}/>
              </div>
              {l.drawing.token&&i===lines.length-1&&!remote&&<div className="drawing-edits" role="group" aria-label="Edit drawing">
                {['Mirror it','Rotate it right',...(l.drawing.undo?['Undo last edit']:[])].map(edit=>
                  <button type="button" key={edit} disabled={busy||!!text||!!document||!!video} onClick={()=>void request(edit)}>{edit}</button>)}
                <span>Or say “make it blue”</span>
              </div>}
            </figure>}
            {l.sitePreview&&<SitePreview page={l.sitePreview}/>}
            {l.sitePreview&&i===lines.length-1&&!remote&&<div className="live-choices" role="group" aria-label="Revise website">
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>{
                setText('Change the headline to ')
                requestAnimationFrame(()=>composer.current?.focus())
              }}>Edit headline</button>
              <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>{
                setText('Change the theme to ')
                requestAnimationFrame(()=>composer.current?.focus())
              }}>Change theme</button>
              {!l.sitePreview.bundle&&l.sitePreview.checks.every(c=>c.faq)&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Split it into three pages')}>Split into three pages</button>}
              {l.sitePreview.revision&&<button type="button" disabled={busy||!!text||!!document||!!video}
                onClick={()=>void request('Undo last website edit')}>Undo website edit</button>}
            </div>}
          {i===lines.length-1&&routineDraft&&!remote&&!pending&&<div className="routine-review">
            {routineName===null?<button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>setRoutineName('')}>Save as routine</button>:<>
              <p>{routineDraft}</p>
              <label>Routine name<input autoFocus maxLength={40} value={routineName} placeholder="Preview setup" onChange={e=>setRoutineName(e.target.value)}
                onKeyDown={e=>{if(e.key==='Escape')setRoutineName(null);if(e.key==='Enter'&&!busy&&!text&&!document&&!video)saveRoutine(routineName)}}/></label>
              <button type="button" disabled={busy||!!text||!!document||!!video||!validRoutineName(routineName)} onClick={()=>saveRoutine(routineName)}>Review and save</button>
              <button type="button" onClick={()=>setRoutineName(null)}>Cancel</button>
            </>}
          </div>}
          {i===lines.length-1&&!remote&&l.libraryRefs&&l.libraryChoices&&<div className="live-choices" role="group" aria-label="Choose a source">
            {l.libraryChoices.map((item,index)=><button key={item.id} type="button" disabled={busy||!!text||!!document||!!video}
              onClick={()=>void request('Use source '+(index+1))}>{index+1}. {item.title}</button>)}
            <button type="button" disabled={busy} onClick={()=>setLines(old=>old.filter(line=>!line.private))}>Close sources</button>
          </div>}
          {i===lines.length-1&&!remote&&l.libraryRef&&<div className="live-choices" role="group" aria-label="Saved document">
            {l.libraryWorkbook&&<button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>void request('Create a report from this workbook')}>Save local HTML report</button>}
            {l.librarySheets?.map(sheet=><button key={sheet.number} type="button" disabled={busy||!!text||!!document||!!video}
              onClick={()=>void request('Use saved sheet number '+sheet.number)}>Use {sheet.name}</button>)}
            <button type="button" disabled={busy||!!text||!!document||!!video} onClick={()=>{setText('In this document, ');composer.current?.focus()}}>Ask document #{l.libraryRef.split('.')[0]}</button>
            <button type="button" disabled={busy} onClick={()=>{setLines(old=>old.filter(line=>!line.private));composer.current?.focus()}}>Close document</button>
          </div>}
          </article>)}
        {pending&&<article className="user">{pending}</article>}
        {pending&&desktopJob&&!imageJob&&<article className="system image-progress" role="status">
          <span>{desktopJob.stopping?'Stopping at the next checkpoint…':desktopJob.label}</span>
          <button type="button" disabled={desktopJob.stopping} onClick={stopTask}><Square size={12}/> Stop task</button>
        </article>}
        {pending&&imageJob&&<article className="system image-progress" role="status">
          <span>{stoppingImage?'Cancelling…':activity==='saving'?'Checking the saved image…':activity==='verification'?'Checking the image…':'Generating in Aeris Cloud…'}</span>
          <button type="button" disabled={!!stoppingImage} onClick={cancelImage}><Square size={12}/> Cancel image</button>
        </article>}
        {pending&&/^(?:open (?:ms )?paint (?:and |then )?)?(draw|sketch|paint)\s/i.test(pending)&&
          <article role="status" className="system">Preparing your drawing…</article>}
        {!home&&pending&&progress&&<article className="system" role="status">{progress}</article>}
      </div>
      {chatOpen&&aboveLatest&&<button type="button" className="latest-reply" onClick={()=>scroll.current?.scrollTo({top:scroll.current.scrollHeight})}><ArrowDown/>Latest</button>}
      {fieldOffer&&!suggestion&&!document&&!choice.current&&<div className="live-suggestion" role="status">
        <span><strong>{name} · {fieldOffer.host}</strong> {fieldOffer.message} {!fieldOffer.link&&'Say “fill it with” and the value.'}</span>
        <button disabled={busy} onClick={()=>request(fieldOffer.link?'Yes':'Show me')}>{fieldOffer.link?'Open link':'Show me'}</button>
        <button onClick={()=>setFieldOffer(undefined)}>Not now</button>
      </div>}
      {suggestion&&<div className="live-suggestion">
        <span>{suggestion}</span>
        <button disabled={busy} onClick={()=>request('Yes')}>Yes</button>
        <button disabled={busy} onClick={()=>request('No')}>No thanks</button>
      </div>}
      {desktopMode&&category==='Desktop'&&<div className="live-actions">
        {['Summarize this window','Minimize window','Maximize window','Restore window','Snap window left','Snap window right'].map(x=><button key={x} disabled={busy} onClick={()=>pick(category,x)}>{x}</button>)}
      </div>}
      {editing&&!remote&&<RoutineEditor close={()=>setEditing(false)} draft={command=>{setText(command);setEditing(false)}}/>}
      {showStyle&&<div className="style-sheet">
        <button onClick={()=>setShowStyle(false)} aria-label="Close preferences"><X/></button>
        <h3>Conversation</h3><p>English and Tamil voices run on this PC. Auto adapts delivery to each sentence. Choose Tanglish for Tamil mixed with English.</p>
        {home&&!remote&&<label>Suggest help with forms and links<input type="checkbox" checked={fieldHelp} onChange={e=>{setFieldHelp(e.target.checked);localStorage.setItem('aeris-field-help',e.target.checked?'on':'off')}}/></label>}
        <label>Voice volume {volume}%<input aria-label="Aeris voice volume" type="range" min="40" max="180" step="10" value={volume} onChange={e=>setVolume(Number(e.target.value))}/></label>
        <label>Language<select value={language} onChange={e=>preferences(e.target.value,register)}>
          <option value="auto">Match my language</option><option value="english">English</option><option value="tanglish">Tanglish</option>
        </select></label>
        <label>Style<select value={register} onChange={e=>preferences(language,e.target.value)}>
          <option value="auto">Follow the conversation</option><option value="friendly">Friendly</option><option value="professional">Professional</option>
        </select></label>
        {!remote&&<>
          <h3>Camera</h3>
          <label><input type="checkbox" checked={gesturing} onChange={()=>setGesturing(!gesturing)}/> Gesture controls</label>
          <p>Hold an open palm to quiet speech. In Float, hold a V to walk, a fist to sit or a thumbs-up to stand. Lower your hand between signs.</p>
          <button disabled={!camera.enabled||(!camera.identity&&camera.observation.count!==1)} onClick={camera.remember}>{camera.identity?'Forget my face':'Match my face this session'}</button>
          <p>Turn Camera on and face it alone. Your facial template stays in memory until Camera stops. Matching can be wrong and never grants access.</p>
        </>}
      </div>}
      <div className="live-options">
        <button className="style-toggle" title="Language, style and gestures" onClick={()=>setShowStyle(!showStyle)}>{language==='tanglish'?'Tanglish':'Style'}</button>
        <button title="Speak replies" aria-label="Speak replies" aria-pressed={voice} onClick={()=>{if(playing)stop();setVoice(!voice)}}>{voice?<Volume2/>:<VolumeX/>}</button>
        <select aria-label="Voice expression" value={tone} onChange={e=>setTone(e.target.value as typeof tone)}>
          <option value="auto">Auto expression</option><option value="warm">Warm</option><option value="bright">Bright</option><option value="calm">Calm</option><option value="focused">Focused</option>
        </select>
        {playing&&<button onClick={stop}><Square/> Stop</button>}
        <button disabled={busy} aria-label="Search skills" title="Search skills" onClick={()=>{setFilter('');setFindingSkill(true);skillPicker.current?.showModal();skillPicker.current?.querySelector('input')?.focus()}}><Search/></button>
        <dialog className="skill-finder" aria-label="Find a skill" ref={skillPicker} onClose={()=>setFindingSkill(false)} onClick={e=>{if(e.target===skillPicker.current)skillPicker.current.close()}}>
          <div><Search/><input aria-label="Search all skills" placeholder="Find a skill or action…" value={filter} onChange={e=>setFilter(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&matches.length)pick(matches[0].group,matches[0].command)}}/><button aria-label="Close skill search" onClick={()=>skillPicker.current?.close()}><X/></button></div>
          <section>{matches.map(({group,command})=><button key={group+command} onClick={()=>pick(group,command)}><small>{group}</small>{command}</button>)}
          {!matches.length&&<p>No matching skills. Try a shorter search.</p>}</section>
        </dialog>
        <select aria-label="Skills"  value={category} onChange={e=>setCategory(e.target.value as keyof typeof skills)}>
          {groups.map(k=><option key={k}>{k}</option>)}</select>
      </div>
      <div className="live-actions">{!remote&&category==='Routines'&&<button disabled={busy} onClick={()=>setEditing(true)}>Build workflow</button>}{skills[category].map(x=><button key={x} disabled={busy} onClick={()=>pick(category,x)}>{x}</button>)}</div>
      {sensorFault&&!floating&&<p className="live-alert" role="status">{sensorFault}</p>}
      {error && <p className="live-alert" role="alert">{error}</p>}
      {video && <button className={control} onClick={()=>{
        if(phase==='Editing video')active.current?.abort()
        else setVideo(null)
      }}>{phase==='Editing video'?'Processing locally · Cancel':video.name+' · Remove video'}</button>}
      {document && <button className={control} onClick={()=>setDocument('')}>Text attached · Remove</button>}
      {!remote && /^(?:(?:hey )?(?:kai|kia|mira|aeris|g)[, ]+)?(?:please )?ask (?:groq|cloud ai|the free api)\b/i.test(text.trim()) &&
        <small role="status">Groq free tier · Only this question goes online. Leave out private details. Aeris answers locally if unavailable.</small>}
      <form onSubmit={e=>{e.preventDefault();void request(text)}}>
        <textarea ref={composer} rows={home?1:2} placeholder={home?"Ask Aeris to do something…":"Message "+name+"…"} aria-label="Message Aeris" disabled={busy} value={text} maxLength={2000} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();if(!disabled)void request(text)}}}/>
        <div className="live-compose">
          {!remote&&<button type="button" title="Scan and edit documents" aria-label="Scan and edit documents" disabled={busy||scanning} onClick={openScanner}>Scan</button>}
          <label title={remote?"Attach text":"Attach text or a local MP4"}><Paperclip/><input type="file" aria-label={remote?"Attach text":"Attach text or a local MP4"} className="sr-only" disabled={busy} accept={remote?".txt,.md,.csv,.json":".txt,.md,.csv,.json,.mp4"} onChange={async e=>{
            const file=e.target.files?.[0]; e.target.value=''
            if(!file)return
            setDocument('');setVideo(null)
            if(!remote&&file.name.toLowerCase().endsWith('.mp4')){
              if(!file.size||file.size>1024**3){setError('Choose an MP4 up to 1 GiB or use the Video menu.');return}
              if(!nativeTalk)endTalk();setVideo(file);setSuggestion('');setError('');setCategory('Video')
              if(!text.trim())setText('Edit my video')
              return
            }
            try{
              if(file.size>24000)throw Error()
              const content=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
              if(!content.trim()||content.length>6000)throw Error()
              setDocument(content);setError('')
            }catch{setError('Choose a text file with 1–6,000 characters.')}
          }}/></label>
          {!home&&<button type="button" disabled={disabled||!!document||!!video} onClick={()=>request(text,true)}><Sparkles/> Draft plan</button>}
          {remote&&!!lines.length&&!!navigator.share&&<button type="button" onClick={()=>navigator.share({text:lines[lines.length-1].content}).catch(()=>setError('Sharing cancelled.'))}>Share</button>}
          {home&&<button type="button" title="Find a skill" aria-label="Find a skill" disabled={busy} onClick={()=>{setFilter('');setFindingSkill(true);skillPicker.current?.showModal();skillPicker.current?.querySelector('input')?.focus()}}><Search/></button>}
          {phase==='Listening'?<button type="button" aria-label="Cancel dictation" title="Cancel dictation" onClick={()=>cancelDictation()}><Square/></button>:
           !remote&&<button type="button" aria-label="Dictate locally" title="Dictate locally" disabled={busy||handsFree||!!text} onClick={()=>request()}><Mic/></button>}
          <button className="live-send" aria-label="Send" disabled={disabled}><ArrowUp/></button>
        </div>
      </form>
      {home?orbActions:!floating&&tvButton}
    </div>
  </section>
}
