import * as ort from './ort.wasm.bundle.min.mjs'
const files=['config.json','ort-wasm-simd-threaded.wasm','text_encoder0.bin','flow_decoder0.bin','vocoder0.bin','vocoder1.bin','vocoder2.bin']
let cfg,encoder,decoder,vocoder,vocab
async function initialize(install){
 const cache=await caches.open('aeris-tamil-v1')
 const url=name=>new URL(name,import.meta.url).href
 for(const [i,name] of files.entries()){
  if(await cache.match(url(name)))continue
  if(!install)throw Error('Download Tamil voices again in settings.')
  postMessage({progress:i+1})
  const res=await fetch(url(name))
  if(!res.ok)throw Error('Download interrupted. Retry in settings.')
  await cache.put(url(name),res)
 }
 const bytes=async i=>new Uint8Array(await (await cache.match(url(files[i]))).arrayBuffer())
 cfg=await (await cache.match(url(files[0]))).json()
 vocab=new Map(cfg.vocab.symbols.map((s,i)=>[s,i]))
 ort.env.wasm.numThreads=1
 ort.env.wasm.wasmBinary=await bytes(1)
 const open=b=>ort.InferenceSession.create(b,{executionProviders:['wasm']})
 encoder=await open(await bytes(2))
 decoder=await open(await bytes(3))
 const data=new Uint8Array(54150036)
 for(let i=4;i<=6;i++)data.set(await bytes(i),(i-4)*20000000)
 vocoder=await open(data)
}
function script(text){
 const vowels={aa:'ஆா',ee:'ஈீ',oo:'ஊூ',ai:'ஐை',au:'ஔௌ',a:'அ',i:'இி',u:'உு',e:'எெ',o:'ஒொ'}
 const bases={zh:'ழ',th:'த',dh:'த',ng:'ங',ch:'ச',sh:'ஷ',ph:'ஃப',kh:'க',k:'க',g:'க',j:'ஜ',s:'ஸ',n:'ன',d:'ட',t:'ட',p:'ப',b:'ப',r:'ர',l:'ல',m:'ம',v:'வ',w:'வ',y:'ய',h:'ஹ',c:'க',q:'க',x:'க்ஸ',z:'ஜ',f:'ஃப'}
 const digits='பூஜ்ஜியம் ஒன்னு ரெண்டு மூணு நாலு அஞ்சு ஆறு ஏழு எட்டு ஒன்பது'.split(' ')
 return text.toLowerCase().replace(/[a-z]+|\d+/g,w=>{
  if(Object.hasOwn(cfg.words,w))return cfg.words[w]
  if(/^\d/.test(w))return Array.from(w,d=>digits[d]).join(' ')
  return w.match(/aa|ee|oo|ai|au|zh|th|dh|ng|ch|sh|ph|kh|./g).map((t,i,a)=>{
   if(vowels[t])return vowels[a[i-1]]?vowels[t][0]:(i?'':vowels[t][0])
   const v=vowels[a[i+1]]
   return (t==='n'&&!i?'ந':bases[t])+(v?v.slice(1):'்')
  }).join('')
 }).normalize('NFC')
}

// Inverse real FFT, periodic Hann window and normalized overlap-add.
function audio(real,imag){
 const count=real.length/513,pcm=new Float32Array(256*(count-1))
 const rev=[],cos=[],sin=[],re=new Float64Array(1024),im=new Float64Array(1024)
 for(let k=0;k<1024;k++){
  rev[k]=((rev[k>>1]||0)>>1)|((k&1)<<9)
  cos[k]=Math.cos(k*Math.PI/512);sin[k]=Math.sin(k*Math.PI/512)
 }
 const power=new Float32Array(pcm.length)
 for(let f=0;f<count;f++){
  for(let k=0;k<1024;k++){
   const idx=Math.min(k,1024-k)*count+f
   re[rev[k]]=real[idx];im[rev[k]]=k>512?-imag[idx]:imag[idx]
  }
  for(let h=1;h<1024;h*=2)for(let i=0;i<1024;i+=h*2)for(let j=0;j<h;j++){
   const a=i+j,b=a+h,k=j*512/h
   const x=cos[k]*re[b]-sin[k]*im[b],y=sin[k]*re[b]+cos[k]*im[b]
   re[b]=re[a]-x;im[b]=im[a]-y;re[a]+=x;im[a]+=y
  }
  for(let k=0;k<1024;k++){
   const p=f*256+k-512,w=(1-cos[k])/2
   if(p>=0&&p<pcm.length){pcm[p]+=w*re[k]/1024;power[p]+=w*w}
  }
 }
 for(let i=0;i<pcm.length;i++)pcm[i]/=Math.max(power[i],1e-7)
 return pcm
}
async function speak({text,profile,mood}){
 const ids=[0]
 for(const c of script(text.trim())){
  const id=vocab.get('c:'+c)
  if(id!==undefined)ids.push(id,0)
 }
 if(ids.length<5||ids.length>1024)throw Error('Unsupported sentence')
 const voice=profile==='woman'?'ta_F':'ta_M',s=cfg.synthesis
 const int=(a,d=[1])=>new ort.Tensor('int64',BigInt64Array.from(a,BigInt),d)
 const float=(a,d)=>new ort.Tensor('float32',a,d)
 const {mu_x,logw,cond}=await encoder.run({tokens:int(ids,[1,ids.length]),token_lengths:int([ids.length]),
  language:int([cfg.ids.language]),speaker:int([cfg.ids.speakers[voice]]),style:int([cfg.ids.styles.read])})
 let sum=0
 const scale=s.length_scale[voice]/(mood==='excited'?1.05:mood==='calm'?.95:1)
 const end=Array.from(logw.data,w=>sum+=Math.ceil(Math.exp(w))*scale)
 const n=Math.floor(sum),len=n+n%2,d=[1,100,len]
 if(!(n>=2&&n<=1600))throw Error('Unsupported duration')
 const mask=new Float32Array(len).fill(1,0,n),mu=new Float32Array(100*len),x=new Float32Array(mu.length)
 for(let i=0,j=0;i<n;i++){
  while(j<ids.length-1&&end[j]<=i)j++
  for(let c=0;c<100;c++)mu[c*len+i]=mu_x.data[c*ids.length+j]
 }
 for(let i=0;i<x.length;i+=2){
  const r=Math.sqrt(-2*Math.log(1-Math.random()))*s.temperature,a=Math.random()*2*Math.PI
  x[i]=r*Math.cos(a);x[i+1]=r*Math.sin(a)
 }
 const inputs={x:float(x,d),mask:float(mask,[1,1,len]),mu:float(mu,d),cond}
 for(let i=0;i<s.n_timesteps;i++){
  const {v}=await decoder.run({...inputs,t:float(Float32Array.of(i/s.n_timesteps),[1])})
  for(let j=0;j<x.length;j++)x[j]+=v.data[j]/s.n_timesteps
 }
 const [mean,std]=cfg.mel_stats,mel=new Float32Array(100*n)
 for(let c=0;c<100;c++)for(let i=0;i<n;i++)mel[c*n+i]=x[c*len+i]*std+mean
 const {real,imag}=await vocoder.run({mel:float(mel,[1,100,n])})
 return audio(real.data,imag.data)
}
self.onmessage=async ({data})=>{
 try{
  if(!vocoder)await initialize(data.install)
  if(data.install)return postMessage({installed:true})
  const pcm=await speak(data)
  postMessage({pcm},[pcm.buffer])
 }catch(e){postMessage({error:String(e.message||e)})}
}
