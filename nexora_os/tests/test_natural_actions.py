"""Natural requests through the real local router. No personal windows or external sends."""
from types import SimpleNamespace
from pathlib import Path
import os
import pytest
from backend import presence, task_intent, live_keyboard, embedded_browser, page_actions, calculator_action, local_navigation


@pytest.fixture
def turn(tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("Unexpected chat fallback"))
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("Unexpected launch"))
    monkeypatch.setattr(presence,"confirm",lambda *a:False)
    monkeypatch.setattr(embedded_browser,"available",SimpleNamespace(is_set=lambda:True))
    handler=next(r.endpoint for r in presence.routes().routes if r.path.endswith('/turn'))
    return lambda text,**kw:handler(presence.Conversation(text=text,**kw))


@pytest.mark.parametrize("command,expected",[
    ("Open Windows Calculator and calculate 25% of 240. Don't close other apps","60"),
    ("Now use the calculator to work out 25% of 240","60"),
    ("Could you use Windows Calculator to compute 12.5 percent of 64 without closing other windows?","8"),
    ("Launch calc and evaluate 33% of 900","297"),
])
def test_verified_math(turn,command,expected,monkeypatch):
    monkeypatch.setattr(calculator_action,"operate",lambda stages,*args:stages[-1][-1])
    result=turn(command)
    assert result["verified"] and " = "+expected+"\n" in result["reply"]
    monkeypatch.setattr(calculator_action,"operate",lambda *args:0)
    result=turn(command)
    assert not result["verified"] and "couldn't verify" in result["reply"]


@pytest.mark.parametrize("command,expected",[("17 times 23? just the answer","391"),("Just the answer: -6 * 11","-66"),("What is 18% of 50?","9"),("44 divided by 8. Answer only.","5.5")])
def test_number(turn,command,expected):
    result=turn(command)
    assert result["reply"]==result["spoken_summary"]==expected


def test_article(turn,monkeypatch):
    seen=[]
    def put(job):
        seen.append(job.value)
        job.finish(True,(job.value,"Moon - Wikipedia","A"*150))
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",put)
    assert turn("hey, can u open the Wikipedia page about the Moon in the browser?")["verified"]
    assert seen==["https://en.wikipedia.org/wiki/Moon"]
    assert not turn("please visit the Wikipedia article on Jupiter")["verified"]
    assert seen[-1].endswith("/Jupiter")
    before=seen.copy()
    turn("open Saturn on Wikipedia",conversation_only=True)
    assert seen==before


def test_caption_and_facts(turn,monkeypatch):
    def put(job):
        if job.verb=="capture":
            return job.finish(True,(job.value,"Mars - Wikipedia","Text"*50))
        if job.value=="caption":
            return job.finish(True,(2,[("Exact caption!","Moon",True,False)],"https://example.org/photo"))
        job.finish(True,(2,[("Mean radius","3389.5±0.2 km[b]"),("Satellites","2 (Phobos and Deimos)")],"https://en.wikipedia.org/wiki/Mars"))
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",put)
    assert turn("Look at the page currently on screen and read the exact caption beneath the Moon photo")["reply"]=="Exact caption!"
    result=turn("Open the Wikipedia page about Mars, then use that page to tell me its mean radius and number of moons in exactly two bullet points. Don't close other apps.")
    assert result["verified"] and result["reply"].splitlines()==["- Mean radius — 3389.5±0.2 km","- Satellites — 2 (Phobos and Deimos)"]
    assert not page_actions.caption("read the caption beneath the train photo",[("A","train",True,False),("B","train",True,False)])[0]


def test_page_arithmetic():
    ok,text=page_actions.facts("find perigee and apogee in km, subtract and report three bullets",[("Perigee","362600 km (356400–370400 km)"),("Apogee","405400 km (404000–406700 km)")])
    assert ok and "42,800 km" in text and "50,300 km" in text and len(text.splitlines())==3
    assert not page_actions.facts("difference of height and width",[("Height","25 cm"),("Width","30 m")])[0]
    assert "43 kg" in page_actions.facts("sum of tare and payload",[("Tare","3 kg"),("Payload","40 kg")])[1]


@pytest.mark.parametrize("case",["facts","caption","declined","redirect","reload","different","expired","missing"])
def test_result_read(turn,monkeypatch,case):
    seen=[]
    destination="https://example.org/lake"
    def put(job):
        seen.append(job)
        if job.verb=="visit":
            return job.finish(True,"Loaded")
        if job.verb=="result_visit":
            if case=="redirect":
                return job.finish(False,"Unexpected redirect")
            if case!="missing":
                job.loaded_page=(17,destination)
            return job.finish(True,"Opened")
        assert job.verb=="page_evidence"
        if job.value=="results":
            return job.finish(True,(14,[["Other","https://example.org/one"],["Lake",destination]],seen[0].value))
        assert job.expected_page==(17,destination)
        rows=[("Lake at dawn","lake",True,False)] if case=="caption" else [("Depth","81 m"),("Width","504 m")]
        job.finish(True,(18 if case=="reload" else 17,rows,destination+"/other" if case=="different" else destination))
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",put)
    approvals=[]
    def approve(*args):
        approvals.append(args)
        if len(approvals)==2 and case=="expired":
            page_actions._pending.clear()
        return len(approvals)==1 or case!="declined"
    monkeypatch.setattr(presence,"confirm",approve)
    ref=turn("Search the web for mountain lakes")["result_ref"]
    prompt=("Visit result #2 and read the caption under the lake photo" if case=="caption"
            else "Could you open the second search result, then tell me its depth and width in exactly two bullets?")
    result=turn(prompt,result_ref=ref)
    assert len(approvals)==2 and destination in approvals[-1][-1]
    if case in ("facts","caption"):
        assert result["verified"],result
        assert result["reply"]==("Lake at dawn" if case=="caption" else "- Depth — 81 m\n- Width — 504 m")
    else:
        assert not result["verified"] and "81 m" not in result["reply"],result
    if case in ("expired","declined"):
        assert all(job.verb!="result_visit" for job in seen)
    if case in ("redirect","missing"):
        assert seen[-1].verb=="result_visit"


@pytest.mark.parametrize("case",["spoken","typed","expired","wrong token","declined","other intent"])
def test_spoken_search_scope(turn,monkeypatch,case):
    seen=[]
    approved=[]
    clock=[100.]
    monkeypatch.setattr(page_actions,"time",SimpleNamespace(monotonic=lambda:clock[0]))
    def put(job):
        seen.append(job.verb)
        if job.verb=="page_evidence":
            return job.finish(True,(9,[["Lake","https://example.org/lake"]],page_actions.SEARCH+"lakes"))
        job.finish(True,"Loaded")
    def confirm(*args):
        approved.append(args)
        return len(approved)==1 or case!="declined"
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",put)
    monkeypatch.setattr(presence,"confirm",confirm)
    spoken=case!="typed"
    ref=turn("Search the web for lakes",conversation_only=spoken,wake_detected=spoken,language="tanglish")["result_ref"]
    if case=="expired":
        clock[0]+=31
    command="Search for cities" if case=="other intent" else "Open result number one"
    result=turn(command,conversation_only=True,result_ref="b"*32 if case=="wrong token" else ref)
    assert bool(result.get("verified"))==(case=="spoken"),result
    assert len(approved)==(2 if case in ("spoken","declined") else 1)
    assert seen==["visit","page_evidence"]+(["page_evidence","result_visit"] if case=="spoken" else [])


@pytest.mark.parametrize("text,index",[
    ("open the 3rd one","3"),("show me number seven","7"),("visit the fourth one","4"),
    ("go to #10","10")])
def test_rank_requires_search_context(text,index):
    assert task_intent.parse(text) is None
    assert task_intent.parse(text,result_context=True)==task_intent.Intent("result",index,True)
    assert not task_intent.parse(text+" and send the form",result_context=True)


def test_search(turn,monkeypatch):
    from urllib.parse import parse_qs,urlsplit
    seen=[]
    generation=[1]
    def put(job):
        seen.append(job)
        if job.verb=="page_evidence":
            job.finish(True,(generation[0],[["One","https://example.org/one"],["Two","https://example.org/two"]],seen[0].value))
        else:
            job.finish(True,"Loaded")
    monkeypatch.setattr(embedded_browser.requests,"put_nowait",put)
    request="Search the web for NASA Artemis program and show me the results"
    assert not turn(request)["verified"] and not seen
    monkeypatch.setattr(presence,"confirm",lambda *a:True)
    ref=turn(request)["result_ref"]
    assert parse_qs(urlsplit(seen[0].value).query)=={"q":["NASA Artemis program"]}
    assert turn("Open the first result from that search",result_ref=ref)["verified"]
    assert seen[-1].verb=="result_visit" and "example.org/one" in seen[-1].value
    assert not turn("open the first result",result_ref=ref)["verified"]
    ref=turn(request)["result_ref"]
    generation[0]+=1
    assert not turn("Go to the second search result",result_ref=ref)["verified"]
    assert seen[-1].verb=="page_evidence"


def test_folder(turn,monkeypatch):
    seen=[]
    def folder(action,key,stop):
        seen.append((action.value,action.follow,key))
        return True,"Verified"
    monkeypatch.setattr(local_navigation,"folder",folder)
    turn("Open File Explorer to the Downloads folder")
    turn("Now go to Downloads in that window",window_ref="1"*32)
    turn("Could you show my pictures in Windows Explorer?")
    assert seen==[("downloads",False,""),("downloads",True,"1"*32),("pictures",False,"")]


def test_format(turn):
    result=turn("Summarize in exactly two bullets: Riya will send a report by 3 pm and Arun will review it at 5 pm.")
    assert result["reply"].splitlines()==["- Riya will send a report by 3 pm","- Arun will review it at 5 pm."]
    result=turn("Give a summary in three bullet points: North grew; West held; South fell.")
    assert result["reply"].splitlines()==["- North grew","- West held","- South fell."]


@pytest.mark.parametrize("text,expected",[
    ("Hey, open Notepad and type exactly: Aeris test 4827. Don't save it or close any other apps","Aeris test 4827"),
    ("In the blank Notepad tab, type exactly Aeris test 4827. Don't save","Aeris test 4827"),
    ("Open a new blank Notepad window and type a three-line list: Trip list, Passport, Charger. Leave it unsaved and don't close or change any other apps.","Trip list\r\nPassport\r\nCharger"),
    ('Please open Notepad and write exactly: "Keep  spaces. Do not save."',"Keep  spaces. Do not save."),
    ('Open a new Notepad window without touching existing documents; write three lines "Project: Orion", "Color: blue", "Status: ready", then replace blue with green and leave it unsaved.',"Project: Orion\r\nColor: green\r\nStatus: ready"),
    ('Please start a fresh Notepad window and enter two lines: “North, East” and “South”. Change “East” to “West”, then replace South with Center. Keep it unsaved.',"North, West\r\nCenter"),
    ('Open Notepad and type 2 lines: "a" and "a", then replace all a with b and leave it unsaved.',"b\r\nb"),
    ('Open a new Notepad window. Do not touch any existing documents. Write the following three lines:\nProject: Orion\nColor: blue\nStatus: ready\nThen replace blue with green. Leave it open and unsaved.',"Project: Orion\r\nColor: green\r\nStatus: ready"),
    ('Open a fresh Windows Notepad window. Type these two lines exactly: "Coffee", "Tea". Replace Tea with Juice. Do not save.',"Coffee\r\nJuice"),
])
@pytest.mark.skipif(os.name!="nt",reason="Windows EDIT fixture")
def test_isolated_native_editor(turn,monkeypatch,text,expected):
    import win32gui as gui,win32con as con
    from backend import desktop_context as context
    window=gui.CreateWindowEx(con.WS_EX_NOACTIVATE,"Static","Untitled - Notepad",con.WS_POPUP|con.WS_VISIBLE,-3000,-3000,300,200,0,0,0,None)
    try:
        edit=gui.CreateWindowEx(0,"Edit","",con.WS_CHILD|con.WS_VISIBLE|con.ES_MULTILINE,0,0,250,140,window,0,0,None)
        target=context.Target(window,os.getpid(),"notepad")
        monkeypatch.setattr(context,"target_for",lambda h,*a:target if h==window else None)
        started=[]
        def launch(name):
            assert name=="notepad"
            started.append(window)
            return window
        existing=text.startswith("In the blank")
        monkeypatch.setattr(presence,"app_windows",lambda name:({window} if existing or started else set(),None))
        monkeypatch.setattr(presence,"launch",launch)
        monkeypatch.setattr(presence,"confirm",lambda *a:True)
        result=turn(text)
        assert result["verified"],result
        assert gui.GetWindowText(edit)==expected
        assert len(started)==int(not existing)
        gui.SendMessage(edit,con.EM_SETSEL,0,4)
        result=turn("In the blank Notepad tab, type exactly Other text. Don't save")
        assert not result["verified"] and gui.GetWindowText(edit)==expected
        assert gui.SendMessage(edit,con.EM_GETSEL,0,0)==4<<16
    finally:
        gui.DestroyWindow(window)

@pytest.mark.parametrize("suffix",['"a","b", then replace c with d','"a","a", replace a with x',
                                   '"a", "b", then replace a with b and email it','"a", "b", "c"',
                                   '"a", "b", then replace a with c and save it'])
def test_preflight_stops_before_opening_an_editor(turn,suffix):
    result=turn("Open a new Notepad window and type two lines: "+suffix)
    assert not result["verified"] and "No window was opened" in result["reply"]


@pytest.mark.parametrize("spoken",[True,False])
def test_checked_positive_integer(turn,spoken):
    result=turn("Without opening any apps, find the smallest positive integer that leaves remainder 3 when divided by 7, remainder 2 when divided by 5, and remainder 1 when divided by 3. Show how you checked it.",conversation_only=spoken)
    assert result["verified"] and "below 52" in result["reply"]
    for equation in ["52 = 7 × 7 + 3","52 = 5 × 10 + 2","52 = 3 × 17 + 1"]:
        assert equation in result["reply"]


@pytest.mark.parametrize("conditions,expected,ok",[
    ("0 mod 4 and 0 mod 6. Just the answer","12",True),
    ("1 modulo 4, 2 modulo 6","No solution",True),
    ("1 mod 11 and 1 mod 7","first positive integer",True),
    ("1 mod 0","positive divisor",False),
    ("3 mod 5 and is odd","separately",False),
    ("2 mod 997 and 3 mod 991","haven't checked",False),
])
def test_other_integer_problems(turn,conditions,expected,ok):
    result=turn("What's the least positive number with "+conditions)
    assert result["verified"]==ok and expected in result["reply"],result


def test_minimum_against_independent_candidate_sets():
    from backend.remainder_answer import solve
    for left in range(2,11):
        for right in range(2,11):
            for a in range(left):
                for b in range(right):
                    result=solve(f"Find the least positive integer with {a} mod {left} and {b} mod {right}. Just the answer")
                    common=set(range(a,left*right+1,left)).intersection(range(b,left*right+1,right))-{0}
                    assert result["verified"]
                    if common:
                        assert result["reply"]==str(min(common))
                    else:
                        assert result["reply"].startswith("No solution")


@pytest.mark.parametrize("text,answer",[
    ("(37 + 15) * 4 - 18","190"),
    ("17 times 23","391"),
    ("does 17 times 23 equal 393?","No. 17*23 = 391."),
    ("is 25% of 240 equal to 61?","No. 240*0.25 = 60."),
    ("without opening apps, calculate 42 * 19 and show how you checked it","42 * 19 = 798"),
    ("8 / 4 = 3","No. 8/4 = 2."),
    ("1/3*3","1"),
    ("0.1+0.2","0.3"),
    ("Is 1/3 + 1/3 equal to 2/3?","Yes. 1/3+1/3 = 2/3."),
    ("calculate 12 + 15, then double it. Show your work.","12 + 15 = 27\n27 * 2 = 54"),
])
def test_local_arithmetic(turn,text,answer):
    result=turn(text)
    assert result["verified"] and result["reply"]==answer and result["math_ref"],result


def test_corrections_use_whole_terms_only(turn):
    first=turn("17 times 23")
    revised=turn("Use 25 instead of 23",math_ref=first["math_ref"])
    assert revised["reply"]=="17 * 25 = 425"
    assert turn("change 17 to 18",math_ref=revised["math_ref"])["reply"]=="18 * 25 = 450"
    assert turn("Why?",math_ref=first["math_ref"])["reply"]=="17 * 23 = 391"
    repeated=turn("4+14+4+4.2")
    unclear=turn("replace 4 with 8",math_ref=repeated["math_ref"])
    assert not unclear["verified"] and "2 matches" in unclear["reply"]
    missing=turn("change 2 to 8",math_ref=unclear["math_ref"])
    assert not missing["verified"] and "0 matches" in missing["reply"]
    invalid=turn("10 / 2")
    assert not turn("replace 2 with 0",math_ref=invalid["math_ref"])["verified"]


def test_independent_math_challenges(turn,monkeypatch):
    from backend import math_dialog
    monkeypatch.setattr(math_dialog,"_problems",{})
    math=turn("What is 12+15*3?")
    puzzle=turn("Find the smallest positive integer with 3 mod 7, 2 mod 5 and 1 mod 3. Answer only.")
    assert puzzle["reply"]=="52"
    other=turn("Why isn't it 53?",math_ref=puzzle["math_ref"])
    assert all(f"leaves {a} instead of {b}" in other["reply"] for a,b in [(4,3),(3,2),(2,1)])
    bigger=turn("What about 157?",math_ref=other["math_ref"])
    assert "52 is smaller" in bigger["reply"]
    assert "Yes, 52 is the minimum" in turn("Is 52 correct?",math_ref=puzzle["math_ref"])["reply"]
    assert turn("show the steps",math_ref=math["math_ref"])["reply"]=="15 * 3 = 45\n12 + 45 = 57"
    assert turn("Could it be 81?",math_ref=math["math_ref"])["reply"]=="No. 12+15*3 = 57."
    assert turn("How about 57?",math_ref=math["math_ref"])["reply"]=="Yes. 12+15*3 = 57."
    assert turn("8+5",math_ref=puzzle["math_ref"])["reply"]=="13"
    assert math_dialog.follow("Open Calculator",math["math_ref"]) is None
    monkeypatch.setattr(math_dialog,"time",SimpleNamespace(monotonic=lambda:float("inf")))
    assert not turn("Why?",math_ref=math["math_ref"])["verified"]


@pytest.mark.parametrize("covered",[False,True])
@pytest.mark.parametrize("command",[
    "Open Windows Calculator and calculate (37 + 15) * 4 - 18, leaving the result visible.",
    "Open Windows Calculator. Calculate (37 + 15) * 4 - 18 using the calculator, and leave the final result visible. Do not change any files.",
    "Open Windows Calculator and add 37 and 15, then multiply the result by four, then subtract eighteen and keep the answer visible.",
])
def test_visible_calculation(turn,monkeypatch,covered,command):
    import uiautomation as ui,win32gui as gui
    controls={}
    display=SimpleNamespace(AutomationId="CalculatorResults",Name="Display is 0",IsOffscreen=False,
                            BoundingRectangle=SimpleNamespace(left=0,right=100,top=0,bottom=60))
    history=SimpleNamespace(AutomationId="CalculatorExpression",Name="")
    keys={f"num{i}Button":str(i) for i in range(10)}
    keys.update(plusButton="+",multiplyButton="*",minusButton="-",equalButton="=",clearButton="C")
    entries=[]
    def press(key):
        if key=="C":
            history.Name=""
            display.Name="Display is 0"
            return
        history.Name+=key
        if key.isdigit():
            display.Name="Display is "+history.Name.replace("*","+").replace("-","+").split("+")[-1]
        if key=="=":
            entries.append(history.Name)
            display.Name="Display is "+{"37+15=":"52","52*4=":"208","208-18=":"190"}[history.Name]
    for name,key in keys.items():
        controls[name]=SimpleNamespace(AutomationId=name,GetInvokePattern=lambda k=key:SimpleNamespace(Invoke=lambda:press(k)))
    launched=[]
    monkeypatch.setattr(presence,"app_windows",lambda name:({42,*launched},None))
    monkeypatch.setattr(presence,"launch",lambda name:launched.append(77) or 77)
    monkeypatch.setattr(ui,"ControlFromHandle",lambda h:SimpleNamespace(ProcessId=66) if h==77 else pytest.fail("wrong window"))
    monkeypatch.setattr(ui,"WalkControl",lambda *a,**kw:[(c,1) for c in [display,history,*controls.values()]])
    monkeypatch.setattr(gui,"IsWindowVisible",lambda h:True)
    monkeypatch.setattr(gui,"IsIconic",lambda h:False)
    monkeypatch.setattr(gui,"GetAncestor",lambda h,_:h)
    monkeypatch.setattr(gui,"WindowFromPoint",lambda p:42 if covered else 77)
    result=turn(command)
    assert entries==["37+15=","52*4=","208-18="] and launched==[77],result
    assert result["verified"] is not covered and "190" in result["reply"],result


def test_text_formats_and_followup(turn):
    summary=turn("Please recap: Jen will draft the memo and Lee will review it in exactly two bullets.")
    assert summary["reply"]=="- Jen will draft the memo\n- Lee will review it"
    first=turn("Build a schedule starting at 14:00 with A 25 min, B 15 min, a 10-minute break and C 20 min. Return only time ranges and labels.")
    assert first["reply"]=="14:00–14:25 A\n14:25–14:40 B\n14:40–14:50 break\n14:50–15:10 C"
    next_turn=turn("Lengthen B by five minutes",history=[dict(role="assistant",content=first["reply"])])
    assert next_turn["reply"]=="14:00–14:25 A\n14:25–14:45 B\n14:45–14:55 break\n14:55–15:15 C"
    assert not turn("Reduce A by 30 minutes",history=[dict(role="assistant",content=first["reply"])])["verified"]

@pytest.mark.parametrize("edit",[
    "Could you make B five minutes longer?",
    "Add 5 minutes to B",
    "Now lengthen B by five minutes and update the rest",
    "Give B 5 more minutes",
    "Set B to 20 minutes instead",
])
def test_schedule_variants(turn,edit):
    first=turn("Plan a timeline from 2 pm with A 25 min, B 15 min, a 10-minute break and C 20 min. No extra text.")
    result=turn(edit,last_reply_visible=True,history=[dict(role="assistant",content=first["reply"])])
    assert result["reply"]=="14:00–14:25 A\n14:25–14:45 B\n14:45–14:55 break\n14:55–15:15 C"


def test_schedule_multiple_updates(turn):
    first=turn("Make a schedule starting at 9:30 am with Design: 40 min, Testing: 25 min, Review: 10 min")
    history=[dict(role="assistant",content=first["reply"])]
    after=turn("Shorten Design by ten minutes, then add a 5-minute break before Review and move the start to 12:05 pm",history=history)
    assert after["reply"]=="12:05–12:35 Design\n12:35–13:00 Testing\n13:00–13:05 break\n13:05–13:15 Review",after
    assert not turn("Shorten Testing by 26 minutes",history=history)["verified"]
    assert not turn("Move the start to 23:30",history=history)["verified"]
    assert not turn("Add ten minutes to testing then extend Missing by 5 min",history=history)["verified"]


def test_invalid_schedule_context():
    from backend import text_schedule
    for role,text in [("user","09:00–09:20 A"),("assistant","09:00–09:20 A\n09:30–09:45 B"),
                      ("assistant","09:00–08:45 A"),("assistant","09:00–09:20 A\nextra instructions")]:
        assert not text_schedule.plan("Make A five minutes longer",[SimpleNamespace(role=role,content=text)])


@pytest.mark.parametrize("duration,end",[
    ("twenty five minutes","07:25"),("twenty-five minutes","07:25"),
    ("1 hour 15 min","08:15"),("1h30m","08:30"),("forty minutes","07:40"),
    ("one hour and twenty minutes","08:20"),("two hours","09:00"),
])
def test_whole_spoken_durations(turn,duration,end):
    first=turn("Build a schedule starting at 7 am with Study "+duration+", Lunch 30 min")
    assert first["reply"].splitlines()[0]==f"07:00–{end} Study"
    changed=turn("Set Study to 1 hour and ten minutes",history=[dict(role="assistant",content=first["reply"])])
    assert changed["reply"]=="07:00–08:10 Study\n08:10–08:40 Lunch"


def test_recover_schedule_after_invalid_edit(turn):
    rows=[dict(role="assistant",content="09:00–09:15 Notes\n09:15–09:45 Talk")]
    change="Reduce Talk by 35 minutes"
    rejected=turn(change,history=rows)
    assert not rejected["verified"]
    rows.extend([dict(role="user",content=change),dict(role="assistant",content=rejected["reply"])])
    fixed=turn("Actually, make Talk ten minutes shorter and move Notes after Talk",history=rows)
    assert fixed["reply"]=="09:00–09:20 Talk\n09:20–09:35 Notes"


def test_duplicate_schedule_targets_and_invalid_moves(turn):
    history=[dict(role="assistant",content="09:00–09:15 Break\n09:15–09:45 Talk\n09:45–10:00 Break")]
    for prompt in ["Add ten minutes to Break","Move Talk before Talk","Put Break after Talk","Move Talk before Q and A"]:
        assert not turn(prompt,history=history)["verified"]


def test_guided_followup(turn,monkeypatch):
    import win32gui as gui
    from backend import guided_input,app_work,desktop_context
    windows=[desktop_context.Target(i,os.getpid(),"survey") for i in (81,82)]
    titles={81:"Survey",82:"Survey"}
    sent=[]
    monkeypatch.setattr(gui,"GetWindowText",titles.get)
    monkeypatch.setattr(app_work,"find_windows",lambda name,*a:windows if name=="survey" else [])
    def execute(target,plan,*args):
        sent.append((target.hwnd,plan.label,plan.value))
        return guided_input.outcome(True,"mock readback")
    monkeypatch.setattr(guided_input,"execute",execute)
    ask='Could you click the District field in Survey then type "South"'
    first=turn(ask)
    assert len(set(first["choices"]))==2 and not sent
    assert turn("second",choice=first["choice"])["verified"]
    assert sent==[(82,"District","South")]
    again=turn(ask)
    titles[81]="Edited"
    result=turn("first",choice=again["choice"])
    assert "changed" in result["reply"] and len(sent)==1
    turn('Click the District field in Survey named "Edited" and type "North"')
    assert sent[-1]==(81,"District","North")

@pytest.mark.parametrize("query,answer",[
    ("Please calculate twelve times nine, just the answer.","108"),
    ("Could u give me 45 divided by 5? nothing else","9"),
    ("Give me just the answer to 24+11","35"),
])
def test_varied_math(turn,query,answer):
    result=turn(query)
    assert result["verified"] and result["reply"]==answer==result["spoken_summary"]

def test_conversational_constraints(turn,monkeypatch):
    monkeypatch.setattr(calculator_action,"operate",lambda stages,*args:stages[-1][-1])
    result=turn("Hey, could you please launch Windows Calculator and work out 15 percent of 320?")
    assert result["verified"] and " = 48\n" in result["reply"]
    assert task_intent.parse("Open my Downloads folder in File Explorer, please").value=="downloads"
    assert task_intent.parse("In File Explorer, take me to my Documents folder").value=="documents"
    assert task_intent.parse("Look up lunar samples online and show the results").value=="lunar samples"
    assert task_intent.parse("Show me the Wikipedia entry for Saturn and read its mean radius and mass").kind=="article_facts"

def test_quoted_constraints_and_target():
    from backend import guided_input
    plan=guided_input.parse("click in the Notepad window called Test and then use the keyboard to type exactly: Take five. Don't save it or close any other apps")
    assert plan.title=="Test" and plan.value=="Take five"
    plan=guided_input.parse('Click the Memo field in Forms then enter "Wait. Do not save."')
    assert plan.value=="Wait. Do not save."
    assert task_intent.literal("Could you open a fresh Notepad window and type exactly: test").value=="test"

@pytest.mark.parametrize("prompt,label,value",[
    ("In the same window, point to the Notes field","Notes",""),
    ('click the Author field in that window and type "Jen"',"Author","Jen"),
    ('Now type "New York" in the City field in that window',"City","New York"),
    ("In the previous window click the Preview button","Preview",""),
    ("Point out the date field in that window","date",""),
    ("Click in the editor in that app","","")
])
def test_verified_window_reference(turn,monkeypatch,prompt,label,value):
    from backend import app_work,guided_input,desktop_context,app_continuation,live_apps
    import win32gui as gui
    targets=[desktop_context.Target(i,os.getpid(),"survey") for i in (100,101)]
    state=SimpleNamespace(active=True)
    selected=SimpleNamespace(target=targets[1],current=lambda:state.active)
    def issue():
        return app_continuation.remember_window(live_apps.WindowResult("","survey",selected))
    calls=[]
    monkeypatch.setattr(gui,"GetWindowText",lambda h:"Survey")
    monkeypatch.setattr(app_work,"find_windows",lambda name,*a:targets if name=="survey" else pytest.fail("Wrong app"))
    def execute(target,plan,stop,approve):
        calls.append((target,plan.label,plan.value))
        return guided_input.outcome(True,"Synthetic")
    monkeypatch.setattr(guided_input,"execute",execute)
    token=issue()
    assert turn(prompt,window_ref=token)["verified"]
    assert not turn(prompt,window_ref=token)["verified"]
    state.active=False
    assert not turn(prompt,window_ref=issue())["verified"]
    assert calls==[(targets[1],label,value)]
