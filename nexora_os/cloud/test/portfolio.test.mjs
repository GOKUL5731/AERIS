import test from 'node:test'
import assert from 'node:assert/strict'
import {tourKey,tourAudio} from '../companion/portfolio.js'
test('Only fixed public scripts can use the portfolio speech cache',async()=>{
 const cache=new Map()
 const storage={get:key=>cache.get(key),put:(key,v)=>cache.set(key,v),transaction:fn=>fn(storage)}
 let calls=0
 const ai={run:async(model,args)=>{
  calls++
  assert.equal(model,'@cf/deepgram/aura-2-en')
  assert.equal(args.speaker,'apollo')
  assert.ok(args.text.includes('Gokul'))
  return {audio:btoa('ID3'+'a'.repeat(128))}
 }}
 assert.equal(tourKey(new URL('https://a.example/portfolio/v1/welcome')),'welcome')
 assert.equal(tourKey(new URL('https://a.example/portfolio/v1/welcome?text=hi')),null)
 assert.equal((await tourAudio(storage,ai,'other')).status,404)
 for(const r of await Promise.all([1,2].map(()=>tourAudio(storage,ai,'welcome'))))assert.equal(r.status,200)
 assert.equal((await tourAudio(storage,ai,'welcome')).status,200)
 assert.equal(calls,1)
})
