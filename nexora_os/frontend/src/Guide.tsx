import React,{useRef,useState,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import AerisBody from './components/AerisBody'

type Mark={x:number,y:number,w:number,h:number,label:string,man:boolean,id:string}
declare global { interface Window {aerisMark?:(m:Mark)=>void} }
function Guide(){
 const [mark,show]=useState<Mark>()
 const gaze=useRef(null),level=useRef(0)
 useEffect(()=>{window.aerisMark=show;return ()=>{delete window.aerisMark}},[])
 if(!mark)return null
 const {x,y,w,h,label,man}=mark
 const right=x+w/2<innerWidth/2,sign=right?1:-1
 const clamp=(v:number,max:number)=>Math.max(0,Math.min(v,max))
 const cy=clamp(y+h/2-122,innerHeight-248)
 const edge=right?x+w+6:x-6
 const cx=clamp(edge+(right?92:-272),innerWidth-180)
 const tx=cx+(right?46:134),ty=cy+104
 const ey=clamp(y+h/2,innerHeight)
 return <>
  <div key={mark.id} className="person" style={{left:cx,top:cy,width:180,height:248}}>
   <AerisBody activity={right?'point left':'point right'} motion="stand" direction={-sign} gaze={gaze} man={man} phase="Ready" mood="focused" level={level} full/>
  </div>
  <svg aria-hidden="true">
    <rect x={x-4} y={y-4} width={w+8} height={h+8} rx={8} fill="#ff9f2714" stroke="#361707" strokeWidth={5}/>
    <rect x={x-4} y={y-4} width={w+8} height={h+8} rx={8} fill="none" stroke="#ffb34e" strokeWidth={3}/>
    {['#311506','#ffae40'].map((stroke,i)=><path key={stroke} d={'M'+tx+' '+ty+' Q'+(edge+sign*65)+' '+ey+' '+edge+' '+ey+' m'+(sign*13)+' -8 l'+(-sign*13)+' 8 l'+(sign*13)+' 8'} fill="none" stroke={stroke} strokeWidth={i?3:6} strokeLinecap="round" strokeLinejoin="round"/>)}
  </svg>
  <div className="tag" data-mark={mark.id} style={{left:clamp(x,innerWidth-226),top:y>46?y-43:clamp(y+h+11,innerHeight-38)}}>{label}</div>
 </>
}
createRoot(document.getElementById('guide')!).render(<Guide/>)
