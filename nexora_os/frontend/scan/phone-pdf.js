import {PDFDocument} from 'pdf-lib'
import {readDocument} from './documents.js'
import {addSearchLayer} from './search-layer.js'

const fail=message=>{throw Error(message)}
const segmenter=globalThis.Intl?.Segmenter?new Intl.Segmenter(undefined,{granularity:'grapheme'}):null
function wrap(ctx,value,width){
  const lines=[]
  for(const paragraph of value.split(/\r?\n/)){
    let line=''
    for(const part of paragraph.split(/(\s+)/u)){
      if(line&&ctx.measureText(line+part).width>width){lines.push(line.trimEnd());line=''}
      if(ctx.measureText(part).width<=width)line+=part
      else for(const piece of segmenter?segmenter.segment(part):part){
        const char=piece.segment??piece
        if(line&&ctx.measureText(line+char).width>width){lines.push(line);line=''}
        line+=char
      }
    }
    lines.push(line.trimEnd())
  }
  return lines
}

export async function phonePDF({file,reply,photos,tables,draft=false,active=()=>true}){
  const doc=await PDFDocument.create()
  const sheet=document.createElement('canvas')
  const ctx=sheet.getContext('2d')
  if(!ctx)fail('PDF drawing unavailable on this device.')
  let preview,layer=[],note='',used=0
  const check=()=>{
    if(!active())fail('Cancelled.')
    if(doc.getPageCount()>=40)fail('Choose a shorter document, up to 40 PDF pages.')
  }
  function label(value,x,y,size,color='#252221',weight=400){
    ctx.font=weight+' '+size+'px system-ui,sans-serif'
    ctx.fillStyle=color
    ctx.fillText(value,x,y)
    if(value.trim())layer.push({text:value,x,y:y+size*.18,width:ctx.measureText(value).width,height:size})
  }
  function start(w,h,title){
    check()
    sheet.width=w;sheet.height=h;layer=[]
    ctx.fillStyle='white';ctx.fillRect(0,0,w,h)
    if(!title)return
    ctx.fillStyle='#cf5520';ctx.fillRect(64,48,44,7)
    label(title,64,100,21,'#9b3914',700)
    label('AERIS    /    '+String(doc.getPageCount()+1).padStart(2,'0'),w-227,h-42,18,'#6a605c',600)
  }
  async function finish(){
    const jpeg=sheet.toDataURL('image/jpeg',.92)
    if(!jpeg.startsWith('data:image/jpeg')||(used+=jpeg.length)>32*1024**2)fail('PDF too large for this phone. Use fewer pages.')
    if(!preview){
      const mini=document.createElement('canvas')
      mini.width=420;mini.height=Math.round(sheet.height*420/sheet.width)
      mini.getContext('2d').drawImage(sheet,0,0,mini.width,mini.height)
      preview=mini.toDataURL('image/jpeg',.86)
      mini.width=mini.height=1
    }
    const image=await doc.embedJpg(jpeg)
    const page=doc.addPage([sheet.width/2,sheet.height/2])
    page.drawImage(image,{x:0,y:0,width:page.getWidth(),height:page.getHeight()})
    addSearchLayer(doc,page,layer.map(row=>({...row,x:row.x/2,y:(sheet.height-row.y)/2,width:row.width/2,height:row.height/2})))
  }
  try{
    if(photos){
      if(!photos.length||photos.length>8)fail('Select one to eight photos.')
      for(const photo of photos){
        check()
        if(photo.size>16*1024**2||!/^image\/(jpeg|png|webp)$/.test(photo.type))fail('Use JPEG, PNG or WebP up to 16 MB each.')
        const bitmap=await createImageBitmap(photo)
        try{
          const wide=bitmap.width>bitmap.height
          start(wide?1684:1190,wide?1190:1684)
          const scale=Math.min(sheet.width/bitmap.width,sheet.height/bitmap.height)
          const w=bitmap.width*scale,h=bitmap.height*scale
          ctx.drawImage(bitmap,(sheet.width-w)/2,(sheet.height-h)/2,w,h)
          await finish()
        }finally{bitmap.close()}
      }
      note='Photos in selection order. No text recognition.'
    }else if(tables){
      let missing=0
      for(const {name,headers,data,unavailable} of tables){
        missing+=unavailable
        if(headers.length>8)fail('Choose a table with up to eight columns for a readable PDF.')
        const width=1556/headers.length
        const row=values=>{
          ctx.font='22px system-ui,sans-serif'
          if(values.some(v=>v.length>2000))fail('Use shorter cells, up to 2,000 characters.')
          const cells=values.map(v=>wrap(ctx,v,width-28))
          return {cells,height:Math.max(...cells.map(c=>c.length))*32+22}
        }
        const head=row(headers)
        let y=0
        function print(r,color,ink){
          ctx.fillStyle=color;ctx.fillRect(64,y,1556,r.height)
          r.cells.forEach((lines,i)=>lines.forEach((line,j)=>label(line,78+i*width,y+33+j*32,22,ink)))
          y+=r.height
        }
        function begin(){
          start(1684,1190,name.slice(0,70))
          y=132;print(head,'#292421','#ffffff')
        }
        begin()
        for(const [i,values] of data.entries()){
          const r=row(values)
          if(head.height+r.height>960)fail('A table row is too tall for one page.')
          if(y+r.height>1092){await finish();begin()}
          print(r,i%2?'#f5f2ef':'white','#24211e')
        }
        await finish()
      }
      note='Visible table values only. Original styling and charts omitted.'+(missing?' '+missing+' error or uncached cells left blank.':'')
    }else{
      const source=file?await readDocument(file,true):{text:reply}
      if(!source.text?.trim()||source.text.length>30000)fail('Use 1 to 30,000 characters of readable text.')
      const slides=source.format==='pptx'
      const sections=slides?source.sections:[source.text]
      if(slides&&sections.some(s=>!s.trim()))fail('A slide has no readable text. Use PowerPoint on Windows to keep graphics.')
      for(const [i,text] of sections.entries()){
        const title=slides?'SLIDE '+(i+1):file?'DOCUMENT':draft?(text.startsWith('[ ] ')?'CHECKLIST':'DRAFT'):'CONVERSATION'
        start(slides?1684:1190,slides?947:1684,title)
        ctx.font='30px system-ui,sans-serif'
        const rows=wrap(ctx,text,sheet.width-132)
        const count=slides?15:30
        for(let j=0;j<rows.length;j+=count){
          if(j)start(sheet.width,sheet.height,title+'   /   CONTINUED')
          rows.slice(j,j+count).forEach((line,k)=>label(line,64,174+k*48,30))
          await finish()
        }
      }
      note=file?'Searchable text copy. Images and original layout omitted.':'Searchable copy of the reply.'
    }
    const bytes=await doc.save()
    const pages=doc.getPageCount()
    if(!pages||(await PDFDocument.load(bytes)).getPageCount()!==pages)fail('The PDF could not be verified.')
    return {blob:new Blob([bytes],{type:'application/pdf'}),preview,pages,note}
  }finally{sheet.width=sheet.height=1}
}
