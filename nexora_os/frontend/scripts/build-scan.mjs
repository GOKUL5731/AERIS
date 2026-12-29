import {build} from 'esbuild'
import {mkdirSync,copyFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'

const here=path=>fileURLToPath(new URL(path,import.meta.url))
export async function buildScan(dir){
  mkdirSync(dir,{recursive:true})
  await build({entryPoints:[here('../scan/scan.js'),here('../scan/pdf-reader.js')],bundle:true,minify:true,target:'es2022',
    format:'esm',splitting:true,outdir:dir,legalComments:'inline'})
  copyFileSync(here('../node_modules/pdfjs-dist/legacy/build/pdf.worker.min.mjs'),dir+'/pdf-worker.js')
  for(const file of ['eng','tam']){
    const name=file+'.traineddata.gz'
    copyFileSync(here('../node_modules/@tesseract.js-data/'+file+'/4.0.0_best_int/'+name),dir+'/'+name)
  }
  copyFileSync(here('../node_modules/tesseract.js/dist/worker.min.js'),dir+'/worker.js')
  copyFileSync(here('../node_modules/tesseract.js-core/tesseract-core-lstm.wasm.js'),dir+'/core.js')
  copyFileSync(here('../scan/scan.css'),dir+'/scan.css')
}
if(process.argv[1]===here('./build-scan.mjs'))await buildScan(here('../dist/assets/scan'))
