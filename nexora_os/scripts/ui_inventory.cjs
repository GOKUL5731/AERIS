// Parse real JSX nodes, distinguishing the shipped entry points from unused source files.
const ts=require('../frontend/node_modules/typescript')
const fs=require('node:fs'), path=require('node:path')
const root=path.resolve(__dirname,'../frontend/src')
const files=ts.sys.readDirectory(root,['.tsx','.ts']).map(f=>path.resolve(f))
const inventory={}
for(const file of files){
 const key=path.relative(root,file).split(path.sep).join('/')
 const src=ts.createSourceFile(file,fs.readFileSync(file,'utf8'),ts.ScriptTarget.Latest,true)
 const info=inventory[key]={components:[],controls:[],imports:[],routes:[]}
 function visit(node){
  if(ts.isImportDeclaration(node)||ts.isExportDeclaration(node)||ts.isCallExpression(node)&&node.expression.kind===ts.SyntaxKind.ImportKeyword){
   const name=node.moduleSpecifier?.text||node.arguments?.[0]?.text
   if(name?.startsWith('.')){
    const base=path.resolve(path.dirname(file),name)
    const found=['','.tsx','.ts','/index.tsx','/index.ts'].map(ext=>path.resolve(base+ext)).find(f=>files.includes(f))
    if(found)info.imports.push(path.relative(root,found).split(path.sep).join('/'))
   }
  }
  if(ts.isFunctionDeclaration(node)||ts.isClassDeclaration(node)||ts.isVariableDeclaration(node)&&node.initializer&&(ts.isArrowFunction(node.initializer)||ts.isFunctionExpression(node.initializer))){
   const id=node.name?.getText(src)
   if(/^[A-Z][A-Za-z0-9]+$/.test(id||''))info.components.push(id)
  }
  if(ts.isJsxOpeningElement(node)||ts.isJsxSelfClosingElement(node)){
   const tag=node.tagName.getText(src)
   const attrs=node.attributes.properties.map(a=>a.name?.getText(src))
   if(tag==='Route')info.routes.push(node.attributes.properties.find(p=>p.name?.text==='path')?.initializer?.text)
   if(['button','a','input','select','textarea','Link','NavLink','summary'].includes(tag)||attrs.includes('onClick')){
    info.controls.push({line:src.getLineAndCharacterOfPosition(node.getStart(src)).line+1,tag,bindings:attrs.filter(n=>n&&/^on|href|aria-label|title|type|to$/.test(n))})
   }
  }
  ts.forEachChild(node,visit)
 }
 visit(src)
}
function mark(key,entry){const info=inventory[key];if(!info||info[entry])return;info[entry]=true;info.imports.forEach(k=>mark(k,entry))}
mark('main.tsx','dashboard');mark('companion.tsx','companion')
for(const item of Object.values(inventory))delete item.imports
process.stdout.write(JSON.stringify(inventory))
