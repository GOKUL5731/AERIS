'use strict'
// Node compiles strings only. Execution stays inside an isolated WASM heap.
const ts = require('./node_modules/typescript')
const {getQuickJS} = require('./node_modules/quickjs-emscripten')
const fs = require('node:fs')
const guest = fs.readFileSync(__dirname+'/guest.js','utf8')
const options = {target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS,esModuleInterop:true}
function parse(file, source) {
  const ast = ts.createSourceFile(file,source,options.target,true,
    file.endsWith('.ts') ? ts.ScriptKind.TS : ts.ScriptKind.JS)
  const problem = ast.parseDiagnostics[0]
  if (problem) throw Error(file+' line '+(ast.getLineAndCharacterOfPosition(problem.start).line+1)+
    ' '+ts.flattenDiagnosticMessageText(problem.messageText,' '))
  return ast
}
function functions(ast) {
  const list = []
  function visit(node) {
    if ((ts.isFunctionDeclaration(node) || ts.isMethodDeclaration(node) || ts.isArrowFunction(node)
        || ts.isFunctionExpression(node)) && node.body) {
      const name = node.name || (ts.isVariableDeclaration(node.parent) && node.parent.name)
      if (!name || !ts.isIdentifier(name)) return
      const start = node.body.getStart(ast)
      list.push({name:name.text, file:ast.fileName, start, end:node.body.end,
        line:ast.getLineAndCharacterOfPosition(start).line+1, block:ts.isBlock(node.body),
        source:node.getText(ast).slice(0,4000)})
      return
    }
    ts.forEachChild(node,visit)
  }
  visit(ast)
  return list
}
function patch(files, edit) {
  const {file, start, end, body} = edit
  const original = files[file]
  let code = body.trim()
  if (/^return\b/.test(code)) code = '{'+code+'}'
  if (/^(?:export\s+)?function\b/.test(code)) {
    const parsed = parse(file,code)
    const statement = parsed.statements[0]
    if (parsed.statements.length === 1 && ts.isFunctionDeclaration(statement) &&
        statement.name?.text === edit.name && statement.body) code = statement.body.getText(parsed)
  }
  if (!code.startsWith('{') || !code.endsWith('}') || code.length > 4500)
    throw Error('Return just the function body enclosed in braces')
  if (/@ts-|\/\*|\/\//i.test(code)) throw Error('Return code without comments or type-check directives')
  const updated = original.slice(0,start)+code+original.slice(end)
  const ast = parse(file,updated)
  const fn = functions(ast).find(x=>x.start === start && x.end === start+code.length)
  if (!fn || !fn.block || fn.name !== edit.name) throw Error('Edit changed function boundaries')
  function check(node) {
    if (node.end <= start || node.getStart(ast) >= fn.end) return
    if (ts.isIdentifier(node) && /^(require|globalThis|process|eval|Function|module|exports|__aerisVisit|test|it|expect|assert|describe|constructor|prototype|__proto__)$/.test(node.text)
        || node.kind === ts.SyntaxKind.ImportKeyword || ts.isImportDeclaration(node))
      throw Error('Use local computation only')
    ts.forEachChild(node,check)
  }
  check(ast)
  files[file] = updated
}
async function main({files,tests,edit,trace}) {
  if (edit) patch(files,edit)
  const modules = Object.create(null), targets = []
  for (const [file, text] of Object.entries(files)) {
    if (file.endsWith('.d.ts')) continue
    let source = text
    const ast = parse(file,text)
    if (trace && !tests.includes(file) && !/(^|\/)(__tests__|tests?)(\/|$)/i.test(file)) {
      const changes = []
      for (const fn of functions(ast)) {
        if (targets.length >= 250 || fn.end-fn.start > 3800) continue
        const index = targets.push(fn)-1
        const mark = '__aerisVisit('+index+')'
        if (fn.block) changes.push([fn.start+1,mark+';'])
        else changes.push([fn.start,'('+mark+','],[fn.end,')'])
      }
      for (const [pos,insert] of changes.sort((a,b)=>b[0]-a[0]))
        source = source.slice(0,pos)+insert+source.slice(pos)
    }
    const out = ts.transpileModule(source,{fileName:file.replace(/\.[cm]js$/,'.js'),
      compilerOptions:options,reportDiagnostics:true})
    const problem = out.diagnostics.find(d=>d.category===ts.DiagnosticCategory.Error)
    if (problem) throw Error(file+' '+ts.flattenDiagnosticMessageText(problem.messageText,' '))
    modules[file] = out.outputText
  }
  const typeErrors = require('./types.cjs')(files,tests)
  const engine = await getQuickJS()
  const vm = engine.newContext()
  try {
    const end = Date.now()+2500
    vm.runtime.setMemoryLimit(48*1024*1024)
    vm.runtime.setMaxStackSize(512*1024)
    vm.runtime.setInterruptHandler(()=>Date.now()>end)
    const input = JSON.stringify({modules,tests})
    const result = vm.evalCode('('+guest+')(JSON.parse('+JSON.stringify(input)+'))')
    if (result.error) {
      result.error.dispose()
      throw Error(Date.now()>=end ? 'Execution limit reached' : 'Could not load the suite. Check imports and synchronous test declarations.')
    }
    const raw = vm.getString(result.value)
    result.value.dispose()
    if (raw.length > 200000) throw Error('Oversized test results')
    const report = JSON.parse(raw)
    report.typeErrors = typeErrors
    return {report,targets,updated:edit ? files[edit.file] : undefined}
  } finally { vm.dispose() }
}
main(JSON.parse(fs.readFileSync(0,'utf8'))).then(output=>console.log(JSON.stringify(output)),
  error=>console.log(JSON.stringify({error:String(error).slice(0,300)})))
