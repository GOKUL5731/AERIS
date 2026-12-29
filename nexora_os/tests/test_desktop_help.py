"""No inspection of the actual foreground process or use of the global pointer."""
import os
from types import SimpleNamespace as NS
import pytest
from backend import desktop_help,desktop_context,initiative,presence,guided_input,app_controls

pytestmark=pytest.mark.skipif(os.name!="nt",reason="Windows companion")

@pytest.fixture
def field(monkeypatch,tmp_path):
    import win32api,win32gui
    target=desktop_context.Target(61,72,"survey")
    state=NS(idle=5,quiet=False,window=(target,1,"Form"),runtime=[42,1],label="City",calls=[],enabled=True)
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"launch",lambda *a:pytest.fail("unplanned launch"))
    monkeypatch.setattr(presence,"answer",lambda *a:pytest.fail("unexpected model"))
    monkeypatch.setattr(desktop_help,"target_now",lambda:state.window)
    monkeypatch.setattr(initiative,"observe",lambda:state)
    monkeypatch.setattr(win32api,"GetLastInputInfo",lambda:52)
    monkeypatch.setattr(win32gui,"GetForegroundWindow",lambda:61)
    def worker(job,stop):
        assert job["hwnd"]==61 and job["verb"]=="focused_field"
        return True,dict(runtime=state.runtime,label=state.label)
    monkeypatch.setattr(app_controls,"request_worker",worker)
    def execute(window,plan,guard,confirm):
        guard()
        state.calls.append(plan)
        assert window==target and plan.runtime==tuple(state.runtime) and plan.role=="EditControl"
        assert (plan.bound_window.target,plan.bound_window.born,plan.bound_window.title)==state.window
        return guided_input.outcome(True,"Verified")
    monkeypatch.setattr(guided_input,"execute",execute)
    service=desktop_help.FieldHelp(state)
    routes=presence.routes(field_help=service).routes
    get=lambda name:next(r.endpoint for r in routes if r.path.endswith('/'+name))
    state.inspect=lambda:get("field-suggestion")("live")
    state.reply=lambda text,ref:get("turn")(presence.Conversation(text=text,field_ref=ref))
    return state

def test_identity_across_turns(field):
    first=field.inspect()
    assert first["label"]=="City" and not field.calls
    assert field.reply("Yes",first["ref"])["verified"]
    assert field.calls[-1].kind=="point" and not field.calls[-1].value
    assert field.reply("use Tokyo",first["ref"])["verified"] and field.calls[-1].value=="Tokyo"
    assert not field.reply("use Kyoto",first["ref"])["verified"] and len(field.calls)==2

@pytest.mark.parametrize("request_text,app,value",[
    ("use the keyboard in Calculator to enter 7+8=","calculator","7+8="),
    ("type Kyoto into the City field in Survey","survey","Kyoto"),
    ("enter 16/4= in calc","calculator","16/4="),
    ('type "A and B" in the Department field in Directory',"directory","A and B"),
])
def test_switch_destination_after_offer(field,monkeypatch,request_text,app,value):
    first=field.inspect()
    assert field.reply("show me",first["ref"])["verified"]
    routed=[]
    def choose(plan,*args):
        routed.append((plan.app,plan.value))
        return guided_input.outcome(False,"Stopped before input")
    monkeypatch.setattr(guided_input,"choose",choose)
    assert not field.reply(request_text,first["ref"])["verified"]
    assert routed==[(app,value)]
    assert [call.kind for call in field.calls]==["point"]

@pytest.mark.parametrize("text",["use the previous one","type Denver and submit","enter it into another field",
                                 'use "Paris" then click "Send"',"use the mouse to select something"])
def test_ambiguous_answer_never_fills(field,text):
    assert not field.reply(text,field.inspect()["ref"])["verified"]
    assert not field.calls

@pytest.mark.parametrize("text,value",[("use Bristol instead","Bristol"),("type exactly: London","London"),
                                       ('fill it with "Trinidad and Tobago"',"Trinidad and Tobago"),
                                       ('enter “Made in India”',"Made in India")])
def test_literal_or_corrected_field_value(field,text,value):
    assert field.reply(text,field.inspect()["ref"])["verified"]
    assert [p.value for p in field.calls]==[value]

def test_offered_field_does_not_swallow_calculation(field,monkeypatch):
    from backend import calculator_action
    monkeypatch.setattr(calculator_action,"operate",lambda stages,*a:stages[-1][-1])
    result=field.reply("use Calculator to calculate 15% of 260",field.inspect()["ref"])
    assert result["verified"] and " = 39" in result["reply"] and not field.calls

def test_page_question_after_suggestion(field,monkeypatch):
    from backend import embedded_browser
    tasks=[]
    def read(task,*args):
        tasks.append(task)
        return True,"Separate page task"
    monkeypatch.setattr(embedded_browser,"execute",read)
    result=field.reply("use the current page to find the difference between the distances",field.inspect()["ref"])
    assert result["verified"] and tasks[0][0]=="facts" and not field.calls

def test_quoted_instruction_remains_literal(field):
    text='use "use Calculator to calculate 15% of 260"'
    assert field.reply(text,field.inspect()["ref"])["verified"]
    assert field.calls[0].value=="use Calculator to calculate 15% of 260"

@pytest.mark.parametrize("change",["changed title","process replaced","disabled","hidden"])
def test_invalidated_before_reply(field,change):
    first=field.inspect()
    target,born,title=field.window
    if change=="disabled": field.enabled=False
    if change=="hidden": field.window=None
    if change=="changed title": field.window=(target,born,"Different form")
    if change=="process replaced": field.window=(target,born+1,title)
    assert not field.reply("fill it with Delta",first["ref"])["verified"]
    assert not field.calls

@pytest.mark.parametrize("label",["Security code","Email","Phone number","Payment","PIN","Credit card","Sign in","API key"])
def test_private(field,label):
    field.label=label
    assert not field.inspect()

@pytest.mark.parametrize("mode",["busy","away","quiet","paused"])
def test_do_not_interrupt(field,mode):
    field.idle={"busy":1,"away":150}.get(mode,5)
    field.enabled=mode!="paused"
    field.quiet=mode=="quiet"
    assert not field.inspect()

def test_not_offered_to_remote():
    assert not any(r.path.endswith("/field-suggestion") for r in presence.routes(remote=True).routes)
