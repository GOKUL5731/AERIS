import React,{useState,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {useLiveVoice} from './src/hooks/useLiveVoice'
import {speechMotion} from './src/hooks/speechMotion'

function VoiceCheck(){
  const [phase,setPhase]=useState('Ready')
  const [error,fail]=useState('')
  const {prepare,stop,speak,level,rounding}=useLiveVoice(setPhase,fail,'','woman','friendly')
  useEffect(()=>{
    Object.assign(window,{readMotion:()=>[level.current,rounding.current],speechMotion})
  },[])
  function play(text:string){prepare();void speak(text)}
  return <>
    <button onClick={()=>play('long')}>start</button>
    <button onClick={()=>play('short')}>replace</button>
    <button onClick={()=>play('quiet')}>silence</button>
    <button onClick={stop}>stop</button>
    <output>{error||phase}</output>
  </>
}
createRoot(document.getElementById('test')!).render(<VoiceCheck/>)