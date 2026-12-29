import {getDocument,GlobalWorkerOptions} from 'pdfjs-dist/legacy/build/pdf.mjs'

GlobalWorkerOptions.workerSrc=new URL('./pdf-worker.js',import.meta.url).href
export async function readPDF(data){
  const task=getDocument({data,isEvalSupported:false,useWasm:false,maxImageSize:16000000,
    isOffscreenCanvasSupported:false,enableXfa:false,disableFontFace:true})
  const pages=[],lines=[]
  try{
    const doc=await task.promise
    if(doc.numPages>8)throw Error('Open up to eight PDF pages at once.')
    for(let i=1;i<=doc.numPages;i++){
      const page=await doc.getPage(i)
      const size=page.getViewport({scale:1})
      const viewport=page.getViewport({scale:1600/Math.max(size.width,size.height)})
      const canvas=document.createElement('canvas')
      canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height)
      await page.render({canvas,canvasContext:canvas.getContext('2d'),viewport}).promise
      pages.push(canvas)
      const content=await page.getTextContent()
      lines.push(content.items.map(item=>(item.str||'')+(item.hasEOL?'\n':'')).join('').trim())
      page.cleanup()
    }
    return {text:lines.join('\n\n').trim(),pages}
  }finally{await task.destroy()}
}
