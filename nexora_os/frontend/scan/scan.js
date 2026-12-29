import {addSearchLayer} from './search-layer.js'
export {phonePDF} from './phone-pdf.js'
import {readDocument} from './documents.js'
import {createWorker} from 'tesseract.js'
import {PDFDocument} from 'pdf-lib'
import {Document,Paragraph,Packer} from 'docx'
import PptxGenJS from 'pptxgenjs'

function canvas(w,h){
  const out=document.createElement('canvas')
  out.width=w;out.height=h
  return out
}
function wrap(text,ctx,width){
  const rows=[]
  for(const line of text.split('\n')){
    let row=''
    for(const word of line.split(/(\s+)/u)){
      if(ctx.measureText(row+word).width>width&&row){rows.push(row);row=''}
      if(ctx.measureText(word).width>width){
        for(const c of word){
          if(ctx.measureText(row+c).width>width){rows.push(row);row=''}
          row+=c
        }
      }else row+=word
    }
    rows.push(row)
  }
  return rows
}
const recognition=new WeakMap()
async function pdf(images,text){
  const doc=await PDFDocument.create()
  async function place(image,rows=recognition.get(image)||[]){
    const jpg=await doc.embedJpg(image.toDataURL('image/jpeg',.92))
    const page=doc.addPage([595,842])
    const {width,height}=jpg.scaleToFit(595,842)
    const left=(595-width)/2,bottom=(842-height)/2,scale=width/image.width
    page.drawImage(jpg,{x:left,y:bottom,width,height})
    addSearchLayer(doc,page,rows.map(({text,x,y,w,h})=>({
      text,x:left+x*scale,y:bottom+height-y*scale,width:w*scale,height:h*scale
    })))
  }
  if(images.length){
    for(const image of images)await place(image)
  }else{
    const sheet=canvas(1240,1754),ctx=sheet.getContext('2d')
    ctx.font='30px sans-serif'
    const rows=wrap(text,ctx,1060)
    while(rows.length){
      ctx.fillStyle='white';ctx.fillRect(0,0,1240,1754);ctx.fillStyle='#161616'
      const printed=rows.splice(0,32).map((text,i)=>{
        const y=122+i*48
        ctx.fillText(text,90,y)
        return {text,x:90,y:y+5,w:ctx.measureText(text).width,h:30}
      })
      await place(sheet,printed)
    }
  }
  return new Blob([await doc.save()],{type:'application/pdf'})
}
async function exportFile(format,pages,text){
  if(format==='scan')return pdf(pages,'')
  if(format==='pdf')return pdf([],text)
  if(format==='docx'){
    const children=text.split('\n').map(line=>new Paragraph({text:line}))
    return Packer.toBlob(new Document({sections:[{children}]}))
  }
  if(format==='pptx'){
    const deck=new PptxGenJS()
    deck.layout='LAYOUT_WIDE'
    const ctx=canvas(1,1).getContext('2d');ctx.font='28px sans-serif'
    const rows=wrap(text,ctx,980)
    while(rows.length){
      const slide=deck.addSlide()
      slide.background={color:'161516'}
      slide.addText(rows.splice(0,10).join('\n'),{x:.76,y:.65,w:11.8,h:6.2,fontSize:24,
        color:'FFF6ED',fontFace:'Arial',valign:'top',fit:'shrink',breakLine:false})
    }
    return deck.write({outputType:'blob'})
  }
  return new Blob([text],{type:'text/plain;charset=utf-8'})
}

export function openScanner({camera=false,scanPDF=false}={}){
  const host=document.createElement('div')
  const root=host.attachShadow({mode:'open'})
  const base=location.origin+'/assets/scan'
  root.innerHTML='<link rel="stylesheet" href="'+base+'/scan.css">'
  const modal=document.createElement('dialog')
  modal.setAttribute('aria-label','Document scanner')
  modal.innerHTML=[
    '<header><h2>Scan & edit</h2><button id="close" aria-label="Close scanner">Close</button></header>',
    '<p>Open Word, PowerPoint, PDF or text files. Editing stays on this device.</p>',
    '<section><button id="camera">Camera</button><button id="pick">Add image</button><input hidden type="file" accept="image/jpeg,image/png,image/webp" multiple>',
    '<button id="open">Open file</button><input hidden type="file" id="document" accept=".docx,.pptx,.pdf,.txt"><button hidden id="snap">Capture page</button></section>',
    '<video playsinline muted hidden></video><div id="preview" hidden></div>',
    '<section id="pages" hidden><button id="prev">Previous</button><span id="counter"></span><button id="next">Next</button><button id="rotate">Rotate</button><button id="remove">Remove</button></section>',
    '<section><select aria-label="Recognition language"><option value="eng">English</option><option value="tam">Tamil</option><option value="eng+tam">English + Tamil</option></select><button id="read" disabled>Read text</button></section>',
    '<div role="status">Add up to 8 pages or start typing.</div>',
    '<textarea aria-label="Document text" maxlength="30000" placeholder="Type here or extract text from your pages"></textarea>',
    '<p id="layout" hidden></p><p>PDF saves searchable edited text. Scan PDF keeps photos and original recognized text, including anything deleted from the editor. Use Read text after rotating a page.</p>',
    '<section id="exports"><button data-format="docx">Word</button><button data-format="pptx">PowerPoint</button><button data-format="pdf">PDF</button><button data-format="txt">Text</button><button data-format="scan">Scan PDF</button></section>',
    '<a hidden>Download</a><button hidden id="share">Share file</button>'
  ].join('')
  root.append(modal);document.body.append(host)
  const $=s=>modal.querySelector(s)
  const video=$('video'),notes=$('textarea'),file=$('input'),output=$('a')
  const pages=[]
  let source=null,index=0,stream=null,worker=null,busy=false,disposed=false,url='',generation=0
  const status=message=>$('[role=status]').textContent=message
  const share=$('#share')
  let readyFile=null
  share.onclick=async()=>{
    if(!readyFile)return
    const file=readyFile
    try{
      await navigator.share({files:[file]})
      if(file===readyFile)status('Share sheet closed. Your download is still available.')
    }catch(e){
      if(file===readyFile)status(e.name==='AbortError'?'Sharing cancelled.':'Sharing unavailable. Use the download link.')
    }
  }
  function clearLink(){
    readyFile=null;share.hidden=true
    if(url)URL.revokeObjectURL(url)
    url='';output.hidden=true;output.removeAttribute('href')
  }
  function draw(){
    const image=pages[index]
    $('#preview').replaceChildren(...(image?[image]:[]))
    $('#preview').hidden=$('#pages').hidden=!image||!!stream
    $('#counter').textContent=(index+1)+' / '+pages.length
    for(const b of modal.querySelectorAll('button:not(#close),select'))b.disabled=busy
    notes.readOnly=busy
    $('#prev').disabled=busy||!index
    $('#next').disabled=busy||index>=pages.length-1
    $('#read').disabled=busy||!image||!!stream
    $('#read').textContent=image&&pages.every(p=>recognition.has(p))?'Read again':'Read text'
    $('#snap').hidden=!stream
    $('#camera').textContent=stream?'Stop camera':'Camera'
    $('#open').disabled=busy||!!stream
    $('#layout').hidden=!source?.keep
    if(source?.keep){
      const type=source.format==='docx'?'Word':'PowerPoint'
      $('#layout').textContent=source.keep(notes.value)
        ?type+' keeps the layout. Edit each paragraph on its own line. Check long text for overflow.'
        :'Line count changed. Restore the original lines to keep the layout, or export a new file.'
    }
    $('#pick').disabled=busy||!!stream
    for(const b of modal.querySelectorAll('[data-format]')){
      b.disabled=busy||!!stream||(b.dataset.format==='scan'?!image:!notes.value.trim())
    }
  }
  function stopCamera(){
    generation++
    stream?.getTracks().forEach(t=>t.stop());stream=null
    video.srcObject=null;video.hidden=true
    draw()
  }
  function hide(){if(document.hidden)stopCamera()}
  document.addEventListener('visibilitychange',hide)
  modal.onclose=()=>{
    disposed=true;stopCamera();clearLink();worker?.terminate()
    document.removeEventListener('visibilitychange',hide)
    host.remove()
    window.dispatchEvent(new Event('aeris-scan-closed'))
  }
  modal.oncancel=e=>{e.preventDefault();$('#close').click()}
  $('#close').onclick=()=>{
    if((notes.value||pages.length)&&!confirm('Close and discard this working copy? Downloaded files will remain.'))return
    modal.close()
  }
  function add(image,w,h){
    if(!w||!h)throw Error('Wait for the camera image.')
    if(pages.length>=8)throw Error('Eight pages reached. Export or remove a page first.')
    const scale=Math.min(1,2000/Math.max(w,h))
    const c=canvas(Math.round(w*scale),Math.round(h*scale)),ctx=c.getContext('2d')
    ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height)
    ctx.drawImage(image,0,0,c.width,c.height)
    pages.push(c);index=pages.length-1;clearLink();draw();status('Page '+pages.length+' added.')
  }
  const media=navigator.mediaDevices
  $('#camera').onclick=async()=>{
    if(stream){stopCamera();return}
    const ticket=++generation
    try{
      let camera
      try{
        camera=await media.getUserMedia({audio:false,video:{facingMode:{ideal:'environment'},width:{ideal:1920},height:{ideal:1440}}})
      }catch(error){
        if(!['NotFoundError','NotReadableError','OverconstrainedError','AbortError'].includes(error.name))throw error
        await new Promise(resolve=>setTimeout(resolve,550))
        if(disposed||document.hidden||ticket!==generation)return
        await media.enumerateDevices?.()
        if(disposed||document.hidden||ticket!==generation)return
        camera=await media.getUserMedia({audio:false,video:true})
      }
      if(disposed||document.hidden||ticket!==generation){camera.getTracks().forEach(t=>t.stop());return}
      stream=camera;video.srcObject=stream;video.hidden=false;await video.play()
      if(!disposed&&ticket===generation){draw();status('Fit the whole page inside the frame.')}
    }catch(e){
      if(disposed||ticket!==generation)return
      stopCamera();status('Camera unavailable ('+e.name+'). Check permissions or choose Add image.')
    }
  }
  $('#snap').onclick=()=>{
    try{
      add(video,video.videoWidth,video.videoHeight);stopCamera()
      if(scanPDF)$('[data-format="scan"]').click()
    }catch(e){status(e.message)}
  }
  const picker=$('#document')
  $('#open').onclick=()=>picker.click()
  picker.onchange=async()=>{
    const selected=picker.files[0]
    picker.value=''
    if(!selected)return
    busy=true;draw();status('Opening file on this device...')
    try{
      const result=await readDocument(selected)
      if(disposed)return
      if((pages.length||notes.value)&&!confirm('Replace the current draft and pages with this file?')){
        status('Current draft kept.');return
      }
      source=result
      pages.splice(0,pages.length,...(result.pages||[]));index=0
      notes.value=result.text;clearLink()
      status(result.pages&&!result.text?'Image PDF loaded. Choose Read text to transcribe it.':'Working copy opened. Save a copy after editing.')
    }catch(e){status('Could not open file. '+e.message)}
    finally{busy=false;draw()}
  }
  $('#pick').onclick=()=>file.click()
  file.onchange=async()=>{
    busy=true;draw()
    try{
      for(const image of file.files){
        if(image.size>16*1024*1024||!/^image\/(jpeg|png|webp)$/.test(image.type))throw Error('Choose JPEG, PNG or WebP up to 16 MB.')
        const bitmap=await createImageBitmap(image)
        try{if(!disposed)add(bitmap,bitmap.width,bitmap.height)}finally{bitmap.close()}
      }
    }catch(e){status(e.message)}
    finally{file.value='';busy=false;draw()}
  }
  $('#prev').onclick=()=>{index--;draw()}
  $('#next').onclick=()=>{index++;draw()}
  $('#rotate').onclick=()=>{
    const p=pages[index],c=canvas(p.height,p.width),ctx=c.getContext('2d')
    ctx.translate(c.width,0);ctx.rotate(Math.PI/2);ctx.drawImage(p,0,0)
    pages[index]=c;clearLink();draw()
  }
  $('#remove').onclick=()=>{
    pages.splice(index,1);index=Math.max(0,index-1);clearLink();draw();status('Page removed. Edited text is unchanged.')
  }
  notes.oninput=()=>{clearLink();draw()}
  $('#read').onclick=async()=>{
    const unread=pages.filter(p=>!recognition.has(p))
    const replace=!unread.length
    if(replace&&notes.value&&!confirm('Read all pages again and replace the edited text?'))return
    const pending=replace?pages:unread
    busy=true;draw();status('Loading recognition on this device...')
    try{
      worker=await createWorker($('select').value,1,{workerPath:base+'/worker.js',workerBlobURL:false,
        corePath:base+'/core.js',langPath:base,cacheMethod:'none',errorHandler:()=>status('Could not read this page.')})
      const layers=new Map(),lines=[]
      for(const [i,page] of pending.entries()){
        if(disposed)return
        status('Reading page '+(i+1)+' of '+pending.length+'...')
        const result=await worker.recognize(page,{},{text:true,blocks:true})
        const rows=[]
        for(const block of result.data.blocks||[])for(const para of block.paragraphs){
          for(const line of para.lines){
            const {x0,y0,x1,y1}=line.bbox
            rows.push({text:line.text.trim(),x:x0,y:y1,w:x1-x0,h:y1-y0})
          }
        }
        if(result.data.text.trim()){
          layers.set(page,rows)
          lines.push(result.data.text.trim())
        }
      }
      const text=lines.join('\n\n').trim()
      if(!text)throw Error('No text found. Try a clearer photo.')
      const merged=[replace?null:notes.value,text].filter(Boolean).join('\n\n')
      if(merged.length>notes.maxLength)throw Error('Over 30,000 characters. Read fewer pages at a time.')
      for(const [page,rows] of layers)recognition.set(page,rows)
      notes.value=merged;clearLink()
      status(layers.size<pending.length?'Some pages had no readable text. Check your scan.':'Text ready. Check spelling and numbers.')
      notes.focus()
    }catch(e){status(e.message||'Recognition failed. Try a clearer image.')}
    finally{worker?.terminate();worker=null;busy=false;draw()}
  }
  $('#exports').onclick=async e=>{
    const format=e.target.dataset.format
    if(!format||busy)return
    const same=source?.format===format
    const keep=same&&source.keep(notes.value)
    if(same&&!keep&&!confirm('Create a new text-only file? Original formatting and embedded images will be omitted.'))return
    busy=true;clearLink();draw();status('Preparing your file...')
    try{
      const blob=keep?source.save(notes.value):await exportFile(format,pages,notes.value)
      if(disposed)return
      url=URL.createObjectURL(blob);output.href=url;output.hidden=false
      output.download='Aeris-'+(format==='scan'?'scan.pdf':'document.'+format)
      output.textContent='Save '+output.download
      status('File ready. Tap the link to download.')
      if(navigator.share&&navigator.canShare){
        try{
          const candidate=new File([blob],output.download,{type:blob.type})
          if(navigator.canShare({files:[candidate]})){
            readyFile=candidate;share.hidden=false
          }
        }catch{/* Download remains available on devices without file sharing. */}
      }
      output.focus()
    }catch{status('Export failed. Your text is still here.')}
    finally{busy=false;draw()}
  }
  draw();modal.showModal()
  if(camera)$('#camera').click()
}
