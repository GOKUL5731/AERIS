// Each band is a set of lit circuit traces on a tilted spherical shell.
// Geometry is generated once. The same strands stay attached as the shell rotates.
const tau=2*Math.PI
let seed=2087
function random(){seed=seed*16807%2147483647;return seed/2147483647}
const bands=Array.from({length:64},(_,index)=>{
 const outer=index<17
 const core=index>=56
 const radius=outer?149+random()*31:core?16+random()*41:79+random()*65
 const axis=outer?.12+random()*.56:random()*Math.PI
 const roll=outer?-.76+random()*.65:random()*tau
 const segments=Array.from({length:outer?11:8},()=>{
  const start=random()*tau
  const length=.035+random()**2*(outer?.64:1.4)
  const step=outer&&random()<.28
  const teeth=random()>.73
  const points=[]
  const count=Math.ceil(length*42)
  for(let k=0;k<=count;k++){
   const ang=start+length*k/count
   const r=radius+(step&&k>count*.64?13:0)
   const x=r*Math.cos(ang), y=r*Math.sin(ang)*Math.cos(axis)
   points.push([x*Math.cos(roll)-y*Math.sin(roll),x*Math.sin(roll)+y*Math.cos(roll),r*Math.sin(ang)*Math.sin(axis)])
  }
  return {points,teeth,weight:.41+random()**4*1.8,intensity:.17+random()**2*.73,flash:random()*tau}
 })
 return {segments,speed:outer?.31:core?-1.24:random()>.34?.51:-.36}
})
const dust=Array.from({length:1080},()=>{
 const a=random()*tau,h=random()*2-1
 const r=random()<.85?118+random()*30:random()*171
 const w=r*Math.sqrt(1-h*h)
 return [Math.cos(a)*w,h*r,Math.sin(a)*w,.35+random()**4*1.65,random()*tau]
})
export function ember(c:CanvasRenderingContext2D,time:number,spin:number,tilt:number,energy:number){
 c.setTransform(2,0,0,2,400,400)
 c.clearRect(-200,-200,400,400)
 c.save()
 c.globalCompositeOperation='lighter'
 const scale=1+energy*.035
 c.scale(scale,scale)
 function haze(r:number,colors:string[]){
  const gradient=c.createRadialGradient(0,0,0,0,0,r)
  colors.forEach((color,i)=>gradient.addColorStop(i/(colors.length-1),color))
  c.fillStyle=gradient;c.fillRect(-r,-r,2*r,2*r)
 }
 haze(197,['#ff80003a','#8a32001f','#96360039','#ff440000'])
 const cos=Math.cos(tilt*.64),sin=Math.sin(tilt*.64)
 for(const band of bands){
  const a=spin*band.speed
  const ca=Math.cos(a),sa=Math.sin(a)
  for(const s of band.segments){
   c.beginPath()
   let depth=0,x=0,y=0
   for(let j=0;j<s.points.length;j++){
    const [u,v,w]=s.points[j]
    const z=w*ca-u*sa
    depth=(v*sin+z*cos)/190
    const d=1/(1-depth*.15)
    x=(u*ca+w*sa)*d;y=(v*cos-z*sin)*d
    c.lineTo(x,y)
    if(j===0&&s.teeth){
     const f=.84+.09*Math.cos(s.flash)
     c.moveTo(x*f,y*f);c.lineTo(x,y)
    }
    if(s.teeth&&j%2===0){
     const f=1.035+.026*Math.sin(j)
     c.lineTo(x*f,y*f);c.moveTo(x,y)
    }
   }
   const light=s.intensity*(.83+depth*.42+.22*Math.sin(time*1.4+s.flash))
   c.strokeStyle=depth>0?'#ffac31':'#ed5e0c'
   c.lineWidth=s.weight;c.globalAlpha=Math.min(1,light);c.stroke()
   if(light>.47){
    c.lineWidth=s.weight+3;c.globalAlpha=.13;c.stroke()
    c.globalAlpha=.89;c.fillStyle='#ffcc54';c.fillRect(x-1,y-1,2,2)
   }
  }
 }
 const a=spin*.55,ca=Math.cos(a),sa=Math.sin(a)
 for(const [u,v,w,size,phase] of dust){
  const z=w*ca-u*sa
  const x=u*ca+w*sa,y=v*cos-z*sin
  c.fillStyle=z>0?'#ffbd45':'#ff6d0a'
  c.globalAlpha=.4+.29*Math.sin(time*2+phase)+.18*z/180
  c.fillRect(x,y,size,size)
 }
 c.globalAlpha=1
 for(let i=0;i<9;i++){
  c.beginPath()
  const t=spin*(i%2?1:-1)+i*1.73
  c.ellipse(0,0,47+10*i,13+5*i,.55*Math.sin(i+time*.21),t,t+2.35)
  c.strokeStyle=i<4?'#ffc545a9':'#ff892763';c.lineWidth=i%3===0?1.6:.64;c.stroke()
 }
 const pulse=1+Math.sin(time*2.5)*.06+energy*.4
 haze(53*pulse,['#ffcd69ae','#ff941645','#fc4b0000'])
 for(let k=0;k<7;k++){
  const t=spin*(k%2?-1:1)+k*1.4
  c.beginPath();c.arc(0,0,8+k*2.6,t,t+3.8)
  c.lineWidth=1.6;c.strokeStyle='#ffbf49d4';c.stroke()
 }
 haze(16*pulse,['#fff','#ffe37f','#ff810000'])
 const flare=c.createLinearGradient(-174,0,174,0)
 flare.addColorStop(0,'#ff650000');flare.addColorStop(.5,'#fff9a3');flare.addColorStop(1,'#ff860000')
 c.fillStyle=flare;c.fillRect(-174,-.7,348,1.4)
 c.globalAlpha=.13;c.fillRect(-174,-3,348,6)
 c.restore()
}
