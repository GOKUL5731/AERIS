import {speechMotion} from './speechMotion'
import {useEffect,useRef,useState} from 'react'
import type {Mood} from '../components/AerisBody'

export type VoiceLine={text:string,mood:Mood,language:'english'|'tanglish'|'auto'}

export function useLiveVoice(setPhase:(value:string)=>void,setError:(value:string)=>void,key:string,person:string,register:string){
  type Clip={line:VoiceLine,audio?:AudioBuffer,offset?:number}
  const interrupted=useRef<Clip[]>([])
  const held=useRef<{clips:Clip[],expires:number,timer:number}|null>(null)
  const [speechPaused,setSpeechPaused]=useState(false)
  function releaseSpeech(){
    if(held.current)window.clearTimeout(held.current.timer)
    held.current=null
    setSpeechPaused(false)
  }
  function holdSpeech(){
    const clips=cursor.current?.()??[]
    stop()
    if(!clips.length)return
    held.current={clips,expires:Date.now()+90000,timer:window.setTimeout(releaseSpeech,90000)}
    setSpeechPaused(true)
  }
  function continueSpeech(){
    const saved=held.current
    releaseSpeech()
    if(!saved||saved.expires<=Date.now()||!enabled.current)return
    interrupted.current=saved.clips
    resumePaused()
  }
  const spokenLines=useRef<string[]>([])
  const finishedSpeaking=useRef(false)
  const cursor=useRef<(()=>Clip[])|null>(null)
  function pauseForQuestion(){
    const paused=cursor.current?.()??[]
    resetPlayback()
    interrupted.current=paused
  }
  function discardPaused(){interrupted.current=[]}
  function resumePaused(){
    if(!interrupted.current.length)return false
    if(!enabled.current){discardPaused();return false}
    void speak('',[])
    return true
  }
  const level=useRef(0)
  const rounding=useRef(0)
  const context=useRef<AudioContext|null>(null)
  const playback=useRef<AbortController|null>(null)
  const [tone,setTone]=useState<Mood|'auto'>('auto')
  const [mood,setMood]=useState<Mood>('warm')
  const [voice,updateVoice]=useState(()=>localStorage.getItem('aeris-auto-speak')!=='off')
  const enabled=useRef(voice)
  const [volume,updateVolume]=useState(()=>Math.min(180,Math.max(40,Number(localStorage.getItem('aeris-voice-volume'))||130)))
  const output=useRef<GainNode|null>(null)
  const recent=useRef(new Map<string,AudioBuffer>())
  function setVolume(value:number){
    localStorage.setItem('aeris-voice-volume',String(value))
    updateVolume(value)
    if(output.current)output.current.gain.setTargetAtTime(value/100,output.current.context.currentTime,.015)
  }
  function setVoice(value:boolean){
    enabled.current=value
    localStorage.setItem('aeris-auto-speak',value?'on':'off')
    updateVoice(value)
    if(value)prepare()
    else stop()
  }
  function prepare(){
    if(!enabled.current||!window.AudioContext)return
    try{
      if(!context.current||context.current.state==='closed'){
        const ctx=context.current=new AudioContext()
        const gain=output.current=ctx.createGain()
        gain.gain.value=volume/100
        const limiter=ctx.createDynamicsCompressor()
        limiter.threshold.value=-5;limiter.knee.value=4;limiter.ratio.value=18
        limiter.attack.value=.002;limiter.release.value=.12
        gain.connect(limiter).connect(ctx.destination)
      }
      if(context.current.state!=='running')void context.current.resume().catch(()=>{})
    }catch{setError('Audio output unavailable. Check your playback device.')}
  }
  function wakeCue(){
    if(!enabled.current)return
    prepare()
    const ctx=context.current
    if(!ctx||!output.current||ctx.state==='closed')return
    const note=ctx.createOscillator(), gain=ctx.createGain()
    const start=ctx.currentTime
    note.frequency.setValueAtTime(620,start)
    note.frequency.exponentialRampToValueAtTime(830,start+.09)
    gain.gain.setValueAtTime(0,start)
    gain.gain.linearRampToValueAtTime(.045,start+.012)
    gain.gain.linearRampToValueAtTime(0,start+.115)
    note.connect(gain).connect(output.current)
    note.onended=()=>{note.disconnect();gain.disconnect()}
    note.start(start)
    note.stop(start+.12)
  }
  function stop(){
    releaseSpeech()
    resetPlayback()
  }
  function resetPlayback(){
    finishedSpeaking.current=false
    cursor.current=null
    discardPaused()
    playback.current?.abort()
    playback.current=null
    level.current=rounding.current=0
    setPhase('Ready')
  }
  useEffect(()=>{
    const resume=()=>{
      const ctx=context.current
      if(ctx&&ctx.state!=='running'&&ctx.state!=='closed')void ctx.resume().catch(()=>{})
    }
    window.addEventListener('pointerdown',resume)
    window.addEventListener('keydown',resume)
    return ()=>{
      window.removeEventListener('pointerdown',resume)
      window.removeEventListener('keydown',resume)
      playback.current?.abort();void context.current?.close();context.current=null;output.current=null
      if(held.current)window.clearTimeout(held.current.timer)
      held.current=null
      recent.current.clear()
    }
  },[])
  async function speak(reply:string,delivery?:VoiceLine[],until?:AbortSignal){
    const style=tone!=='auto'?tone:register==='professional'?'focused':/\b(sorry|hard|stress|sad|worry|difficult|declined|unable|unfortunately)\b/i.test(reply)?'calm':
      /!|\b(wonderful|great|congratulations|excellent|excited)\b/i.test(reply)?'bright':
      /CPU|RAM|firewall|Windows/i.test(reply)?'focused':'warm'
    setMood(style)
    if(!enabled.current||until?.aborted)return
    prepare()
    const ctx=context.current
    if(!ctx)return
    playback.current?.abort()
    const control=new AbortController()
    playback.current=control
    const signal=control.signal
    let completed=false
    const cancel=()=>control.abort()
    until?.addEventListener('abort',cancel,{once:true})
    const parts:VoiceLine[]=delivery??(reply.match(/[\s\S]{1,255}(?:\s+|$)|[\s\S]{1,255}/g)||[]).map(text=>({text,mood:style,language:'auto'}))
    finishedSpeaking.current=false
    spokenLines.current=[]
    const clips:Clip[]=[...parts.map(line=>({line})),...interrupted.current]
    discardPaused()
    cursor.current=()=>clips
    const expression=(part:VoiceLine)=>tone==='auto'?part.mood:tone
    setPhase('Preparing voice')
    try{
      if(ctx.state!=='running'){
        await Promise.race([ctx.resume(),new Promise(resolve=>setTimeout(resolve,1500))])
        if(signal.aborted)return
        if(String(ctx.state)!=='running'){setError('Audio is paused. Tap Replay reply to resume.');return}
      }
      const load=async(part:VoiceLine)=>{
        const body=JSON.stringify({text:part.text.trim(),person,mood:expression(part),language:part.language})
        const cached=recent.current.get(body)
        if(cached)return cached
        const response=await fetch('/api/presence/speech',{method:'POST',signal,
          headers:{'Content-Type':'application/json',...(key?{Authorization:'Bearer '+key.trim()}:{})},
          body})
        if(!response.ok)throw Error()
        const audio=await ctx.decodeAudioData(await response.arrayBuffer())
        if(!signal.aborted&&audio.duration<=20){
          const cache=recent.current
          if(cache.size>=8)cache.delete(cache.keys().next().value!)
          cache.set(body,audio)
        }
        return audio
      }
      if(!clips.length)return
      const fetchClip=(clip:Clip)=>clip.audio?Promise.resolve(clip.audio):load(clip.line)
      let next:Promise<AudioBuffer|null>=fetchClip(clips[0]!)
      for(let i=0;i<clips.length;i++){
        const audio=await next
        if(signal.aborted)return
        if(!audio)throw Error()
        const clip=clips[i]!
        const offset=clip.offset??0
        if(i+1<clips.length)next=fetchClip(clips[i+1]!).catch(()=>null)
        setMood(expression(clip.line))
        const source=ctx.createBufferSource()
        source.buffer=audio
        const data=audio.getChannelData(0)
        let energy=0,peak=0
        for(const sample of data){energy+=sample*sample;peak=Math.max(peak,Math.abs(sample))}
        const normalization=ctx.createGain()
        normalization.gain.value=Math.min(6,.145/Math.max(.001,Math.sqrt(energy/data.length)),2/Math.max(.001,peak))
        source.connect(normalization).connect(output.current!)
        const motion=speechMotion(audio.getChannelData(0),audio.sampleRate)
        spokenLines.current=[...spokenLines.current.slice(-2),clip.line.text]
        setPhase('Speaking')
        await new Promise<void>(resolve=>{
          let frame=0
          const started=ctx.currentTime
          cursor.current=()=>{
            const rest=clips.slice(i+1)
            const position=offset+ctx.currentTime-started
            if(audio.duration-position>.18)rest.unshift({line:clip.line,audio,offset:Math.max(0,position-.18)})
            return rest
          }
          function sample(){
            if(signal.aborted||playback.current!==control)return
            const shape=motion(offset+source.context.currentTime-started)
            level.current=shape.jaw
            rounding.current=shape.round
            frame=requestAnimationFrame(sample)
          }
          function finish(){
            source.onended=null
            source.disconnect();normalization.disconnect()
            cancelAnimationFrame(frame)
            if(playback.current===control)level.current=rounding.current=0
            signal.removeEventListener('abort',halt)
            resolve()
          }
          function halt(){
            source.stop()
            finish()
          }
          source.onended=finish
          source.start(started,offset)
          signal.addEventListener('abort',halt,{once:true})
          sample()
        })
        if(signal.aborted)return
        cursor.current=()=>clips.slice(i+1)
      }
      completed=true
    }catch{
      if(!signal.aborted)setError('Local speech unavailable. Check the voice model or replay the reply.')
    }finally{until?.removeEventListener('abort',cancel);if(playback.current===control){resetPlayback();finishedSpeaking.current=completed}}
  }
  return {wakeCue,finishedSpeaking,spokenLines,level,rounding,voice,setVoice,volume,setVolume,clearVoiceCache:()=>recent.current.clear(),mood,tone,setTone,prepare,stop,speak,pauseForQuestion,discardPaused,resumePaused,holdSpeech,continueSpeech,releaseSpeech,speechPaused}
}

