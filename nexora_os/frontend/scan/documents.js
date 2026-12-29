import {unzipSync,zipSync,strFromU8,strToU8} from 'fflate'

const officeNS='http://schemas.openxmlformats.org/'
function xml(bytes){
  if(!bytes)throw Error('Missing document part.')
  const source=strFromU8(bytes)
  if(/<!DOCTYPE/i.test(source))throw Error('Unsupported document structure.')
  const doc=new DOMParser().parseFromString(source,'application/xml')
  if(doc.querySelector('parsererror'))throw Error('Invalid Office XML.')
  return doc
}
const elements=(node,name,ns='*')=>Array.from(node.getElementsByTagNameNS(ns,name))

function slides(files){
  const targets=new Map(elements(xml(files['ppt/_rels/presentation.xml.rels']),'Relationship')
    .map(r=>[r.getAttribute('Id'),r.getAttribute('Target')]))
  return elements(xml(files['ppt/presentation.xml']),'sldId').map(s=>{
    const path=targets.get(s.getAttributeNS(officeNS+'officeDocument/2006/relationships','id'))
    if(!/^\/?(?:ppt\/)?slides\/slide\d+\.xml$/.test(path))throw Error('Unsupported slide reference.')
    return 'ppt/slides/'+path.split('/').pop()
  })
}

// Preserve styling outside the replaced range, even when a word spans runs.
function edit(nodes,before,after){
  let left=0,right=0,offset=0,inserted=false
  while(left<before.length&&before[left]===after[left])left++
  while(right<Math.min(before.length,after.length)-left&&before.at(-1-right)===after.at(-1-right))right++
  if(/[\uD800-\uDBFF]/.test(before[left-1]||''))left--
  if(/[\uDC00-\uDFFF]/.test(before[before.length-right]||''))right--
  for(const node of nodes){
    const text=node.textContent,end=offset+text.length
    const deleted=end>left&&offset<before.length-right
    const insertion=!inserted&&left===before.length-right&&left>=offset&&left<=end
    if(deleted||insertion){
      const middle=inserted?'':after.slice(left,after.length-right)
      node.textContent=text.slice(0,Math.max(0,left-offset))+middle+text.slice(Math.max(0,before.length-right-offset))
      node.setAttributeNS('http://www.w3.org/XML/1998/namespace','xml:space','preserve')
      inserted=true
    }
    offset=end
  }
  if(!inserted)throw Error("Unsupported text run.")
}

function nearestParagraph(node,ns){
  while(node&&(node.namespaceURI!==ns||node.localName!=='p'))node=node.parentNode
  return node
}

function office(data,format,visibleOnly){
  let total=0
  const seen=new Set()
  const files=unzipSync(data,{filter:entry=>{
    const path=entry.name
    total+=entry.originalSize
    if(total>48000000||seen.size>=2000||seen.has(path)||/^(?:\/|__proto__$)|\\|(?:^|\/)\.\.(?:\/|$)|vbaProject\.bin|_xmlsignatures/i.test(path))
      throw Error('Choose a smaller, unsigned Office file without macros.')
    seen.add(path)
    return true
  }})
  const word=format==='docx'
  const paths=word?['word/document.xml']:slides(files)
  const ns=officeNS+(word?'wordprocessingml/2006/main':'drawingml/2006/main')
  const rows=[]
  const sections=[]
  for(const path of paths){
    if(files[path]?.length>8000000)throw Error('Document too complex.')
    const doc=xml(files[path])
    if(visibleOnly&&!word&&['0','false','off'].includes(doc.documentElement.getAttribute('show')))continue
    const start=rows.length
    for(const p of elements(doc,'p',ns)){
      const nodes=elements(p,'t',ns).filter(n=>n.textContent&&nearestParagraph(n,ns)===p)
      const line=nodes.map(n=>n.textContent).join('')
      if(line)rows.push({line,nodes,path,doc})
    }
    if(visibleOnly&&!word)sections.push(rows.slice(start).map(r=>r.line).join('\n'))
  }
  if(!rows.length)throw Error('No editable paragraphs found.')
  const text=rows.map(r=>r.line).join('\n')
  const keep=value=>!rows.some(r=>/[\r\n]/.test(r.line))&&value.split('\n').length===rows.length
  function save(value){
    const copy={...files},changed=new Map(),restore=[]
    try{
      value.split('\n').forEach((line,i)=>{
        const row=rows[i]
        if(line===row.line)return
        for(const node of row.nodes)restore.push([node,node.cloneNode(true)])
        edit(row.nodes,row.line,line)
        changed.set(row.path,row.doc)
      })
      for(const [path,doc] of changed)copy[path]=strToU8(new XMLSerializer().serializeToString(doc))
      return new Blob([zipSync(copy,{level:2})],{type:'application/vnd.openxmlformats-officedocument.'+(word?'wordprocessingml.document':'presentationml.presentation')})
    }finally{
      for(const [node,original] of restore){
        node.textContent=original.textContent
        if(original.hasAttribute('xml:space'))node.setAttributeNS('http://www.w3.org/XML/1998/namespace','xml:space',original.getAttribute('xml:space'))
        else node.removeAttributeNS('http://www.w3.org/XML/1998/namespace','space')
      }
    }
  }
  return {text,format,keep,save,sections}
}

export async function readDocument(file,visibleOnly=false){
  if(!file.size||file.size>16*1024*1024)throw Error('Choose a nonempty file up to 16 MB.')
  const format=file.name.split('.').pop().toLowerCase()
  const data=new Uint8Array(await file.arrayBuffer())
  let result
  if(format==='txt')result={text:new TextDecoder('utf8',{fatal:true}).decode(data).replace(/\r\n?/g,'\n')}
  else if(format==='docx'||format==='pptx')result=office(data,format,visibleOnly)
  else if(format==='pdf')result=await (await import('./pdf-reader.js')).readPDF(data)
  else throw Error('Choose DOCX, PPTX, PDF or UTF-8 TXT.')
  if(result.text.length>30000)throw Error('Choose a file with up to 30,000 characters.')
  return result
}
