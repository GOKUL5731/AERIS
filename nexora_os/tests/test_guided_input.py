"""Exercise the input boundary with synthetic windows and NO desktop input."""
import os
from types import SimpleNamespace as NS
import pytest
from backend import guided_input as g

pytestmark=pytest.mark.skipif(os.name!="nt",reason="Windows accessibility interfaces")

@pytest.mark.parametrize("prompt,kind,label,value",[
    ('Click the City field in Survey then type "Oslo"',"field","City","Oslo"),
    ('Fill the City field in Survey with Oslo',"field","City","Oslo"),
    ('In Survey, fill in the City field with Oslo. Do not submit.',"field","City","Oslo"),
    ('Put Oslo into the City field in Survey',"field","City","Oslo"),
    ('Set the Destination text box to "New Delhi" in Route Planner',"field","Destination","New Delhi"),
    ('On this page, enter "Books and Tools" into the Category field',"field","Category","Books and Tools"),
    ('In Billing, highlight the Office text box',"point","Office",""),
    ('Point to the Preview button in Studio',"point_control","Preview",""),
    ("Point to the Submit button in Survey. Don't click it.","point_control","Submit",""),
    ("In Mail, highlight the Send button without clicking anything","point_control","Send",""),
    ("Show me the Delete button in Studio","point_control","Delete",""),
    ('Click in Notepad.',"field","",""),
    ('Use the mouse to click the Preview button in Studio',"click_control","Preview",""),
    ('In Studio, use your pointer to click on the Preview button',"click_control","Preview",""),
    ('Tap the Preview button in Studio',"click_control","Preview",""),
    ('Use the mouse to click in Notepad named "Notes" and use the keyboard to type exactly: hi',"field","","hi"),
    ('Use the keyboard in Calculator to enter 7+8=',"math","","7+8="),
    ('Press the 7 key in Calculator',"digit","","7"),
])
def test_plans(prompt,kind,label,value):
    plan=g.parse(prompt)
    assert (plan.kind,plan.label,plan.value)==(kind,label,value)
    if 'named' in prompt:
        assert plan.title=='Notes'


@pytest.mark.parametrize("prompt",[
    "Fill the City field in Survey with Oslo and submit",
    "Set the Title field in Editor to draft then send it",
    "Put my clipboard into the City field in Survey",
    "Fill in the field in Survey with Paris",
    "Don't fill the name field in Survey with River",
    "Click the Preview button in Studio without clicking it",
    "Show me the Preview button in Studio and click it. Don't click it.",
])
def test_fill_requires_unambiguous_literal(prompt):
    assert g.parse(prompt) is None


@pytest.mark.parametrize("label",["Send","Submit","Delete","Delete account","Publish"])
def test_pointing_is_not_permission_to_click(label,monkeypatch):
    from backend import app_work
    monkeypatch.setattr(app_work,"find_windows",lambda *a:pytest.fail("Must stop before focus"))
    for phrase in [f"Click the {label} button in Studio",f"Highlight the {label} button in Studio and click it"]:
        plan=g.parse(phrase)
        assert plan.kind=="click_control"
        refused=g.choose(plan,lambda:None,lambda *_:True)
        assert not refused["verified"] and "manual" in refused["reply"]

@pytest.mark.parametrize("frames,expected",[
    ([None,1,1],1),([1,2,3,3],3),([1,None,1,1],None),([1,"duplicate",1],None),
    ([1,"replacement"],None),([1,"interrupted"],None)
])
def test_observe_before_input(monkeypatch,frames,expected):
    from types import SimpleNamespace
    clock=[0.]
    monkeypatch.setattr(g,"time",NS(monotonic=lambda:clock[0],sleep=lambda dt:clock.__setitem__(0,clock[0]+dt)))
    events=iter(frames)
    def read(*args,**kwargs):
        n=next(events)
        if n is None:
            return None
        if n=="duplicate":
            raise g.AmbiguousControl()
        if n=="interrupted":
            ready[0]=False
        return SimpleNamespace(Name="Destination",ControlTypeName="EditControl",
            GetRuntimeId=lambda:[1,3 if n=="replacement" else 2],
            BoundingRectangle=NS(left=n if isinstance(n,int) else 1,top=10,right=90,bottom=30))
    ready=[True]
    monkeypatch.setattr(g,"locate",read)
    result=g.observe_control(None,123,g.InputPlan("Map","field","Destination"),lambda:ready[0],lambda:None)
    assert (result[2][0] if result else None)==expected

@pytest.mark.parametrize("case",["ok","point","decline","covered","readonly","password","duplicate","filled","selected","lost","changed","wrong","moved","renamed","interrupt","toggle","button","role","follow","replaced","unfocused","late_title","newdraft","prior_status","new_status","negative_status","hover_status","focus_loss_status","hover_duplicate","focus_duplicate","detached","reset_tree","relabel"])
def test_guards(monkeypatch,case):
    import win32api as api,win32gui as gui,win32process as proc,uiautomation as ui
    from backend import desktop_context as desktop,field_guide
    from backend.computer import native_pointer
    target=desktop.Target(21,os.getpid(),"survey")
    events=[]
    value=NS(Value="draft" if case=="filled" else "",IsReadOnly=case=="readonly")
    def element(name,role="EditControl"):
        return NS(Name=name,ControlTypeName=role,NativeWindowHandle=0,ProcessId=target.pid,
                  IsOffscreen=False,IsEnabled=True,IsPassword=False,HasKeyboardFocus=False,
                  GetChildren=lambda:[],GetValuePattern=lambda:value,
                  BoundingRectangle=NS(left=10,top=10,right=110,bottom=40))
    app=element("Survey","WindowControl")
    city=element("City")
    city.GetRuntimeId=lambda:[11,42]
    toggle=NS(ToggleState=0)
    if case in ("toggle","button","role") or case.endswith("_status"):
        city.ControlTypeName="CheckBoxControl" if case=="toggle" else "ButtonControl"
        city.GetTogglePattern=lambda:toggle
    other=element("City" if case=="duplicate" else "Company")
    def children():
        if ((case=="hover_duplicate" and "move" in events)
                or (case=="focus_duplicate" and "click" in events)):
            other.Name="City"
        if case=="detached" and "click" in events:
            return [other]
        return [other,city]
    app.GetChildren=children
    city.IsPassword=case=="password"
    if case=="selected":
        city.ControlTypeName="DocumentControl"
        city.GetTextPattern=lambda:NS(DocumentRange=NS(GetText=lambda n:"\n\nsaved text"),GetSelection=lambda:[NS(GetText=lambda n:"x")])
    def click(*args):
        events.append("click")
        toggle.ToggleState=1
        city.HasKeyboardFocus=case!="lost"
        if case=="changed":
            value.Value="new draft"
    def type_text(text):
        events.append(text)
        value.Value=text if case!="wrong" else "partial"
        if case=="relabel":
            city.Name="Company"
        if case=="reset_tree":
            app.GetChildren=lambda:[other]
    def patch(module,**values):
        for key,item in values.items():
            monkeypatch.setattr(module,key,item)
    patch(desktop,target_for=lambda *a:target,focus_for_input=lambda *a:True)
    patch(gui,GetAncestor=lambda *a:21,GetWindowText=lambda h:"changed" if events and case=="renamed" else "Survey",
          IsWindowEnabled=lambda h:True,IsIconic=lambda h:False,GetForegroundWindow=lambda:21,
          WindowFromPoint=lambda p:22,GetCursorPos=lambda:(0,0) if case=="moved" else (60,25))
    patch(api,GetLastInputInfo=lambda:2 if case=="interrupt" and events else 1,
          GetAsyncKeyState=lambda k:0,SetCursorPos=lambda p:events.append("move"))
    patch(proc,GetWindowThreadProcessId=lambda h:(1,target.pid))
    patch(ui,ControlFromHandle=lambda h:app,ControlFromPoint=lambda *p:other if case=="covered" else city,ControlsAreSame=lambda a,b:a is b)
    patch(native_pointer,click_once=click)
    # Exercise the actual polling loops without depending on Windows scheduling.
    clock=NS(now=0.)
    patch(g,send_text=type_text,time=NS(monotonic=lambda:clock.now,
        sleep=lambda delay:setattr(clock,"now",clock.now+delay)))
    patch(field_guide,show=lambda rect,label,man,valid,*a,**kw:(valid(),True))
    if case=="point":
        city.ControlTypeName="ButtonControl"
        city.Name="Submit"
        guide=g.parse("In Survey, point to the Submit button without clicking it")
        result=g.interact(target,guide,lambda:None,lambda *_:pytest.fail("Pointing asked for input"))
        assert result["verified"] and not events
        city.Name="City"
        city.ControlTypeName="EditControl"
    if case.endswith("_status"):
        from backend import control_context,app_continuation
        patch(app_continuation.Window,current=lambda window:window.target==target)
        handles=iter([99])
        def walk(*args,**kwargs):
            done=(case=="prior_status" or case=="new_status" and "click" in events
                  or case=="hover_status" and "move" in events)
            if case=="focus_loss_status" and "click" in events:
                # Focus returns on the next poll. The interrupted observation
                # must already have terminated by then.
                patch(gui,GetForegroundWindow=lambda:next(handles,21))
                done=True
            yield element("Ready" if done else "Not ready","TextControl"),1
        patch(ui,WalkControl=walk)
        if case=="new_status":
            plan=g.parse('In Survey, use the mouse to click the City button and verify "Ready" appears')
            assert plan.expected=="Ready"
        else:
            mark=g.interact(target,g.parse("Highlight the City button in Survey"),lambda:None,lambda *_:True)
            plan,_=control_context.resolve(mark["control_ref"],control_context.instruction("click it and check for Ready"),"man")
        result=g.interact(target,plan,lambda:None,lambda *_:True)
        assert result["verified"]==(case=="new_status")
        assert events=={"prior_status":[],"hover_status":["move"]}.get(case,["move","click"])
        return
    if case in ("follow","replaced","unfocused","late_title","newdraft"):
        from backend import control_context,app_continuation
        patch(app_continuation.Window,current=lambda window:window.target==target)
        approve=lambda *_:True
        seen=g.interact(target,g.parse("Point to the City field in Survey"),lambda:None,approve)
        assert seen["verified"] and seen["control_ref"] and not events
        plan,window=control_context.resolve(seen["control_ref"],control_context.instruction("now click it"),"man")
        assert window.target==target
        clicked=g.interact(target,plan,lambda:None,approve)
        assert clicked["verified"] and clicked["control_ref"] and events==["move","click"]
        if case=="replaced":
            city.GetRuntimeId=lambda:[11,43]
        if case=="unfocused":
            city.HasKeyboardFocus=False
        if case=="newdraft":
            value.Value="user draft"
        plan,window=control_context.resolve(clicked["control_ref"],control_context.instruction('type "Lyon" there'),"man")
        if case=="late_title":
            patch(gui,GetWindowText=lambda h:"A different document")
        answer=g.interact(target,plan,lambda:None,approve)
        assert answer["verified"]==(case=="follow"),answer
        assert events==["move","click"]+(["Lyon"] if case=="follow" else [])
        if case=="newdraft":
            assert value.Value=="user draft"
        return
    plan=g.parse("Highlight the City field in Survey" if case=="point" else 'Click the City field in Survey then type "Oslo"')
    if case in ("toggle","role"):
        plan=g.parse("Point to the City checkbox in Survey then click it")
    if case=="button":
        plan=g.parse("Click the City button in Survey")
    result=g.interact(target,plan,lambda:None,lambda *a:case!="decline")
    assert result["verified"]==(case in ("ok","point","toggle")),result
    assert events==(["move","click","Oslo"] if case in ("ok","wrong","reset_tree","relabel") else
                    ["move","click"] if case in ("lost","changed","toggle","button","focus_duplicate","detached") else
                    ["move"] if case in ("moved","renamed","interrupt","hover_duplicate") else [])


def test_web_button_inside_document_and_duplicate(monkeypatch):
    from backend import control_worker
    monkeypatch.setattr(control_worker,"visible",lambda c:True)
    def node(role,*children):
        return NS(ProcessId=1,IsPassword=False,IsEnabled=True,ControlTypeName=role,
                  Name="Preview",GetChildren=lambda:list(children))
    plan=g.parse("Click the Preview button in Chrome")
    button=node("ButtonControl")
    doc=node("DocumentControl",node("GroupControl",button))
    assert g.locate(node("WindowControl",doc),1,plan) is button
    with pytest.raises(g.AmbiguousControl):
        g.locate(node("WindowControl",doc,node("ButtonControl")),1,plan,stop=lambda:None)
    doc.IsPassword=True
    assert g.locate(node("WindowControl",doc),1,plan) is None


def test_deep_uninspected_branch_cannot_prove_unique(monkeypatch):
    from backend import control_worker
    monkeypatch.setattr(control_worker,"visible",lambda c:True)
    def node(role,*children):
        return NS(ProcessId=1,IsPassword=False,IsEnabled=True,ControlTypeName=role,
                  Name="Email",GetChildren=lambda:list(children))
    plan=g.InputPlan("survey","field","Email")
    hidden=node("EditControl")
    for _ in range(18):
        hidden=node("PaneControl",hidden)
    root=node("WindowControl",node("EditControl"),hidden)
    assert g.locate(root,1,plan) is None
    with pytest.raises(g.AmbiguousControl):
        g.locate(root,1,plan,stop=lambda:None)


@pytest.mark.parametrize("prompt",[
    "Use the other field instead", "Enter the previous answer", "Type my email address",
    "Put that in the Destination box", "Type the same thing", "Type this instead",
    "Click it and type my name", "Enter it there", "Type the value from the screen",
])
def test_unclear_followup_never_becomes_literal(prompt):
    from backend import control_context as context
    assert context.instruction(prompt)==("invalid","")
    plan=g.InputPlan("survey","point","Location",runtime=(3,5))
    key=context.bind({"verified":True},plan)["control_ref"]
    assert context.resolve(key,context.instruction(prompt),"man")[0] is None


@pytest.mark.parametrize("prompt,label,value",[
    ('Click in the City field then type "Lima"',"City","Lima"),
    ('Actually, put "Books and Tools" into the Category box instead',"Category","Books and Tools"),
    ('Set the Full name field to "A. Chen"',"Full name","A. Chen"),
    ('Type "it" into the Destination text box',"Destination","it"),
    ('Now click in the Office field',"Office",""),
    ('Highlight the Location field instead',"Location",""),
])
def test_correction_stays_in_bound_window(prompt,label,value,monkeypatch):
    from backend import control_context as context
    monkeypatch.setattr(context,"_recent",{})
    window=NS(current=lambda:True)
    plan=g.InputPlan("survey","point","Location",runtime=(3,5),role="EditControl")
    context._recent["key"]=context.Binding(plan,window,float("inf"))
    intent=context.instruction(prompt)
    resolved,target=context.resolve("key",intent,"woman")
    assert target is window and resolved.bound_window is target
    assert (resolved.app,resolved.label,resolved.value)==("survey",label,value)
    assert resolved.runtime==((3,5) if label=="Location" else ())
    assert resolved.redirect==(label!="Location")
    assert context.resolve("key",intent,"woman")[0] is None
    context._recent["key"]=context.Binding(plan,NS(current=lambda:False),float("inf"))
    assert context.resolve("key",intent,"woman")[0] is None


def test_literal_reference_requires_quotes():
    assert g.field_answer("use my name") is None
    assert g.field_answer('use "my name"')=="my name"
    assert not g.parse("Click the Title field in Survey then type that")
    assert g.parse('Click the Title field in Survey then type "that"').value=="that"
