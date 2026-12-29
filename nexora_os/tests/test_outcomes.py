import pytest
from contextlib import nullcontext
from datetime import date
from fastapi import HTTPException
from backend import settings_goals as s, web_goals as web, presence, embedded_browser


class Device:
    def __init__(self):
        self.state = {"brightness":("panel",30), "sound":("speaker",88,True), "pointer":("Windows",10)}
        self.writes = []
    def read(self,k):
        return self.state[k]
    def write(self,k,old,new,stop):
        stop()
        self.writes.append(k)
        self.state[k]=new


@pytest.fixture
def setup(monkeypatch,tmp_path):
    d=Device()
    monkeypatch.setattr(s,"windows",lambda:nullcontext(d))
    monkeypatch.setattr(s,"_last",{})
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("Unexpected approval"))
    return d


def ask(text,**kwargs):
    return presence.routes().routes[0].endpoint(presence.Conversation(text=text,**kwargs))


def test_meeting(setup):
    original=setup.state.copy()
    assert ask("Kai, please get my laptop ready for a meeting",conversation_only=True)["verified"]
    assert setup.state["sound"]==("speaker",55,False)
    assert setup.state["brightness"]==("panel",45)
    assert ask("Get my laptop ready for a meeting")["verified"]
    assert len(setup.writes)==2
    assert ask("Undo my settings changes")["verified"]
    assert setup.state==original


def test_manual_change(setup):
    assert ask("My mouse is too fast")["verified"]
    setup.state["pointer"]=("Windows",5)
    assert not ask("undo my settings changes")["verified"]
    assert len(setup.writes)==1


def test_absent(setup):
    del setup.state["sound"]
    assert not ask("Get my pc ready for a meeting")["verified"]
    assert not setup.writes
    assert ask("My screen is too dim")["verified"]


def test_mismatch(setup):
    setup.write=lambda *a:None
    assert not ask("Make my screen easier to read")["verified"]


@pytest.mark.parametrize("text",["don't save battery","how do i save battery","save battery then delete files","type save battery","my mouse is too slow?"])
def test_ignore(text):
    assert not s.parse(text)


def test_remote(setup):
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text="save battery"))
    assert exc.value.status_code==403 and not setup.writes


def test_form_flow(setup,monkeypatch):
    calls=[]
    def send(req):
        calls.append(req.verb)
        req.finish(True,{"survey":["https://example.org","id",["name","email"],[]],"populate":"checked"}.get(req.verb,"ok"))
    monkeypatch.setattr(embedded_browser.available,"is_set",lambda:True)
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",send)
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    r=ask("Register me for https://example.org/event")
    assert r["web_ref"] and r["private"]
    assert not ask("Name: Alex, Email: a@example.org",web_ref=r["web_ref"])["verified"]
    assert calls==["visit","survey"]
    assert web.parse("Name: Alex",r["web_ref"])[0]=="expired"
    monkeypatch.setattr(presence,"confirm",lambda _,msg:"https://example.org" in msg)
    r=ask("apply for this event")
    assert ask("name: Alex, email: a@example.org",web_ref=r["web_ref"])["verified"]
    assert calls[-1]=="populate"


def test_compare():
    page="""3 Trains found between Chennai (MAS) to Bengaluru (SBC) on Tue, 22 Dec 2026
12345 FAST
06:00 MAS 02h 00m 08:00 SBC
CC ₹300 WL 5
12346 LESS
07:00 MAS 04h 00m 11:00 SBC
SL ₹100 AVL 1
12347 QUICK
09:00 MAS 03h 00m 12:00 SBC
CC ₹200 AVL 3
"""
    def compare(pref,day=None):
        return web.compare(page,"Chennai","Bengaluru",pref,day)
    assert "LESS" in compare("cheapest")[1].splitlines()[2]
    assert "QUICK" in compare("fastest")[1].splitlines()[2]
    assert not compare("",date(2026,12,23))[0]


def test_link():
    actions=[]
    def run(k,v=""):
        actions.append(k)
        return True,("https://example.org","t",["name","email"] if len(actions)>1 else [],["https://example.org/register"])
    ok,msg=web.execute(("event","this event"),run,None)
    assert ok and msg.ref and actions==["survey","visit","survey"]

def test_best_options(monkeypatch):
    from backend import research_sources as sources
    assert embedded_browser.parse("Find the best earbuds for running")==("research",("best earbuds for running",False))
    assert embedded_browser.parse("Compare https://a.com and https://b.com and pick the best for battery life")==("rank",(["https://a.com","https://b.com"],"best option for battery life"))
    def respond(body):
        assert "tradeoffs" in body.text and "battery life" in body.text
        return "A has more battery life [1] than B [2]."
    monkeypatch.setattr(presence,"answer",respond)
    rows=[sources.Source(k,"https://"+k+".com",k+" battery","test") for k in ("a","b")]
    assert "more battery" in sources.comparison(rows,"best option for battery life",lambda:None)


def test_keep_preference():
    task=web.parse("Find the cheapest train")
    ok,reply=web.execute(task,None,None)
    assert web.parse("Chennai to Bengaluru tomorrow",reply.ref)==("train",("cheapest","Chennai","Bengaluru","tomorrow"))

ROUTE="3 Trains found between Chennai (MAS) to Bengaluru (YPR) on Tue, 22 Dec 2026"
def train_page(day,status="AVL 5",price=500):
    return f"""MAS - Chennai
YPR - Yesvantpur
{day.day} {day:%b, %a}
12345Quick
06:00 MAS
02h 30m
08:30 YPR
CC
₹{price}
{status}
23456Slow
07:00 MAS
04h 00m
11:00 YPR
2S
₹120
Regret
"""


def test_multi_day_comparison():
    calls=[]
    def run(action,arg=""):
        calls.append((action,arg))
        if action=="timetable":
            return True,ROUTE
        if action=="dated_trains":
            day=int(arg.split("/")[-1][:2])
            return True,train_page(date(2030,1,day),"WL 2" if day==1 else "AVL 10",{1:150,2:450,3:300}[day])
        return True,"ok"
    task=web.parse("Compare cheapest trains from Chennai to Bengaluru on 2030-01-01, 2030-01-02 and 2030-01-03")
    ok,reply=web.execute(task,run,None)
    assert ok and "Compared 3 of 3" in reply
    assert "2030-01-03" in reply.splitlines()[1] and "₹300" in reply.splitlines()[2]
    assert [a for a,_ in calls]==["visit","timetable"]+["visit","dated_trains"]*3
    assert web.parse("what about tomorrow?",reply.ref)==("train",("cheapest","Chennai","Bengaluru","tomorrow"))


@pytest.mark.parametrize("replace",["YPR - ","MAS - ","1 Jan, "])
def test_reject_wrong_station_or_date(replace):
    day=date(2030,1,1)
    def fake(action,arg):
        return True,train_page(day).replace(replace,"different")
    ok,msg,_=web.dated(fake,web.route(ROUTE,"Chennai","Bengaluru"),"Chennai","Bengaluru","",day)
    assert not ok and "couldn't verify" in msg


def test_no_sold_out_recommendation():
    day=date(2030,1,1)
    ok,msg,_=web.dated(lambda *args:(True,train_page(day,"Not Available")),
        web.route(ROUTE,"Chennai","Bengaluru"),"Chennai","Bengaluru","",day)
    assert ok and "Timetable only" in msg and "My pick" not in msg


def test_cancel_stops_multi_day():
    calls=[]
    def run(action,arg=""):
        calls.append(action)
        if action=="timetable":
            return True,ROUTE
        return (False,"Browser hidden.") if action=="dated_trains" else (True,"ok")
    ok,msg=web.execute(web.parse("find trains from Chennai to Bengaluru today or tomorrow"),run,None)
    assert not ok and msg=="Browser hidden." and len(calls)==4


def test_dashboard_voice_wake(setup,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**k:"Room conversation")
    result=ask("Get my laptop ready for a meeting",conversation_only=True)
    assert "Nothing ran" in result["reply"] and not setup.writes
    result=ask("Get my laptop ready for a meeting",conversation_only=True,wake_detected=True)
    assert result["verified"] and setup.writes==["brightness","sound"]
    assert "55 percent" in " ".join(t["text"] for t in result["delivery"])
    assert "→" not in result["spoken_summary"] and "88" not in result["spoken_summary"]
    result=ask("brightness konjam kammi pannu",conversation_only=True,wake_detected=True)
    assert "maathitten" in result["spoken_summary"] and setup.state["brightness"][1]==30
    with pytest.raises(HTTPException):
        presence.routes(remote=True,registered=True).routes[0].endpoint(
            presence.Conversation(text="Kai, make it louder",conversation_only=True,wake_detected=True))


def test_train_conversation(setup,monkeypatch):
    monkeypatch.setattr(embedded_browser.available,"is_set",lambda:True)
    actions=[]
    def send(req):
        actions.append(req.verb)
        if req.verb=="timetable":
            req.finish(True,ROUTE)
        elif req.verb=="dated_trains":
            req.finish(True,train_page(date.today()))
        else:
            req.finish(True,"visited")
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",send)
    prompt=ask("Can you find the cheapest train?",conversation_only=True,wake_detected=True)
    assert prompt["delivery"] and "travelling" in prompt["spoken_summary"] and not actions
    assert not web.spoken_followup("send this to someone",prompt["web_ref"])
    result=ask("Chennai to Bengaluru today",web_ref=prompt["web_ref"],conversation_only=True)
    assert actions==["visit","timetable","visit","dated_trains"]
    assert result["verified"] and result["private"] and result["delivery"]
    assert "500 rupees" in result["spoken_summary"] and "Nothing is booked" in result["spoken_summary"]
    assert "https" not in str(result["delivery"])
    tanglish=ask("What about today?",web_ref=result["web_ref"],conversation_only=True,language="tanglish")
    assert "கிளம்பும்" in tanglish["spoken_summary"]
    assert not web.spoken_followup("find trains from Madurai to Chennai",tanglish["web_ref"])
    assert not web.spoken_followup("register me for this event",tanglish["web_ref"])


@pytest.mark.parametrize("status",["WL 22","Regret","RAC 2"])
def test_no_confirmed_ticket_in_speech(status):
    day=date.today()
    ok,reply,_=web.dated(lambda *args:(True,train_page(day,status)),
        web.route(ROUTE,"Chennai","Bengaluru"),"Chennai","Bengaluru","",day)
    summary=web.speak_train(reply,ok,"english")
    assert "rupees" not in summary and ("no confirmed seat" in summary or "couldn't verify" in summary)


def test_tanglish_train():
    from backend.tamil_voice import tamil_script
    assert web.parse("naalaiku Chennai la irundhu Bengaluru ku cheapest train paaru")==(
        "train",("cheapest","Chennai","Bengaluru","tomorrow"))
    assert web.parse("Chennai to Madurai train search pannu")==("train",("best","Chennai","Madurai",None))
    assert "நூற்று அறுபது ரூபாய்" in tamil_script("Ticket 160 rupees")
    assert "தொண்ணூற்று ஐந்து சதவீதம்" in tamil_script("95 percent")
    assert "அஞ்சு பூஜ்ஜியம் பூஜ்ஜியம்" in tamil_script("Train 500")


def test_side_by_side_fares_and_bad_times():
    page = ROUTE + """
12345 EXPRESS
06:00 MAS 02h 00m 08:00 YPR
SL ₹170 WL 3 CC ₹1,200 AVL 5 2S ₹500 AVL 4
12346 LOCAL
06:00 MAS 03h 15m 09:15 YPR
CC ₹250 AVL 4
12347 INVALID
25:40 MAS 00h 05m 25:45 YPR
CC ₹5 AVL 2
"""
    ok,reply=web.compare(page,"Chennai","Bengaluru","fastest",None)
    assert ok and "₹500 2S AVL 4" in reply.splitlines()[2],reply
    assert "75 minutes for ₹250 more" in reply and "2 of 3" in reply
    assert "INVALID" not in reply
    assert "LOCAL" in web.compare(page,"Chennai","Bengaluru","earliest",None)[1].splitlines()[2]
    assert "₹1,200" not in reply


def test_unknown_fare_does_not_borrow_availability():
    page=ROUTE+"\n12345 LOCAL\n06:00 MAS 03h 00m 09:00 YPR\nSL ₹80 CC ₹900 AVL 4\n"
    ok,reply=web.compare(page,"Chennai","Bengaluru","cheapest",None)
    assert ok and "₹900 CC AVL 4" in reply and "₹80" not in reply


def test_registration_partial_and_cancel(setup,monkeypatch):
    calls=[]
    def send(req):
        calls.append(req.verb)
        if req.verb=="survey":
            req.finish(True,["https://example.org","test",["name","email","attendance"],[],
                    dict(required=["name","email","attendance"],choices={"attendance":["Online","In person"]})])
        else:
            req.finish(True,"Filled and checked.")
    approvals=[]
    monkeypatch.setattr(embedded_browser.available,"is_set",lambda:True)
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",send)
    monkeypatch.setattr(presence,"confirm",lambda _,msg:approvals.append(msg) or True)
    form=ask("Apply for this event")
    assert form["registration"]["host"]=="https://example.org"
    partial=ask("Name: Alex",web_ref=form["web_ref"])
    assert partial["registration"]["ready"]==["name"] and "Alex" not in str(partial)
    assert calls==["survey"] and not approvals
    bad=ask("email: wrong",web_ref=partial["web_ref"])
    assert not bad["verified"] and bad["registration"]["ready"]==["name"]
    second=ask("email: test@example.org",web_ref=bad["web_ref"])
    assert not web.parse("open chrome",second["web_ref"])
    assert web.parse("company: Inniku",second["web_ref"])[1][1]=="company: Inniku"
    bad=ask("Attendance: unknown",web_ref=second["web_ref"])
    assert not bad["verified"] and calls==["survey"]
    result=ask("Online",web_ref=bad["web_ref"])
    assert result["verified"] and calls==["survey","populate"]
    assert len(approvals)==1 and "test@example.org" in approvals[0] and "Online" in approvals[0]
    form=ask("Apply for this event")
    pending=ask("Name: Alex",web_ref=form["web_ref"])
    assert "Discarded" in ask("cancel",web_ref=pending["web_ref"])["reply"]
    assert not web._pending
    assert not ask("Email: test@example.org",web_ref=pending["web_ref"])["verified"]
    assert calls==["survey","populate","survey"]


def test_registration_secret_or_ambiguous():
    def refuse(*args):
        pytest.fail("Unexpected approval")
    def survey(action, *args):
        assert action=="survey"
        return True,["https://example.org","test",["name","email"],[],dict(required=["name","email"])]
    ok,prompt=web.execute(("event","this event"),survey,refuse)
    assert ok
    ok,retry=web.execute(web.parse("name: password",prompt.ref),survey,refuse)
    assert not ok and retry.registration["ready"]==[]
    assert not web.execute(("event","this event"),lambda *_:(True,["host","test",[],[],dict(ambiguous=True)]),refuse)[0]
