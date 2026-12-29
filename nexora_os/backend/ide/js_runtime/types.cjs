'use strict'
// A virtual compiler host. Never inherit tsconfig, plugins or host resolution.
const ts = require('./node_modules/typescript')
const fs = require('node:fs')

module.exports = function diagnostics(files, tests) {
  const roots = Object.keys(files).filter(name=>name.endsWith('.ts') && !tests.includes(name))
  if (!roots.length) return []
  const config = {target:ts.ScriptTarget.ES2020, module:ts.ModuleKind.CommonJS,
    moduleResolution:ts.ModuleResolutionKind.Node10, strict:true, noEmit:true, types:[],
    allowJs:true, checkJs:false, skipLibCheck:true, esModuleInterop:true}
  const text = new Map(Object.entries(files).map(([name,source])=>['/project/'+name,source]))
  const lib = /^\/lib\/lib\.[a-z0-9.]+\.d\.ts$/
  function read(path) {
    if (!text.has(path) && lib.test(path) && !path.includes('..')) {
      const file = __dirname+'/node_modules/typescript'+path
      if (fs.existsSync(file)) text.set(path,fs.readFileSync(file,'utf8'))
    }
    return text.get(path)
  }
  const host = {
    fileExists: path=>read(path)!==undefined,
    readFile: read,
    getSourceFile(path,target) {
      const source = read(path)
      return source===undefined ? undefined : ts.createSourceFile(path,source,target,true)
    },
    getDefaultLibFileName: ()=>'/lib/lib.es2020.d.ts',
    getCanonicalFileName: path=>path,
    getCurrentDirectory: ()=>'/project',
    useCaseSensitiveFileNames: ()=>true,
    getNewLine: ()=>'\n',
    writeFile() { throw Error('Type check cannot write files') }
  }
  const program = ts.createProgram(roots.map(name=>'/project/'+name),config,host)
  const failures = []
  for (const file of roots) {
    const source = program.getSourceFile('/project/'+file)
    if (!source) throw Error('Cannot type-check '+file)
    const problem = program.getSemanticDiagnostics(source)[0]
    if (problem) {
      const start = problem.start || 0
      failures.push({file,start,line:source.getLineAndCharacterOfPosition(start).line+1,
        error:'TS'+problem.code+' '+ts.flattenDiagnosticMessageText(problem.messageText,' ').slice(0,200)})
    }
  }
  return failures
}
