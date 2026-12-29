import {buildScan} from '../../frontend/scripts/build-scan.mjs'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {mkdirSync,copyFileSync} from 'node:fs'
import ts from 'typescript'
import {readFileSync,writeFileSync} from 'node:fs'
const source=readFileSync(new URL('../../frontend/src/components/Ember.ts',import.meta.url),'utf8')
const {outputText}=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}})
if(!outputText.includes('export function ember(')||/<\/script/i.test(outputText))throw Error('Invalid Ember renderer')
writeFileSync(new URL('renderer.generated.html',import.meta.url),outputText)


const requireFrontend=createRequire(new URL('../../frontend/package.json',import.meta.url))
const output=new URL('./mobile-dist/',import.meta.url)
mkdirSync(output,{recursive:true})
await requireFrontend('esbuild').build({
  entryPoints:[fileURLToPath(new URL('../../frontend/src/lib/tvRemote.ts',import.meta.url))],
  outfile:fileURLToPath(new URL('tv-remote.js',output)),bundle:true,minify:true,format:'esm',target:'es2020'
})
await buildScan(fileURLToPath(new URL("assets/scan/",output)))
for(const name of ['aeris-man.glb','aeris-mira.vrm','apple-touch-icon.png','aeris-192.png','aeris-512.png','aeris-48.png','manifest.webmanifest'])
 copyFileSync(new URL('../../frontend/public/'+name,import.meta.url),new URL(name,output))
await requireFrontend('esbuild').build({
  entryPoints:[fileURLToPath(new URL('body.jsx',import.meta.url))],bundle:true,
  outfile:fileURLToPath(new URL('body.js',output)),minify:true,format:'esm',
  nodePaths:[fileURLToPath(new URL('../../frontend/node_modules/',import.meta.url))],
  define:{'process.env.NODE_ENV':'"production"'},legalComments:'inline'
})
await requireFrontend('esbuild').build({
  entryPoints:[fileURLToPath(new URL('scanner.js',import.meta.url))],bundle:true,
  outfile:fileURLToPath(new URL('scanner.js',output)),minify:true,format:'esm',
  banner:{js:'/*\n'+readFileSync(new URL('../node_modules/jsqr/LICENSE',import.meta.url),'utf8')+'\n*/'}
})
for(const file of ['recorder.js','reminder-worker.js'])copyFileSync(new URL(file,import.meta.url),new URL(file,output))

const call=new URL('assets/call/',output)
mkdirSync(call,{recursive:true})
await requireFrontend('esbuild').build({
  entryPoints:[fileURLToPath(new URL('call-vision.js',import.meta.url))],bundle:true,
  outfile:fileURLToPath(new URL('vision.js',call)),minify:true,format:'iife',
  nodePaths:[fileURLToPath(new URL('../../frontend/node_modules/',import.meta.url))]
})
for(const suffix of ['internal','nosimd_internal']){
  for(const ext of ['js','wasm']){
    const name='vision_wasm_'+suffix+'.'+ext
    copyFileSync(new URL('../../frontend/node_modules/@mediapipe/tasks-vision/wasm/'+name,import.meta.url),new URL(name,call))
  }
}
for(const name of ['face_landmarker.task','gesture_recognizer.task'])
  copyFileSync(new URL('../../backend/vision/assets/'+name,import.meta.url),new URL(name,call))

const tamil=new URL('assets/tamil/',output)
mkdirSync(tamil,{recursive:true})
const model=new URL('../../models/speech/indic-tamil/',import.meta.url)
const runtime=new URL('../node_modules/onnxruntime-web/dist/',import.meta.url)
const read=url=>readFileSync(url,'utf8')
const words=read(new URL('../../backend/tamil_voice.py',import.meta.url)).match(/WORDS = """([\s\S]*?)"""/)[1]
const {ids,vocab,synthesis,mel_stats}=JSON.parse(read(new URL('config.json',model)))
const config={ids,vocab,synthesis,mel_stats}
// Skip the desktop owner's local pronunciation after the three assistant names.
if(!words.split(/\r?\n/)[4]?.startsWith('vanakkam '))throw Error('Review public voice dictionary before packaging')
config.words=Object.fromEntries(words.trim().split(/\r?\n/).filter((_,i)=>i!==3).map(line=>line.split(/ (.*)/)))
writeFileSync(new URL('config.json',tamil),JSON.stringify(config))
copyFileSync(new URL('tamil-voice.js',import.meta.url),new URL('voice.js',tamil))
for(const name of ['ort.wasm.bundle.min.mjs','ort-wasm-simd-threaded.wasm'])
 copyFileSync(new URL(name,runtime),new URL(name,tamil))
for(const name of ['text_encoder','flow_decoder','vocoder']){
 const bytes=readFileSync(new URL('onnx/'+name+'.onnx',model))
 for(let start=0;start<bytes.length;start+=20000000)
  writeFileSync(new URL(name+start/20000000+'.bin',tamil),bytes.subarray(start,start+20000000))
}
writeFileSync(new URL('credits.txt',tamil),[
 'Indic Tiny TTS Tamil by Sulabh Katiyar https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil\nOriginal ONNX weights, vocoder split for transfer. Aeris browser inference and pronunciation rules.',
 read(new URL('LICENSE.md',model)),read(new URL('vocos-license.txt',import.meta.url)),
 'ONNX Runtime Web',read(new URL('onnx-license.txt',import.meta.url))
].join('\n\n'))


const tableNotices=['../node_modules/papaparse/LICENSE','../node_modules/decimal.js/LICENCE.md','../../frontend/node_modules/fflate/LICENSE']
await requireFrontend('esbuild').build({
 entryPoints:[fileURLToPath(new URL('phone-table.js',import.meta.url))],bundle:true,
 outfile:fileURLToPath(new URL('phone-table.js',output)),minify:true,format:'esm',
 nodePaths:[fileURLToPath(new URL('../../frontend/node_modules/',import.meta.url))],
 banner:{js:'/*\n'+tableNotices.map(file=>readFileSync(new URL(file,import.meta.url),'utf8')).join('\n')+'\n*/'}
})
