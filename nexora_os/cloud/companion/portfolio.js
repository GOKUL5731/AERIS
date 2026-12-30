// Public portfolio audio has fixed scripts and its own storage, isolated from paired devices.
import {runCloud} from './cloud-mode.js'
const clips=new Map([["hello-aeris","Hi, I am Aeris. Welcome to Gokul's portfolio. Ask me about his work any time, or come with me to explore his nine projects."],["hello-kai","Hi! I am Kai, your Aeris guide. Welcome to Gokul's portfolio. Ask me about his work any time, or come with me to explore his nine projects."],
 ["aeris-results", "I’m Aeris. Gokul built me to control Windows by voice or text. I can open apps, locate a field, click and type. For a calculation, I can check the number shown on screen."],
 ["formmate-ai-results", "FormMate reads form labels and nearby headings to suggest saved information. In a controlled test, it matched ten of eleven fields in English and ten of eleven in Tamil. It also made two unwanted suggestions on twelve unfamiliar fields."],
 ["acos-results", "ACOS finds passages by meaning. On four hundred and eighty Stanford reading questions, it ranked the source paragraph first three hundred and forty three times. The fallback did that two hundred and two times. Each search stayed within one article."],
 ["meeting-memory-results", "Meeting Memory links an answer to a transcript or document. In thirty five test meetings, the first result touched the relevant discussion eighteen times. Looking through up to four results raised that to twenty nine. This measures evidence retrieval."],
 ["lifeflow-results", "Life Flow turns receipts into purchase records and reminders. On three hundred and sixty one receipt transcripts, the parser got seventy three totals right. It was given the text directly. This result shows why users should review totals before saving."],
 ["analyticsql-results", "Analytics Q L turns supported questions into SQL and charts the results. On ninety days of bike rentals, its linear forecast missed by about eleven hundred and forty five rentals a day. Repeating yesterday\u2019s count did better, missing by about nine hundred and forty eight."],
 ["biokey-results", "BioKey checks face image quality before enrollment. Seventeen Python tests and two Rust tests passed. Those are software checks, not face recognition accuracy. The demo checks framing and lighting, and any well positioned face can open the simulated desktop."],
 ["aios-x-results", "A I O S X compresses files into blocks and checks them during recovery. Four public data files shrank by about seventy eight percent in total. All four were restored byte for byte. Already compressed files may behave differently."],
 ["click2fix-results", "Click to Fix connects customers with repair workers. Its classifier matched six of twenty two grouped repair descriptions from New York City. Those groups covered about thirty nine percent of requests by volume. The test did not measure price estimates."],

 [
  "welcome",
  "Welcome to Gokul\u2019s portfolio. I\u2019m Aeris, your guide. Let\u2019s explore nine projects he built, starting with me. You can pause at any time."
 ],
 [
  "aeris",
  "I\u2019m Gokul\u2019s Windows voice assistant. Ask me to compare two documents, and I can read the text on screen and remember the files for a follow-up question."
 ],
 [
  "formmate-ai",
  "FormMate helps people fill out forms in English and Tamil. It looks at each label and its section heading, then asks you to review uncertain matches."
 ],
 [
  "acos",
  "Imagine searching for a flat tire and finding a guide to puncture repair. ACOS compares the meaning of questions and passages, so the words don\u2019t have to match."
 ],
 [
  "meeting-memory",
  "Meeting Memory takes you back to the evidence. Ask what was decided, and it finds a quote linked to a meeting timestamp or a page in an attachment."
 ],
 [
  "lifeflow",
  "LIFEflow turns receipts and messages into a searchable record of purchases. You can review a warranty date or confirm a suggested reminder."
 ],
 [
  "analyticsql",
  "AnalyticsQL turns supported questions into SQL. A C compiler builds the query, and a Python desktop app charts the results. You can try the sample sales data here."
 ],
 [
  "biokey",
  "BioKey checks face image quality before enrollment. Its browser demo checks lighting and framing, then unlocks a simulated desktop. It doesn\u2019t verify identity."
 ],
 [
  "aios-x",
  "AIOS X compresses files in blocks. When restoring a file, it verifies the data and prepares a temporary copy before replacing the original."
 ],
 [
  "click2fix",
  "Click to Fix connects customers and repair workers. Customers report a problem in the mobile app. Workers can then track the job through completion."
 ],
 [
  "about",
  "Here\u2019s where you can try the projects. Choose Vision for a face scan, or Data to edit and run a SQL query on two hundred sample records."
 ],
 [
  "skills",
  "Gokul uses Python for machine learning, SQL for data analysis, and JavaScript for web interfaces. Open any skill group to see an example."
 ],
 [
  "experience",
  "Gokul completed two web development internships in Chennai and Trichy. He\u2019s studying computer science with a focus on AI and machine learning, and expects to graduate in 2027."
 ],
 [
  "contact",
  "Thanks for exploring Gokul\u2019s work with me. He\u2019s looking for internships and graduate roles. You can reach him by email or use the links here to start a conversation."
 ]
])
clips.set("work-intro","Hi, I’m Aeris, your guide. Gokul studies AI and machine learning. He builds tools that control Windows, search meetings and help people fill out forms. Let’s start with his desktop assistant.")
clips.set("work-aeris","I’m Aeris. Gokul built me to control Windows by voice or text. I can open apps, locate a field, click and type. For a calculation, I can check the number shown on screen.")
clips.set("work-formmate-ai","FormMate helps fill English and Tamil forms. It reads the section heading as well as the field label. It matched twenty of twenty two known fields in a controlled test.")
clips.set("work-acos","ACOS finds passages by meaning. Searching within a known article, it ranked the right paragraph first for three hundred and forty three of four hundred and eighty questions.")
clips.set("work-meeting-memory","Meeting Memory takes you from a question to a timestamp or a document page. In twenty nine of thirty five test meetings, a relevant passage appeared among the first four results.")
clips.set("work-lifeflow","Life Flow links purchases to warranties and reminders. Receipt parsing needs review. It found the correct total in seventy three of three hundred and sixty one transcripts.")
clips.set("work-analyticsql","Analytics Q L turns queries into SQL and charts. Gokul compared ninety days of bike rental forecasts. Reusing the previous day’s count beat the linear model.")
clips.set("work-biokey","BioKey checks face image quality before enrollment. The demo shows framing and lighting. Nineteen software tests passed, but the demo does not verify your identity.")
clips.set("work-aios-x","A I O S X compresses files and checks them during recovery. It restored all four sample files byte for byte and saved about seventy eight percent of the original space.")
clips.set("work-click2fix","Click to Fix connects customers with repair workers. Workers can track jobs through completion. Automatic routing still needs work. It matched six of twenty two grouped repair descriptions.")
clips.set("work-face-recognition","A camera-based attendance prototype records timestamps in CSV and lets an administrator filter attendance records.")
clips.set("work-nexora-os","A Python systems project exploring how software components coordinate work and share resources.")
clips.set("work-college-mgmt","Students, faculty and administrators use separate views to manage attendance, marks and courses.")
clips.set("work-ml-playground","A collection of Python notebooks for exploring classification, regression and computer vision.")
const path='/portfolio/v1/'
export function tourKey(url){
 if(url.search||!url.pathname.startsWith(path))return null
 const key=url.pathname.slice(path.length)
 return clips.has(key)?key:null
}
const pending=new Map()
export async function tourAudio(storage,ai,key){
 if(!clips.has(key))return new Response(null,{status:404})
 const name='tour-v2:'+key
 let bytes=await storage.get(name)
 if(!bytes){
  if(!pending.has(key))pending.set(key,(async()=>{
   const saved=await storage.get(name)
   if(saved)return saved
   const result=await runCloud(storage,ai,null,'speak',{person:'man',text:clips.get(key)})
   if(!result.mp3)return null
   const body=Uint8Array.from(atob(result.mp3),c=>c.charCodeAt(0))
   await storage.put(name,body)
   return body
  })().finally(()=>pending.delete(key)))
  bytes=await pending.get(key)
 }
 if(!bytes)return new Response(null,{status:503,headers:{'Cache-Control':'no-store'}})
 return new Response(bytes,{headers:{'Content-Type':'audio/mpeg','Cache-Control':'public, max-age=86400','Access-Control-Allow-Origin':'*','X-Content-Type-Options':'nosniff'}})
}
