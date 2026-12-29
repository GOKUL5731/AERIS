import React from 'react'
import {createRoot} from 'react-dom/client'
import AerisBody from '../../frontend/src/components/AerisBody'
let root
const gaze={current:null},level={current:0}
export function show(node,person,motion,full,busy,voice,phase,mood){
  if(!root)root=createRoot(node)
  root.render(<AerisBody key={person} gaze={gaze} level={voice||level} direction={1}
    motion={motion} man={person==='man'} full={full} phase={phase||(busy?'Thinking':'Ready')} mood={mood||"warm"}/>)
}
export function close(){root?.unmount();root=undefined}

