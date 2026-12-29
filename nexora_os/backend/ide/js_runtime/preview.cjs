"use strict"
// The project is a virtual filesystem. Only Aeris's installed React packages
// resolve on disk. Project plugins, package scripts and config never load.
const fs = require("node:fs")
const posix = require("node:path").posix
const frontend = require("node:path").resolve(__dirname,"../../../frontend")
const esbuild = require(frontend+"/node_modules/esbuild")
const {files,entry,component} = JSON.parse(fs.readFileSync(0,"utf8"))
const allowed = new Set(["react","react/jsx-runtime","react/jsx-dev-runtime","react-dom","react-dom/client"])
const extensions = [".tsx",".jsx",".ts",".js",".mjs",".cjs",".mts",".cts"]
const plugin = {
  name:"aeris",
  setup(build){
    build.onResolve({filter:/.*/,namespace:"project"},args=>{
      if (allowed.has(args.path) && args.kind !== "url-token" && args.kind !== "import-rule")
        return {path:require.resolve(args.path,{paths:[frontend]})}
      if (!/^\.\.?\//.test(args.path)) throw Error("Unsupported import "+args.path.slice(0,120))
      const base=posix.join(posix.dirname(args.importer),args.path)
      const paths=[base,...extensions.map(e=>base+e),...extensions.map(e=>base+"/index"+e)]
      if (base.endsWith(".js")) paths.push(base.slice(0,-3)+".ts",base.slice(0,-3)+".tsx")
      const match=paths.find(name=>Object.hasOwn(files,name))
      if (!match) throw Error("Missing local import "+args.path.slice(0,120))
      return {path:match,namespace:"project"}
    })
    build.onLoad({filter:/.*/,namespace:"project"},args=>{
      if (args.path==="entry") {
        const path = JSON.stringify("./"+entry)
        return {contents:component
          ? 'import {createRoot} from "react-dom/client";import App from '+path+';createRoot(document.getElementById("root")).render(<App/>);'
          : "import "+path,loader:"jsx"}
      }
      const ext=posix.extname(args.path).slice(1).toLowerCase()
      return {contents:files[args.path],loader:({mjs:"js",cjs:"js",mts:"ts",cts:"ts"})[ext]||ext}
    })
    build.onResolve({filter:/^entry$/},args=>args.kind==="entry-point"?{path:"entry",namespace:"project"}:undefined)
  }
}
esbuild.build({absWorkingDir:frontend,entryPoints:["entry"],bundle:true,write:false,
  outfile:"preview.js",jsx:"automatic",platform:"browser",plugins:[plugin],logLevel:"silent",
  define:{"process.env.NODE_ENV":'"production"'},minify:true
}).then(result=>{
  const output={}
  for (const file of result.outputFiles) output[posix.extname(file.path).slice(1)]=file.text
  process.stdout.write(JSON.stringify(output))
}).catch(e=>{
  const problem=e.errors?.[0], where=problem?.location
  process.stdout.write(JSON.stringify({error:(where?where.file+" line "+where.line+" ":"")+(problem?.text||"Build failed")}))
})
