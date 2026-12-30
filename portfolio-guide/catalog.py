"""Curated project copy. Rebuild against the reviewed HTML snapshots only."""
from pathlib import Path
import json,re,html
base=Path(__file__).resolve().parent
def read(f):return (base/f).read_text(encoding="utf8")
def write(f,s):(base/f).write_text(s,encoding="utf8",newline="\n")
def js(obj):return json.dumps(obj,ensure_ascii=False).replace('</','<\\/')
def edit(s,a,b):
    assert a in s,a
    return s.replace(a,b)
s=read('source-s3.html')
src=re.search(r'<script type="application/json" id="data">(.*?)</script>',s)[1]
data=json.loads(src)
data['aeris'].update(
 category='Windows desktop control',
 problem='A command like “type this into the search box” needs the right window, the right field and a way to check the result.',
 tech=['Python','TypeScript','Windows UI Automation','Speech recognition'],
 detail='AERIS turns voice or typed requests into actions on a Windows PC. It opens apps, finds windows and fields, points to controls, clicks and types. It checks the target before sending input and can read back supported results, such as the number shown in Calculator. If the window changes or a field is ambiguous, the action can stop for clarification.',
 highlights=['213 automated checks passed across five desktop suites covering Calculator, named windows, visible controls, guided input and input safety.',
 'The checks include simulated windows and input. They cover blocked actions as well as successful ones. They do not measure a success rate across all Windows applications.',
 'A separate local run passed seven device checks, including screen capture and text recognition.'],
 datasets=[],source='')
# Keep the benchmark scope beside every measurement.
cards={
 'aeris':('Control Windows by voice or text. AERIS opens apps, finds fields, clicks, types and checks supported results.','213 desktop checks passed','Five automated suites cover window selection, guided input, Calculator and safety guards. Some checks use simulated controls.',
 'I’m Aeris. Gokul built me to control Windows by voice or text. I can open apps, locate a field, click and type. For a calculation, I can check the number shown on screen.'),
 'formmate-ai':('FormMate suggests saved values for English and Tamil forms. It uses nearby labels to tell similar fields apart and flags uncertain matches for review.','20 of 22 known fields matched','In constructed bilingual examples, it deferred two known fields and suggested values for 2 of 12 unfamiliar ones.',
 'FormMate helps fill English and Tamil forms. It reads the section heading as well as the field label. It matched twenty of twenty two known fields in a controlled test.'),
 'acos':('ACOS searches by meaning. It ranks paragraphs so a question can find relevant text even when the wording differs.','343 of 480 answers located first','MiniLM ranked the annotated paragraph first in 71.46% of SQuAD searches within the correct article. The fallback found 202.',
 'ACOS finds passages by meaning. Searching within a known article, it ranked the right paragraph first for three hundred and forty three of four hundred and eighty questions.'),
 'meeting-memory':('Search a meeting and its attachments. Follow a result to the speaker’s words, a timestamp or a page in a document.','29 of 35 meetings had a top-four hit','On QMSum, 18 first results overlapped the labeled discussion. A single matching turn counted as a hit.',
 'Meeting Memory takes you from a question to a timestamp or a document page. In twenty nine of thirty five test meetings, a relevant passage appeared among the first four results.'),
 'lifeflow':('LIFEflow turns purchase messages and receipts into linked expenses, warranties and reminders. Users can check uncertain totals.','73 of 361 receipt totals matched','The parser read SROIE transcripts directly. It missed 158 totals and returned 130 incorrect values, so totals need review.',
 'Life Flow links purchases to warranties and reminders. Receipt parsing needs review. It found the correct total in seventy three of three hundred and sixty one transcripts.'),
 'analyticsql':('AnalyticsQL compiles queries into SQL, displays charts and compares forecasts against simple baselines in a desktop workbench.','1,145 rentals per day of mean error','Across 90 UCI Bike Sharing forecasts, the linear model averaged 1,145 rentals of absolute error. Reusing yesterday’s count did better at 948.',
 'Analytics Q L turns queries into SQL and charts. Gokul compared ninety days of bike rental forecasts. Reusing the previous day’s count beat the linear model.'),
 'biokey':('BioKey checks image quality before face enrollment. The browser preview demonstrates framing and lighting with a simulated unlock.','19 software checks passed','17 Python tests and 2 Rust tests covered enrollment, storage and credentials. Identity accuracy has not been measured.',
 'BioKey checks face image quality before enrollment. The demo shows framing and lighting. Nineteen software tests passed, but the demo does not verify your identity.'),
 'aios-x':('AIOS-X stores compressed blocks, checks restored data and prepares a temporary copy before replacing a file.','4 of 4 files restored byte for byte','Two CSV files and two text datasets shrank from 8,814,692 to 1,948,656 bytes, saving 77.89% on this sample.',
 'A I O S X compresses files and checks them during recovery. It restored all four sample files byte for byte and saved about seventy eight percent of the original space.'),
 'click2fix':('Click2Fix connects customers and repair workers. Customers report a problem in Flutter and workers track each service request through completion.','6 of 22 repair labels matched','The classifier tested 22 grouped NYC 311 descriptions. Correct groups represented 7,021 of 18,019 requests. Pricing was outside this test.',
 'Click to Fix connects customers with repair workers. Workers can track jobs through completion. Automatic routing still needs work. It matched six of twenty two grouped repair descriptions.')
}
for k,(idea,label,note,spoken) in cards.items():
    d=data[k]
    d.update(idea=idea,measured=label+'. '+note,spoken=spoken)
    if k!='aeris':d['highlights']=[label+'. '+note]+d['highlights']
    pattern=r'(<article [^>]*id="'+k+r'"[^>]*>.*?<div class="projectbody">).*?(<div class="actions">)'
    content=f'<div class="eyebrow">{d["num"]} / {d["category"]}</div><h3>{d["title"]}</h3><p>{html.escape(idea)}</p><div class="measurement"><div class="result">{html.escape(label)}</div><p>{html.escape(note)}</p></div>'
    s,n=re.subn(pattern,lambda m:m[1]+content+m[2],s,count=1,flags=re.S)
    assert n,k
s=edit(s,src,js(data))
s=edit(s,'#aGuide.narrating #tourCaption{display:none}','#aGuide.narrating #tourCaption{display:block;font-size:14px;max-height:24dvh;overflow:auto}')
s=re.sub(r'(<div id="processNote"[^>]*>).*?</div>',r'\1Ask AERIS to open Calculator and work out a percentage. It can operate the controls and check the displayed answer.</div>',s)
s=edit(s,'try-v1/welcome-aeris.js?v=2','try-v1/guided-work.js')
s=edit(s,'Hi, I am AERIS. Join me for a narrated tour of all nine projects.','I’m Aeris. Meet Gokul and explore his work in desktop automation, search and machine learning.')
s=edit(s,'<style id="guided">','''<style id="guided">
@media(min-width:1101px){
 .cover .portrait{left:45%;width:45%;top:9%}
}
@media(min-width:761px) and (max-width:1100px){
 .cover .portrait{left:42%}
}
@media(max-width:760px){
 .cover{height:auto;padding:55px 0 6vw}
 .cover .portrait{position:relative;inset:auto;width:min(88%,420px);margin:auto;aspect-ratio:1.28;overflow:hidden}
 .cover .portrait img{position:absolute;top:0;left:0;mask-image:linear-gradient(black 53%,transparent 78%)}
 .cover .titleblock{position:relative;inset:auto;margin:clamp(14px,4vw,24px) 0 0 5%}
}''')
write('index.html',s)
intro='Hi, I’m Aeris, your guide. Gokul studies AI and machine learning. He builds tools that control Windows, search meetings and help people fill out forms. Let’s start with his desktop assistant.'
cloud=Path('../nexora_os/cloud/companion')
profile=read('public-profile.txt').strip()
records={k:{field:d[field] for field in ('title','tech','idea','measured')} for k,d in data.items()}
write(cloud/'portfolio-facts.js','export const portfolio='+js(dict(profile=profile,projects=records))+'''
export const facts=[portfolio.profile,...Object.values(portfolio.projects).map(
 p=>p.title+' ('+p.tech.join(', ')+'). '+p.idea+' '+p.measured
)].join(' ')
''')
p=read(cloud/'portfolio.js')
p=re.sub(r'(\["aeris-results", )".*?"\]',lambda m:m[1]+js(cards['aeris'][3])+']',p)
p=p.replace("const name='tour-v1:'+key","const name='tour-v2:'+key")
newclips={'intro':intro,**{k:v[3] for k,v in cards.items()}}
cliprows='\n'.join('clips.set('+js('work-'+k)+','+js(v)+')' for k,v in newclips.items())+'\n'
p=re.sub(r'^clips.set\("work-.*\n','',p,flags=re.M)
write(cloud/'portfolio.js',edit(p,"const path='/portfolio/v1/'",cliprows+"const path='/portfolio/v1/'"))
guide=read('try-v1/original-welcome.js')
stops=json.loads(re.search(r'const stops=(.*)',guide)[1])
stops[0]['text']=intro
for stop in stops[1:10]:stop['text']=cards[stop['key']][3]
guide=re.sub(r'const stops=.*',lambda m:'const stops='+js(stops),guide)
guide=re.sub(r'const clip=i=>.*\nstops\[0\].*',"""const clip=i=>'https://aeris-paired.antique-bagel.workers.dev/portfolio/v1/'+(i===0?'work-intro':i<=9?'work-'+stops[i].key:stops[i].key)""",guide)
guide=guide.replace('desktop screen ocr windows command assistant','desktop control screen ocr windows command assistant keyboard mouse click type calculator')
write('try-v1/guided-work.js',guide)

