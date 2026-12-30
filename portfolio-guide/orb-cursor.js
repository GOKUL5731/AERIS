(()=>{
 const fine=matchMedia('(hover:hover) and (pointer:fine) and (forced-colors:none)')
 function install(){
  const root=document.documentElement.style
  if(!fine.matches||root.getPropertyValue('--mg-point'))return
  function paint(kind,size,radius,fallback){
   const c=document.createElement('canvas')
   c.width=c.height=size
   const ctx=c.getContext('2d')
   if(!ctx)return
   const mid=(size-1)/2
   ctx.translate(mid+.5,mid+.5)
   function dot(x,y,r,color){
    ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill()
   }
   function arc(r,h,a,start,end,color,width){
    ctx.beginPath();ctx.ellipse(0,0,r,h,a,start,end)
    ctx.lineWidth=width;ctx.strokeStyle=color;ctx.stroke()
   }
   const glow=ctx.createRadialGradient(0,0,0,0,0,radius+4)
   for(const [at,color] of [[0,'#fff7c9'],[.12,'#ff9c10'],[.35,'#ff630445'],[.65,'#fd5a0014'],[.79,'#ff740033'],[1,'#ff600000']])glow.addColorStop(at,color)
   dot(0,0,radius+4,glow)
   arc(radius,radius,0,0,6.29,'#230d00b0',2.2)
   arc(radius,radius,0,0,6.29,'#ff8520',.85)
   for(let i=0;i<6;i++)arc(radius-.8,radius*(.24+.09*(i%3)),i*.99,.2,5.9,i%2?'#ffa32498':'#ff670590',.65)
   for(let i=0;i<92;i++){
    const angle=i*2.39996,r=radius*Math.sqrt(1-((i-46)/46)**2)
    dot(Math.cos(angle)*r,Math.sin(angle)*r,.32+(i%5)*.1,i%4?'#ff981bca':'#ffe680')
   }
   if(kind==='link'){
    for(let i=0;i<4;i++){
     const a=i*Math.PI/2
     arc(radius+3,radius+3,0,a+.2,a+1.37,'#211000',2.6)
     arc(radius+3,radius+3,0,a+.2,a+1.37,'#ffc054',1.4)
    }
   }
   if(kind==='drag'||kind==='type'){
    if(kind==='type')ctx.rotate(Math.PI/2)
    for(const sign of [-1,1]){
     const x=mid-2
     for(const [w,color] of [[3.8,'#170b03'],[1.7,'#ffda8a']]){
      ctx.lineJoin='round';ctx.beginPath()
      const inner=kind==='type'?x:x-4
      ctx.moveTo(sign*inner,-4);ctx.lineTo(sign*x,0);ctx.lineTo(sign*inner,4)
      ctx.strokeStyle=color;ctx.lineWidth=w;ctx.stroke()
     }
    }
   }
   dot(0,0,2.6,'#5b2400')
   dot(0,0,1.85,'#fffada')
   root.setProperty('--mg-'+kind,'url("'+c.toDataURL()+'") '+mid+' '+mid+', '+fallback)
  }
  paint('point',33,11,'auto')
  paint('link',41,13,'pointer')
  paint('drag',45,10,'grab')
  paint('type',27,5,'text')
 }
 install()
 fine.addEventListener('change',install)
})()
