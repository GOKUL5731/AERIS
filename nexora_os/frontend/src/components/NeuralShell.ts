// Persistent branching filaments in world space. Events change their light and speed.
export type Signal='idle'|'listen'|'think'|'speak'|'plan'|'memory'|'action'|'verify'|'attention'|'error'
export function signalFor(phase:string,topic:string,status:string):Signal{
 if(/speaking/i.test(phase))return 'speak'
 if(/listening/i.test(phase))return 'listen'
 if(/fail|error|denied|blocked|unverified/.test(topic+' '+status))return 'error'
 if(/permission|waiting/.test(topic))return 'attention'
 if(/verif|completed|success/.test(topic))return 'verify'
 if(/memory|recall|learn/.test(topic))return 'memory'
 if(/plan|route|intent|comparison|research/.test(topic))return 'plan'
 if(/action|execution|document|saving|tool|workflow|agent.step/.test(topic)||phase==='Editing video')return 'action'
 if(/model|intake|infer|reason/.test(topic)||phase!=='Ready')return 'think'
 return 'idle'
}
export const energy:Record<Signal,number>={idle:0,listen:.28,think:.57,speak:.32,plan:.52,memory:.42,action:.72,verify:.88,attention:.28,error:.43}
const τ=Math.PI*2
let seed=9427
const rand=()=> (seed=seed*16807%2147483647)/2147483647
const branches=Array.from({length:64},(_,i)=>{
 const h=1-2*(i+.5)/64, r=Math.sqrt(1-h*h), a=i*2.399963
 const nodes:{x:number,y:number,z:number,parent:number}[]=[]
 for(let j=0;j<31;j++){
  const parent=j===0?-1:(j-1)>>1
  const prev=nodes[parent], dist=j===0?48:22+rand()*12
  const jitter=j===0?0:40
  nodes.push({x:(prev?.x??0)+dist*r*Math.cos(a)+(rand()-.5)*jitter,
   y:(prev?.y??0)+dist*h+(rand()-.5)*jitter,
   z:(prev?.z??0)+dist*r*Math.sin(a)+(rand()-.5)*jitter,parent})
 }
 return {nodes,phase:rand(),positions:new Float32Array(62)}
})
export function drawShell(c:CanvasRenderingContext2D,t:number,spin:number,tilt:number,mode:Signal,level:number,warm:boolean){
 c.save();c.setTransform(2,0,0,2,400,400);c.globalCompositeOperation='lighter'
 const power=energy[mode],a=spin*.44,ca=Math.cos(a),sa=Math.sin(a),ct=Math.cos(tilt),st=Math.sin(tilt)
 const tone=mode==='error'?'#ff2f32':mode==='verify'?'#a4ffbb':mode==='memory'?'#ee8bff':warm?'#ff9945':'#59e5ff'
 const peak=mode==='speak'?Math.min(1,level):power*.35
 c.strokeStyle=tone;c.lineWidth=.55;c.fillStyle=tone
 for(const {nodes,positions:p,phase} of branches){
  const cycle=(phase+t*(.09+power*.45))%1, pulse=mode==='memory'?1-cycle:cycle
  c.beginPath()
  for(let i=0;i<nodes.length;i++){
   const {x,y,z,parent}=nodes[i],depth=z*ca-x*sa
   const d=(.90+.038*peak)/(1-(depth*ct+y*st)/1100)
   p[2*i]=(x*ca+z*sa)*d;p[2*i+1]=(y*ct-depth*st)*d
   if(parent<0)continue
   c.moveTo(p[2*parent],p[2*parent+1]);c.lineTo(p[2*i],p[2*i+1])
  }
  c.globalAlpha=.16+.28*power;c.stroke()
  c.globalAlpha=.46+.4*power
  for(let i=1;i<31;i+=2)c.fillRect(p[i*2]-.65,p[i*2+1]-.65,1.3,1.3)
  const k=1+Math.floor(pulse*4),f=(pulse*4)%1
  c.globalAlpha=.42+.55*power
  for(let i=(1<<k)-1;i<(1<<(k+1))-1;i+=2){
   const j=nodes[i].parent
   const x=p[j*2]*(1-f)+p[i*2]*f,y=p[j*2+1]*(1-f)+p[i*2+1]*f
   c.fillRect(x-1,y-1,1.5+power,1.5+power)
  }
 }
 c.globalCompositeOperation='source-over'
 if(mode!=='idle'){
  c.globalAlpha=.8;c.lineWidth=1.4
  for(let i=0;i<6;i++){
   const angle=t*(mode==='action'?2.6:mode==='plan'?-.95:.45)+i*τ/6
   c.beginPath();c.arc(0,0,181+Math.sin(t*4+i)*2,angle,angle+(mode==='attention'?.16:.64));c.stroke()
  }
  if(mode==='listen'||mode==='speak'){
   c.beginPath()
   for(let i=0;i<=180;i++){
    const phi=i*τ/180,r=166+(mode==='listen'?5:6+peak*17)*Math.sin(phi*17+t*8)*Math.cos(phi*6-t*2)
    c.lineTo(r*Math.cos(phi),r*Math.sin(phi))
   }
   c.stroke()
  }
  if(mode==='verify'||mode==='error'){
   c.globalAlpha=.65;c.lineWidth=2.1;c.beginPath();c.arc(0,0,24+(t*108)%145,0,τ);c.stroke()
  }
 }
 c.restore()
}
