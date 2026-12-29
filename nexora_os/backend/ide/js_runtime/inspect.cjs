"use strict";
// Only parse supplied text. Never resolve imports, load project config, or evaluate source.
const ts = require("./node_modules/typescript")
const input = JSON.parse(require("node:fs").readFileSync(0,"utf8"))
const kinds = {".jsx":ts.ScriptKind.JSX,".tsx":ts.ScriptKind.TSX,
               ".ts":ts.ScriptKind.TS,".cts":ts.ScriptKind.TS,".mts":ts.ScriptKind.TS}
const report = input.map(([extension,text])=>{
  const file = ts.createSourceFile("input"+extension,text,ts.ScriptTarget.Latest,false,
                                   kinds[extension] || ts.ScriptKind.JS)
  const errors = file.parseDiagnostics
  if(process.argv.includes("--outline")){
    const symbols=[],imports=[]
    function add(name,node){
      if(name && ts.isIdentifier(name) && symbols.length<100)
        symbols.push([name.text,file.getLineAndCharacterOfPosition(node.getStart(file)).line+1])
    }
    function record(node,spec,phase){
      if(spec.length<=250)
        imports.push([spec,phase,file.getLineAndCharacterOfPosition(node.getStart(file)).line+1])
    }
    function visit(node,phase="module"){
      if(ts.isFunctionLike(node))phase="function"
      else if(phase==="module" && (ts.isIfStatement(node)||ts.isTryStatement(node)||
              ts.isConditionalExpression(node)||ts.isSwitchStatement(node)||ts.isBinaryExpression(node)))
        phase="conditional"
      if(node.moduleSpecifier && ts.isStringLiteral(node.moduleSpecifier)){
        const typeOnly=node.isTypeOnly||node.importClause?.isTypeOnly
        record(node,node.moduleSpecifier.text,typeOnly?"type guard":phase)
      }
      if(ts.isCallExpression(node) && node.arguments.length===1 &&
         ((ts.isIdentifier(node.expression)&&node.expression.text==="require")||
         node.expression.kind===ts.SyntaxKind.ImportKeyword) && ts.isStringLiteral(node.arguments[0]))
        record(node,node.arguments[0].text,node.expression.kind===ts.SyntaxKind.ImportKeyword?"dynamic":phase)
      ts.forEachChild(node,child=>visit(child,phase))
    }
    if(!errors.length){
      for(const stmt of file.statements){
        if(!stmt.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword))continue
        if(ts.isVariableStatement(stmt)){
          for(const decl of stmt.declarationList.declarations)add(decl.name,decl)
        }else add(stmt.name,stmt)
      }
      visit(file)
    }
    return {symbols,imports,errors:errors.length}
  }
  if (!errors.length) return null
  const issue = errors[0]
  const pos = file.getLineAndCharacterOfPosition(issue.start || 0)
  return [errors.length,pos.line+1,pos.character+1,issue.code,ts.flattenDiagnosticMessageText(issue.messageText,' ').slice(0,160)]
})
process.stdout.write(JSON.stringify(report))
