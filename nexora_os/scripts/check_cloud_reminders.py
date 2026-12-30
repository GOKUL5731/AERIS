"""Real localhost Worker, cloud storage and mobile UI. Never send an external notification."""
from pathlib import Path
import subprocess
from datetime import datetime,timedelta
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1]
server=subprocess.Popen(["node","test/reminder-server.cjs"],cwd=root/"cloud",stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
    url=server.stdout.readline().strip()
    assert url.startswith("http://127.0.0.1:"),url
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel="msedge",headless=True)
        p=b.new_page(viewport={"width":390,"height":844},reduced_motion="reduce")
        p.set_default_timeout(6500)
        errors=[]
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.add_init_script("""
          localStorage.setItem('aeris-auto-speak','off')
          const fakeSub=()=>({
            toJSON:()=>({endpoint:'https://web.push.apple.com/'+localStorage.fakeDevice,keys:{auth:'a'.repeat(22),p256dh:'a'.repeat(87)}}),
            unsubscribe:async()=>{delete localStorage.fakeDevice;return true}
          })
          PushManager.prototype.subscribe=async function(options){
            if(!options.userVisibleOnly||options.applicationServerKey.length!==65)throw Error('Invalid options')
            localStorage.fakeDevice||='test'
            return fakeSub()
          }
          PushManager.prototype.getSubscription=async()=>localStorage.fakeDevice?fakeSub():null
        """)
        p.on("response",lambda r:print(r.url,r.status) if r.status>=400 else None)
        p.on("console",lambda x:print(x.text[:140]) if x.type=="error" else None)
        p.goto(url)
        p.wait_for_timeout(500)
        assert not errors,errors
        expect(p.locator("#pairButton")).to_have_text("Cloud")
        p.locator("#composer input").fill("Remind me in 15 minutes to check the oven")
        p.locator("#send").click()
        expect(p.locator(".reply")).to_contain_text("Cloud reminder #1")
        def chat(text,expected):
            count=p.locator(".reply").count()
            p.locator("#composer input").fill(text)
            p.locator("#send").click()
            expect(p.locator(".reply").nth(count)).to_contain_text(expected)
        chat("Actually, make it 20 minutes.","check the oven")
        chat("Actually, move it to seven tomorrow.","7 AM or 7 PM")
        chat("Evening","7:00 PM")
        chat("Illa, atha pathu nimisham ku maathu.","check the oven")
        chat("Snooze it for fifteen minutes","check the oven")
        chat("Cloud naalaiku ezhu ku read nu remind pannu","7 AM or 7 PM")
        chat("Kaalai","Cloud reminder #2")
        stored=p.evaluate("""async()=>{
          const r=await fetch('/cloud/reminders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'list'})})
          const {now,items}=await r.json()
          const next=new Date(now)
          next.setDate(next.getDate()+1)
          next.setHours(7,0,0,0)
          return items.map(r=>[r.title,Math.round((r.due-now)/60000),r.due===next.getTime()])
        }""")
        assert len(stored)==2 and stored[0][:2]==["check the oven",15] and stored[1][0]=="read" and stored[1][2],stored
        print("PASS original titles, 15-minute correction and tomorrow at 7 AM in browser time")
        chat("List cloud reminders","check the oven")
        chat("Cancel it","Which cloud reminder")
        chat("Number two","Removed cloud reminder #2")
        print("PASS follow-up rescheduling and clarification with Windows disconnected")
        p.locator("#settings").click()
        p.locator("#openReminders").click()
        items=p.locator("#reminderRows")
        expect(items).to_contain_text("check the oven")
        portfolio=p.locator("#portfolioPush")
        push=p.locator("#pushReminders")
        failures=["portfolio"]
        delayed=[]
        actions=[]
        def interrupt(route):
            action=route.request.post_data_json.get("action")
            actions.append(action)
            if delayed==["wait"] and action=="portfolio":
                delayed[0]=route
                return
            if failures and route.request.post_data_json.get("action")==failures[0]:
                failures.pop(0)
                return route.abort()
            route.continue_()
        p.route("**/cloud/reminders",interrupt)
        portfolio.click()
        expect(portfolio).to_be_enabled()
        expect(push).to_have_text("Turn off notifications")
        expect(portfolio).to_have_attribute("aria-pressed","false")
        failures.append("list")
        p.goto(url+"/?reminders=1")
        expect(p.locator("#reminderStatus")).to_contain_text("Retry")
        expect(push).to_be_disabled()
        expect(portfolio).to_be_disabled()
        assert not failures
        p.locator("#retryReminders").click()
        expect(push).to_have_text("Turn off notifications")
        push.click()
        expect(p.locator("#reminderStatus")).to_have_text("Notifications disabled.")
        print("PASS partial opt-in, offline list, retry and restored settings")
        p.locator("#pushReminders").click()
        expect(p.locator("#reminderStatus")).to_have_text("Notifications enabled.")
        portfolio=p.locator("#portfolioPush")
        delayed.append("wait")
        portfolio.click()
        for _ in range(60):
            if delayed[0]!="wait":break
            p.wait_for_timeout(50)
        assert delayed[0]!="wait",actions
        before=actions.count("list")
        p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        p.wait_for_timeout(150)
        assert actions.count("list")==before,actions
        expect(p.locator("#reminderTitle")).to_be_disabled()
        with p.expect_request(lambda r:r.url.endswith("/cloud/reminders") and r.post_data_json["action"]=="list"):
            delayed.pop().continue_()
        expect(portfolio).to_be_enabled()
        expect(portfolio).to_have_attribute("aria-pressed","true")
        print("PASS foreground refresh waits for in-flight alert change")
        reconnect=p.locator("#repairAlerts")
        for state in ["delete localStorage.fakeDevice","localStorage.fakeDevice='replacement'"]:
            before=actions.count("subscribe")
            p.evaluate(state)
            p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(reconnect).to_be_visible()
            expect(p.locator("#portfolioHint")).to_contain_text("Reconnect")
            assert actions.count("subscribe")==before
            reconnect.click()
            expect(reconnect).to_be_hidden()
            expect(portfolio).to_be_enabled()
            expect(portfolio).to_have_attribute("aria-pressed","true")
            assert actions.count("subscribe")==before+1
        print("PASS missing and replaced subscriptions require explicit reconnection")
        def simulated_acceptances(route):
            response=route.fetch()
            payload=response.json()
            payload["acceptedBySite"]={"aws":1704067200000,"firebase":1704153600000}
            route.fulfill(response=response,json=payload)
        p.route("**/cloud/reminders",simulated_acceptances,times=1)
        p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        hint=p.locator("#portfolioHint")
        expect(hint).to_contain_text("AWS ·")
        expect(hint).to_contain_text("Firebase ·")
        expect(hint).to_contain_text("delivery is unconfirmed")
        print("PASS independent AWS and Firebase acceptance display with simulated times")
        p.goto(url+"/?reminders=1")
        expect(portfolio).to_have_attribute("aria-pressed","true")
        portfolio.click()
        expect(portfolio).to_have_attribute("aria-pressed","false")
        expect(p.locator("#pushReminders")).to_have_text("Turn off notifications")
        print("PASS portfolio opt-in, reload and independent opt-out with desktop disconnected")
        p.evaluate("delete localStorage.fakeDevice; document.dispatchEvent(new Event('visibilitychange'))")
        expect(reconnect).to_have_text("Reconnect notifications")
        reconnect.click()
        expect(reconnect).to_be_hidden()
        expect(portfolio).to_have_attribute("aria-pressed","false")
        print("PASS notification recovery preserves portfolio opt-out")
        p.locator("#pushReminders").click()
        expect(p.locator("#reminderStatus")).to_have_text("Notifications disabled.")
        p.locator("#reminderTitle").fill("Read <b>chapter</b>")
        p.locator("#reminderDue").fill((datetime.now()+timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M"))
        p.locator("#reminderForm button").click()
        expect(items.locator("article")).to_have_count(2)
        assert items.locator('b').count()==0
        assert p.locator("#cloudReminders").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        p.goto(url+"/?reminders=1")
        expect(items.locator("article")).to_have_count(2)
        items.get_by_text("Cancel").first.click()
        expect(items.locator("article")).to_have_count(1)
        items.get_by_text("Cancel").click()
        expect(items.locator("article")).to_have_count(0)
        p.evaluate("""async()=>{
           const now=Date.now()
           const res=await fetch('/cloud/reminders',{method:'POST',headers:{'Content-Type':'application/json'},
              body:JSON.stringify({action:'add',requestId:now+'-'+crypto.randomUUID(),due:now+2000,title:'Check on lunch'})})
           if(!res.ok)throw Error('Reminder rejected')
        }""")
        p.locator("#cloudReminders .row button").click()
        expect(p.locator("#reminderNotice")).to_have_text("1 reminder due",timeout=8000)
        p.locator("#reminderNotice").click()
        items.get_by_text("Snooze 10 min").click()
        expect(items.get_by_text("Cancel")).to_be_visible()
        p.locator("#cloudReminders .row button").click()
        expect(p.locator("#reminderNotice")).to_be_hidden()
        assert not errors,errors
        print("PASS due banner and snooze")
        print("PASS PC offline, cloud chat, service worker registration, simulated push enable/disable, date picker, reload, cancel")
        # Route only the microphone transcript and speech audio. All reminder
        # writes go through the real Worker and its local Durable Object.
        import base64,io,wave
        clip=io.BytesIO()
        with wave.open(clip,"wb") as audio:
            audio.setparams((1,2,16000,0,"NONE","NONE"))
            audio.writeframes(bytes(16000*2*8))
        spoken=["Remind me in 30 minutes to water the plants","Mira, actually, make it 20 minutes.","end call"]
        p.on("dialog",lambda d:d.accept())
        p.route("**/recorder.js",lambda route:route.fulfill(path=root/"cloud/companion/recorder.js",content_type="text/javascript"))
        p.route("**/cloud/dictate",lambda route:route.fulfill(json={"text":spoken.pop(0) if spoken else "end call"}))
        p.route("**/cloud/speak",lambda route:route.fulfill(json={"mp3":base64.b64encode(clip.getvalue()).decode()}))
        p.evaluate("""()=>{
          navigator.mediaDevices.getUserMedia=async()=>{
            const ctx=new AudioContext(),dest=ctx.createMediaStreamDestination(),tone=ctx.createOscillator()
            const gain=ctx.createGain()
            gain.gain.value=.08
            tone.connect(gain).connect(dest)
            tone.start(ctx.currentTime+.14)
            tone.stop(ctx.currentTime+.74)
            return dest.stream
          }
        }""")
        p.locator("#call").click()
        try:
            expect(p.locator(".reply").nth(1)).to_contain_text("water the plants",timeout=12000)
        except AssertionError:
            print(ascii(p.locator("body").inner_text()),spoken,errors)
            raise
        expect(p.locator("#call")).to_have_text("Call",timeout=13000)
        delays=p.evaluate("""async()=>{
          const res=await fetch('/cloud/reminders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'list'})})
          const data=await res.json()
          return data.items.filter(r=>r.title==='water the plants').map(r=>r.due-data.now)
        }""")
        assert len(delays)==1 and 1170000<delays[0]<=1200000 and not errors,(delays,errors)
        spoken.extend(["Schedule my cloud briefing every Monday at seven", "Mira, morning.", "Mira, actually, make it 8 AM.", "end call"])
        index=p.locator(".reply").count()
        p.locator("#call").click()
        expect(p.locator(".reply").nth(index)).to_contain_text("7 AM or 7 PM",timeout=15000)
        expect(p.locator(".reply").nth(index+1)).to_contain_text("7:00 AM",timeout=15000)
        expect(p.locator(".reply").nth(index+2)).to_contain_text("8:00 AM",timeout=15000)
        expect(p.locator("#call")).to_have_text("Call",timeout=15000)
        print("PASS hands-free cloud briefing clarification and correction during playback")
        print("PASS call interruption moved one reminder from 30 to 20 minutes")
        chat("Add cloud task Review invoice","Added cloud task #1")
        chat("Rename it to Review invoice for April","Renamed cloud task #1")
        chat("Remind me about it in ten minutes","Review invoice for April")
        chat("Add cloud task Review invoice for May","Added cloud task #2")
        chat("Complete cloud task invoice","Which task")
        chat("The second one","Completed cloud task #2")
        chat("List cloud tasks","Review invoice for April")
        chat("Mark it done","Completed cloud task #1")
        chat("List cloud tasks","No open tasks")
        chat("List cloud reminders","Review invoice for April")
        assert not errors,errors
        print("PASS task rename, reminder, partial match, spoken selection and completion")
        spoken[:]=["Save that to my PC","Did it save?","Mira, cancel that save","end call"]
        count=p.locator(".reply").count()
        p.locator("#call").click()
        expect(p.locator(".reply").nth(count+2)).to_contain_text("was cancelled",timeout=22000)
        expect(p.locator("#call")).to_have_text("Call",timeout=12000)
        saved=p.evaluate('''async()=> (await (await fetch('/cloud/reports',{method:'POST',
          headers:{'Content-Type':'application/json'},body:'{"action":"list"}'})).json()).reports''')
        assert len(saved)==1 and saved[0]['status']=='cancelled' and not errors,(saved,errors)
        print("PASS hands-free cloud call save, status and cancellation")
        chat("Add a cloud task to submit my report and remind me tomorrow at seven","7 AM or 7 PM")
        chat("Evening","7:00 PM")
        expect(p.locator(".reply").last).to_contain_text("Added cloud task #3")
        chat("Rename it to Submit final report","Updated its reminder too")
        chat("List cloud reminders","Submit final report")
        chat("List cloud tasks","Submit final report")
        chat("Mark it done","Removed its reminder")
        chat("List cloud reminders","Review invoice for April")
        expect(p.locator(".reply").last).not_to_contain_text("Submit final report")
        chat("List cloud tasks","No open tasks")
        assert not errors,errors
        print("PASS combined task and alert, period correction, rename, completion and independent reminders")
        chat("Mira, could you remind me to return books tomorrow at seven and add it to my task list?","7 AM or 7 PM")
        chat("Morning","7:00 AM")
        chat("Rename it to Return library books","Updated its reminder too")
        chat("Move it to eight tomorrow","8 AM or 8 PM")
        chat("Evening","8:00 PM")
        chat("Mark it done","Removed its reminder")
        chat("List cloud tasks","No open tasks")
        assert not errors,errors
        print("PASS reminder-first phrasing, chained edits, time clarification and completion")
        paired=p.evaluate("""async()=>{
          const requestId=Date.now()+'-'+crypto.randomUUID()
          const request=async text=>await (await fetch('/cloud/turn',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({requestId,text,zone:'Asia/Kolkata'})})).json()
          const results=await Promise.all([1,2].map(()=>request('Add cloud task pack samples and remind me in 2 hours')))
          const tasks=await request('List cloud tasks'),reminders=await request('List cloud reminders')
          return [results.filter(r=>r.duplicate).length,tasks.reply,reminders.reply]
        }""")
        assert paired[0]==1 and paired[1].count("pack samples")==paired[2].count("pack samples")==1,paired
        print("PASS simultaneous retries produced exactly one task and one reminder")
        chat("Add cloud task Test agenda selection","Added cloud task")
        spoken[:]=["Show my cloud agenda for tomorrow","Mira, what about today?","end call"]
        count=p.locator(".agenda").count()
        p.locator("#call").click()
        expect(p.locator(".agenda").nth(count+1)).to_contain_text("Test agenda selection",timeout=20000)
        expect(p.locator("#call")).to_have_text("Call",timeout=15000)
        assert not errors,errors
        print("PASS voice call switched agenda days during playback")
        b.close()
finally:
    server.stdin.close()
    server.wait(timeout=8)
