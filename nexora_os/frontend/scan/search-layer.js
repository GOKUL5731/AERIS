import {PDFHexString,beginText,endText,setFontAndSize,setTextMatrix,showText,
  setTextRenderingMode,TextRenderingMode,pushGraphicsState,popGraphicsState} from 'pdf-lib'

// The page image already contains shaped glyphs. Give each character a blank
// Type 3 glyph and a Unicode mapping so selection works without device fonts.
const hex=n=>n.toString(16).padStart(2,'0')
function makeFont(doc,chars){
  const ctx=doc.context
  const glyph=ctx.register(ctx.stream('1000 0 d0'))
  const names=chars.map((_,i)=>'g'+(i+1))
  const map=chars.map((c,i)=>'<'+hex(i+1)+'> <'+PDFHexString.fromText(c).asString().slice(4)+'>')
  const lines=['/CIDInit /ProcSet findresource begin','12 dict begin','begincmap',
    '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
    '/CMapName /AerisUnicode def','/CMapType 2 def','1 begincodespacerange','<00> <FF>','endcodespacerange']
  while(map.length){
    const group=map.splice(0,100)
    lines.push(group.length+' beginbfchar',...group,'endbfchar')
  }
  lines.push('endcmap','CMapName currentdict /CMap defineresource pop','end','end')
  return ctx.register(ctx.obj({
    Type:'Font',Subtype:'Type3',FontBBox:[0,0,1000,1000],FontMatrix:[.001,0,0,.001,0,0],
    CharProcs:Object.fromEntries(names.map(name=>[name,glyph])),
    Encoding:{Type:'Encoding',Differences:[1,...names]},Resources:{},
    FirstChar:1,LastChar:chars.length,Widths:chars.map(()=>1000),
    ToUnicode:ctx.register(ctx.flateStream(lines.join('\n')))
  }))
}

export function addSearchLayer(doc,page,rows){
  const alphabet=[...new Set(rows.flatMap(row=>Array.from(row.text)))]
  if(!alphabet.length)return
  const codes=new Map(alphabet.map((c,i)=>[c,i]))
  const fonts=[]
  for(let i=0;i<alphabet.length;i+=255){
    fonts.push(page.node.newFontDictionary('Search',makeFont(doc,alphabet.slice(i,i+255))))
  }
  page.pushOperators(pushGraphicsState(),beginText(),setTextRenderingMode(TextRenderingMode.Invisible))
  for(const {text,x,y,width,height} of rows){
    if(!text||width<=0||height<=0)continue
    const chars=Array.from(text)
    page.pushOperators(setTextMatrix(width/chars.length,0,0,height,x,y))
    let pos=0
    while(pos<chars.length){
      const font=Math.floor(codes.get(chars[pos])/255)
      let encoded=''
      while(pos<chars.length&&Math.floor(codes.get(chars[pos])/255)===font){
        encoded+=hex(codes.get(chars[pos++])%255+1)
      }
      page.pushOperators(setFontAndSize(fonts[font],1),showText(PDFHexString.of(encoded)))
    }
  }
  page.pushOperators(endText(),popGraphicsState())
}
