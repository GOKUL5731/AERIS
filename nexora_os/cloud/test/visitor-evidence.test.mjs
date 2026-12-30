import test from 'node:test'
import assert from 'node:assert/strict'
import {portfolio,firebasePortfolio} from '../companion/portfolio-facts.js'
import {evidenceFor} from '../companion/visitor-evidence.js'
import {answerVisitor} from '../companion/visitor.js'

test('each public project retains its own description, technology and complete measurement',()=>{
 for(const catalog of [portfolio,firebasePortfolio]){
  for(const [key,p] of Object.entries(catalog.projects)){
   const guide=evidenceFor('Why use '+p.title+'?','',catalog===firebasePortfolio)
   for(const field of ['idea','tech','measured']){
    const text=guide.render(JSON.stringify([key+'.'+field]))
    assert.equal(text,p.title+' · '+(field==='tech'?p.tech.join(', ')+'.':p[field]))
   }
  }
 }
})
test('unsupported claims from either model never reach the visitor or voice service',async t=>{
 const map=new Map(),store={get:k=>map.get(k),put:(k,v)=>map.set(k,v),transaction:f=>f(store)}
 const invented='Nexora OS implements inter-process communication and scheduling.'
 const ai={run:async()=>({response:invented})}
 t.mock.method(globalThis,'fetch',async()=>Response.json({choices:[{finish_reason:'stop',message:{content:'["nexora-os.idea","'+invented+'"]'}}]}))
 const input={q:'Why would a student use Nexora OS?',firebase:true,voice:true}
 const data=await (await answerVisitor(store,ai,input,'fake')).json()
 assert.equal(data.source,'portfolio')
 assert.equal(data.reply,'From the portfolio · Nexora OS · '+firebasePortfolio.projects['nexora-os'].idea)
 assert.equal(map.get('daily').speak,0)
 assert.ok(!data.mp3)
})
test('unverified details, wrong site and wrong projects cannot become answers',()=>{
 const guide=evidenceFor('Does it implement process scheduling?','Nexora OS',true)
 assert.match(guide.render('[]'),/doesn’t confirm.*Nexora OS/)
 assert.match(guide.local(),/doesn’t confirm/)
 for(const invalid of ['["aeris.idea"]','["formmate-ai.idea"]','["constructor"]','["nexora-os.idea"] extra','{}','null','"hi"','["profile0"]']){
  assert.equal(guide.render(invalid),null)
 }
 assert.equal(evidenceFor('What did he make?','',false).render('["nexora-os.idea"]'),null)
 const comparison=evidenceFor('Compare AERIS with AnalyticsQL','',false)
 assert.equal(comparison.render('["aeris.measured"]'),null)
 assert.match(comparison.render('["aeris.measured","analyticsql.measured"]'),/simulated controls\.\nAnalyticsQL.*948/)
})
test('offline biography answers keep contact and internships separate',()=>{
 for(const firebase of [false,true]){
  assert.doesNotMatch(evidenceFor('Where did he intern?','',firebase).local(),/@/)
  assert.match(evidenceFor('What is his email?','',firebase).local(),firebase?/firebase@/:/portfolio@/)
 }
})
