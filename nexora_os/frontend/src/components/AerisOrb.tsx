import {useEffect,useRef,useState} from 'react'
import {ember as renderEmber} from './Ember'

import {useAERIS} from '../context/AERISContext'
import {drawShell,energy,signalFor} from './NeuralShell'

const tau=Math.PI*2
function render(c:CanvasRenderingContext2D,time:number,spin:number,tilt:number,energy:number,ember:boolean){
 if(ember)return renderEmber(c,time,spin,tilt,energy)
 c.setTransform(2,0,0,2,400,400)
 c.clearRect(-200,-200,400,400)
 const glow=(r:number,colors:string[])=>{
  const g=c.createRadialGradient(0,0,0,0,0,r)
  colors.forEach((s,i)=>g.addColorStop(i/(colors.length-1),s))
  c.fillStyle=g;c.fillRect(-r,-r,2*r,2*r)
 }
 const arc=(radius:number,a:number,b:number,width:number,color:string)=>{
  c.strokeStyle=color;c.lineWidth=width;c.beginPath();c.arc(0,0,radius,a,b);c.stroke()
 }
 const ring=(r:number,n:number,phase:number,fraction:number,width:number,color:string)=>{
  for(let i=0;i<n;i++)arc(r,phase+i*tau/n,phase+(i+fraction)*tau/n,width,color)
 }
 glow(195,['#0077c956','#006fb849','#0072bd20','#0050ac00'])
 arc(179,0,tau,.55,'#53cbff52')
 ring(173,120,-time*.035,.15,3,'#83dcffa6')
 ring(173,12,-time*.035,.02,9,'#afecffde')
 ring(161,4,spin*.18,.79,1,'#62ceff9e')
 ring(159,4,spin*.18,.14,4,'#9bf0ff')
 ring(152,32,-spin*.34,.84,6,'#1874a490')
 ring(152,4,-spin*.34,.19,6,'#3ccfff')
 ring(145,5,spin*.31,.38,1.4,'#a8f5ffda')
 ring(137,90,spin*.33,.67,2,'#71efffaa')
 ring(127,3,-spin*.54,.24,2,'#00caff')
 ring(129,3,-spin*.54+1.08,.12,2,'#ffbc5c')
 for(let j=0;j<6;j++){
  const a=j*tau/6+spin*.18
  const x=Math.cos(a)*179,y=Math.sin(a)*179
  c.fillStyle=j%3?'#68daff':'#ffd28e'
  c.beginPath();c.arc(x,y,1.9,0,tau);c.fill()
 }
 c.globalCompositeOperation='lighter'
 c.save()
 c.rotate(-.32+tilt*.29)
 for(let i=0;i<2;i++){
  c.beginPath();c.ellipse(0,0,195,59+i*8,0,0,tau);c.strokeStyle=i?'#46bdff22':'#46bdff68';c.lineWidth=.8;c.stroke()
  const t=time*(i?-.9:.75)+i*2
  for(let k=0;k<35;k++){
   const a=t-k*.012*(i?-1:1)
   c.globalAlpha=(35-k)/35
   c.fillStyle=i?'#42dfff':'#9de6ff'
   c.fillRect(Math.cos(a)*195-1,Math.sin(a)*(59+i*8)-1,2,2)
  }
 }
 c.restore()
 c.globalCompositeOperation='source-over'
 c.save()
 c.rotate(-.2)
 c.scale(1+energy*.035,1+energy*.035)
 glow(111,['#105f8f','#032844','#021122','#03203c','#094160','#078ddd50','#00baff00'])
 c.globalCompositeOperation='lighter'
 // Latitude strands rotate in three dimensions and undulate with interaction.
 const ca=Math.cos(tilt),sa=Math.sin(tilt)
 for(let row=0;row<=50;row++){
  const lat=Math.PI*(row/50-.5)
  const cs=Math.cos(lat),sn=Math.sin(lat)
  c.beginPath()
  for(let k=0;k<=96;k++){
   const t=k*tau/96
   const phi=t+spin
   const r=100+(4+energy*9)*Math.sin(t*4+lat*6+time*1.1)*cs+2*Math.sin(t*7-lat*9)*cs
   const x=r*cs*Math.cos(phi),z=r*cs*Math.sin(phi),y=r*sn
   const d=380/(405-z*ca-y*sa)
   c.lineTo(x*d,(y*ca-z*sa)*d)
  }
  c.lineWidth=row%5===0?.94:.52
  c.strokeStyle=row%5===0?'#45ddffa0':'#32baff75'
  c.stroke()
 }
 for(let i=0;i<490;i++){
  const yy=1-2*i/490
  const rr=Math.sqrt(1-yy*yy)
  const angle=i*2.39996+spin
  const z=rr*Math.sin(angle)
  const depth=z*ca+yy*sa
  const size=depth>0?1.55:.72
  const r=98+Math.sin(i*72+time)*5
  c.fillStyle=depth>0?'#a6faffcf':'#4991ff94'
  c.fillRect(rr*Math.cos(angle)*r,(yy*ca-z*sa)*r,size,size)
 }
 c.restore()
 c.globalCompositeOperation='lighter'
 const pulse=1+.07*Math.sin(time*2.2)+energy*.28
 glow(75*pulse,['#8aeaff','#098aff9b','#005bff44','#0075ff00'])
 for(let i=0;i<4;i++)ring(24+i*6,3+i,spin*(i%2?1:-1),.6,i===1?2:1,'#6bf4ff85')
 glow(23*pulse,['#fff','#baffff','#18cfff8a','#00acff00'])
 const beam=c.createLinearGradient(-155,0,155,0)
 beam.addColorStop(0,'#009fff00');beam.addColorStop(.5,'#a9ffffbf');beam.addColorStop(1,'#009fff00')
 c.fillStyle=beam;c.fillRect(-155,-.5,310,1)
 c.globalCompositeOperation='source-over'
}

export default function AerisOrb({level,phase='Ready',activity='',problem=false}:{activity?:string;level?:{current:number};phase?:string;problem?:boolean}){
 const {events,lowPowerMode}=useAERIS()
 const latest=[...events].reverse().find(item=>item.receivedAt&&item.topic!=='presence.response'&&
   /^(presence|model|memory|execution|goal|workflow|neural|agent|tool|vision|action)\./.test(item.topic))
 const [,refresh]=useState(0)
 const ttl=latest?.receivedAt ? latest.receivedAt+2200-Date.now() : 0
 useEffect(()=>{
  if(!latest?.receivedAt)return
  const timeout=setTimeout(()=>refresh(n=>n+1),Math.max(0,latest.receivedAt+2210-Date.now()))
  return ()=>clearTimeout(timeout)
 },[latest?.receivedAt])
 const status=String((latest?.payload as {status?:string})?.status??'').toLowerCase()
 // Prefer the current conversation over unrelated events from background jobs.
 const topic=activity?'presence.'+activity:ttl>0?latest!.topic:''
 const mode=signalFor(phase,topic,problem?'error':!activity&&ttl>0?status:'')
 const signal=useRef(mode)
 signal.current=mode
 const canvas=useRef<HTMLCanvasElement>(null)
 const [warm,setWarm]=useState(document.documentElement.dataset.theme==='ember')
 const pose=useRef({angle:0,time:0,tilt:.28,power:0})
 const [reduced,setReduced]=useState(false)
 useEffect(()=>{
  const root=document.documentElement
  const motion=matchMedia('(prefers-reduced-motion: reduce)')
  const update=()=>{setReduced(motion.matches||root.classList.contains('os-still'));setWarm(root.dataset.theme==='ember')}
  const observer=new MutationObserver(update)
  observer.observe(root,{attributes:true,attributeFilter:['class','data-theme']})
  update();motion.addEventListener('change',update)
  return ()=>{observer.disconnect();motion.removeEventListener('change',update)}
 },[])
 useEffect(()=>{
  const node=canvas.current!
  const hero=node.closest('section')!
  const ctx=node.getContext('2d')!
  let {angle,time,power,tilt}=pose.current
  let desired=.28,boost=0,last=0,frame=0,drag:number|null=null
  const draw=(now:number)=>{
   const intensity=energy[signal.current]
   if(now-last>=1000/(lowPowerMode?15:30)-1||!last){
    const dt=Math.min((now-last)/1000,.08)
    last=now
    if(!reduced){
     time+=dt;angle+=dt*(.41+power*1.16+boost)
     boost*=.93;power=Math.max(power*.91,level?.current??0,intensity);tilt+=(desired-tilt)*.09
    }
    render(ctx,time,angle,tilt,reduced?intensity:power,warm)
    drawShell(ctx,time,angle,tilt,signal.current,level?.current??0,warm)
    pose.current={time,angle,tilt,power}
   }
   if(!reduced)frame=requestAnimationFrame(draw)
  }
  function move(e:PointerEvent){
   if(reduced)return
   const rect=node.getBoundingClientRect()
   desired=.28+Math.max(-.8,Math.min(.8,(e.clientY-rect.top-rect.height/2)/rect.height*.92))
   if(drag!==null){angle+=(e.clientX-drag)*.015;drag=e.clientX;power=.85}
   else if(e.target===node)power=Math.max(.35,power)
  }
  function start(e:PointerEvent){
   if(reduced)return
   node.setPointerCapture(e.pointerId);drag=e.clientX;power=1;boost=2.5
  }
  function end(){drag=null;desired=.28}
  function react(){power=1;boost=1.4}
  hero.addEventListener('input',react)
  hero.addEventListener('focusin',react)
  hero.addEventListener('pointermove',move)
  hero.addEventListener('pointerleave',end)
  node.addEventListener('pointerdown',start)
  node.addEventListener('lostpointercapture',end)
  draw(performance.now())
  return ()=>{
   cancelAnimationFrame(frame)
   hero.removeEventListener('input',react)
   hero.removeEventListener('focusin',react)
   hero.removeEventListener('pointermove',move)
   hero.removeEventListener('pointerleave',end)
   node.removeEventListener('pointerdown',start)
   node.removeEventListener('lostpointercapture',end)
  }
 },[reduced,warm,lowPowerMode,reduced?mode:null])
 return <canvas className="os-orb" ref={canvas} width={800} height={800} data-signal={mode} role="img" title={"Aeris · "+mode+" · Drag to rotate"} aria-label={"Aeris activity · "+mode}/>
}
