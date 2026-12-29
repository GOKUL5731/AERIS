// Estimate jaw opening and lip rounding from the same decoded clip we play.
// This is acoustic motion, not a phoneme recognizer. Use the audio clock so
// dropped frames, a background tab or a suspended AudioContext cannot add drift.
const clamp=(n:number)=>Math.min(1,Math.max(0,n))
export function speechMotion(samples:Float32Array,rate:number){
  const hop=Math.max(1,Math.round(rate*.01))
  const count=Math.ceil(samples.length/hop)
  const jaw=new Float32Array(count+1)
  const round=new Float32Array(count+1)
  const alpha=1-Math.exp(-2*Math.PI*950/rate)
  let low=0
  for(let frame=0;frame<count;frame++){
    let energy=0,high=0
    const end=Math.min(samples.length,(frame+1)*hop)
    for(let i=frame*hop;i<end;i++){
      const v=samples[i]
      low+=alpha*(v-low)
      energy+=v*v
      high+=(v-low)**2
    }
    // Fricatives carry high frequency energy with little jaw movement.
    const hiss=clamp(high/Math.max(1e-8,energy)*1.25)
    const volume=clamp((Math.sqrt(energy/hop)-.006)*5.7)
    const opening=Math.sqrt(volume)*(1-.69*hiss)
    const last=jaw[frame-1]||0
    jaw[frame]=last+(opening-last)*(opening>last?.55:.3)
    round[frame]=.68*(round[frame-1]||0)+.32*jaw[frame]*clamp((.46-hiss)*2.5)
    if(jaw[frame]<.014)jaw[frame]=round[frame]=0
  }
  return (time:number)=>{
    const index=Math.floor(time*rate/hop)
    if(index<0||index>=count)return {jaw:0,round:0}
    const fraction=time*rate/hop-index
    return {
      jaw:jaw[index]+(jaw[index+1]-jaw[index])*fraction,
      round:round[index]+(round[index+1]-round[index])*fraction
    }
  }
}