import {useMemo} from 'react'

type V=readonly [number,number,number]
// A visual representation of a functional region, not a model parameter count.
export function NeuralRegion({index,active}:{index:number;active:boolean}){
 const graph=useMemo(()=>{
  let seed=49+index*219
  const random=()=> (seed=seed*16807%2147483647)/2147483647
  const points:number[]=[]
  const edges:number[]=[]
  for(let j=0;j<12;j++){
   const stem:V[]=[[0,0,0]]
   const a=j*2.399963+index
   const dy=1-2*(j+.5)/12,r=Math.sqrt(1-dy*dy)
   for(let i=1;i<=30;i++){
    const p=stem[(i-1)>>1]
    const shift=()=>.34*(random()-.5)
    const q:V=[p[0]+r*Math.cos(a)*.25+shift(),p[1]+dy*.23+shift(),p[2]+r*Math.sin(a)*.22+shift()]
    stem.push(q);points.push(...q);edges.push(...p,...q)
   }
  }
  return {points:new Float32Array(points),edges:new Float32Array(edges)}
 },[index])
 return <>
  <points>
   <bufferGeometry><bufferAttribute attach="attributes-position" args={[graph.points,3]}/></bufferGeometry>
   <pointsMaterial color={active?'#fff4be':'#ffaf69'} size={active?.055:.032} transparent opacity={active?.98:.76} depthWrite={false}/>
  </points>
  <lineSegments>
   <bufferGeometry><bufferAttribute attach="attributes-position" args={[graph.edges,3]}/></bufferGeometry>
   <lineBasicMaterial color={active?'#ffce78':'#f47729'} transparent opacity={active?.7:.26} depthWrite={false}/>
  </lineSegments>
 </>
}

export function Synapses({start,end,active,index}:{start:V;end:V;active:boolean;index:number}){
 const lines=useMemo(()=>{
  const points:number[]=[]
  for(let k=-3;k<=3;k++){
   for(let j=0;j<28;j++){
    for(const t of [j/28,(j+1)/28]){
     const arc=Math.sin(Math.PI*t)
     points.push(start[0]+(end[0]-start[0])*t,
       start[1]+(end[1]-start[1])*t+arc*(k*.075+Math.sin(index)*.52),
       start[2]+(end[2]-start[2])*t+arc*(k*.12+.3))
    }
   }
  }
  return new Float32Array(points)
 },[start,end,index])
 return <lineSegments>
  <bufferGeometry><bufferAttribute attach="attributes-position" args={[lines,3]}/></bufferGeometry>
  <lineBasicMaterial color={active?'#ffce87':'#ff8a44'} transparent opacity={active?.69:.16} depthWrite={false}/>
 </lineSegments>
}
