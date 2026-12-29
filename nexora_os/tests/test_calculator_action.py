import pytest
from backend import calculator_action as calc
from backend.live_language import action_request

@pytest.mark.parametrize("command", ["double click 50 50", "address bar", "summary", "download"])
def test_arithmetic_verb_must_be_a_whole_word(command):
    assert calc.parse(command+" in Calculator") is None

@pytest.mark.parametrize("request_text,result",[
    ("open calculator and add 5 + 10","15"),
    ("Can you please bring up Windows Calculator and add five and ten for me?","15"),
    ("I need you to subtract seven from twenty-three in calculator","16"),
    ("calculator la 5 plus 10 add pannu","15"),
    ("use calculator to divide ninety six by four","24"),
    ("multiply four by two point five in calculator","10.0"),
    ("open calculator and calculate (5+10)*2","30"),
    ("open Calculator, then five plus ten times two","25"),
])
def test_spoken(request_text,result):
    operation,expression=calc.parse(action_request(request_text))
    assert operation=="calculate"
    assert str(calc.plan(expression)[-1][-1])==result

@pytest.mark.parametrize("bad",["9/0","2**3","foo()","-(5+6)","5//2","4+","1;2"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        calc.plan(bad)

def test_unrelated():
    for text in ["open calculator","do not open calculator and add 5+10","open calculator and add a task","open calculator then open paint"]:
        assert not calc.parse(text)
    assert action_request("Could you open Chrome for me?")=="open Chrome"
    assert action_request("I want you to find my student portal")=="find my student portal"
    for text in ["What if I open Excel?", "Could you open Chrome if I ask later?", "I said open paint"]:
        assert action_request(text)==text

def test_display():
    assert calc.observe("Display is 15")==15
    assert calc.observe("Display is -15")==-15
    assert calc.observe("Display is 1.5")==1.5
    assert calc.observe("Display is 1e15") is None


def test_scoped_followup(monkeypatch):
    from backend import calculation_session as session
    assert session.parse("multiply that by three","")==None
    assert session.parse("multiply that by three","ref")==("next","*","3")
    assert session.parse("add a task to call","ref") is None
    assert session.parse("save that to Excel then send it","ref") is None
    assert session.parse("20% of that","ref")==("next","*","0.2")
    monkeypatch.setattr(session,"_sessions",{})
    def verified(stages,stop,window):
        return stages[-1][-1]
    monkeypatch.setattr(calc,"operate",verified)
    run=lambda action,ref:session.run(action,ref,lambda:None,lambda stage:None)
    first=run(("calculate","5+10"),"")["calculation_ref"]
    invalid=run(("next","/","0"),first)
    assert not invalid["verified"] and invalid["calculation_ref"]==first
    second=run(("next","*","3"),first)
    assert "15*3 = 45" in second["reply"]
    assert not run(("next","+","1"),first)["verified"]
    monkeypatch.setattr(session,"time",type("Clock",(),{"monotonic":lambda:float("inf")}))
    assert not run(("excel",),second["calculation_ref"])["verified"]

def test_result_display_without_completion(monkeypatch):
    """A matching operand alone is insufficient evidence that equals ran."""
    from backend import presence
    from types import SimpleNamespace as NS
    calls=[]
    monkeypatch.setattr(presence,"app_windows",lambda app:({89},None))
    ticks=iter(range(20))
    monkeypatch.setattr(calc,"time",NS(monotonic=lambda:next(ticks),sleep=lambda s:None))
    display=NS(Name="Display is 0")
    history=NS(Name="")
    def invoker(key):
        def invoke():
            calls.append(key)
            if key=="num9Button":
                display.Name="Display is 9"
            elif key=="num0Button":
                display.Name="Display is 0"
            elif key=="equalButton":
                display.Name="Display is 9"
            elif key=="plusButton":
                history.Name="Expression is 9 +"
        return NS(GetInvokePattern=lambda:NS(Invoke=invoke))
    controls={key:invoker(key) for key in ("num9Button","num0Button","plusButton","equalButton")}
    controls.update(CalculatorResults=display,CalculatorExpression=history)
    assert calc.enter(calc.plan("9+0"),lambda:None,None,89,None,controls,None) is None
    assert calls.count("equalButton")==1


def test_missed_digit_stops_before_next_key(monkeypatch):
    from backend import presence
    from types import SimpleNamespace as NS
    monkeypatch.setattr(presence,"app_windows",lambda app:({89},None))
    monkeypatch.setattr(calc,"time",NS(sleep=lambda _:None))
    sent=[]
    controls={key:NS(GetInvokePattern=lambda k=key:NS(Invoke=lambda:sent.append(k)))
              for key in ("num3Button","num4Button","plusButton","equalButton")}
    controls.update(CalculatorResults=NS(Name="Display is 0"),CalculatorExpression=NS(Name=""))
    assert calc.enter(calc.plan("34+4"),lambda:None,None,89,None,controls,None) is None
    assert sent==["num3Button"]

def test_spoken_scales():
    assert calc.parse("Please use Calculator to calculate twenty five percent of two hundred forty")==("calculate","240*0.25")
    assert calc.direct_answer("Six thousand two hundred eleven minus one thousand nine, result only")["reply"]=="5202"


@pytest.mark.parametrize("request_text,expected",[
    ("Use Calculator to multiply 12 by 4 and then halve it","24"),
    ("Calculate 6 plus 10, then multiply by 3 using Calculator","48"),
    ("Launch Calculator and divide 36 by 6. Then subtract 2, then triple the answer","12"),
    ("Use Calculator to calculate 70 + 10, then 25 percent of that","20"),
    ("Use Calculator to compute 6+10*3","36"),
])
def test_sequential_vs_infix(request_text,expected):
    kind,expression=calc.parse(request_text)
    assert kind=="calculate"
    assert calc.display_number(calc.plan(expression)[-1][-1])==expected


@pytest.mark.parametrize("suffix",["email it","open a browser","save it to excel","delete 4","if it works double it"])
def test_unrecognized_suffix_is_not_dropped(suffix):
    assert not calc.parse("Use Calculator to add 20 and 5 then "+suffix)


def test_never_partially_enter_unrepresentable_operand(monkeypatch):
    monkeypatch.setattr(calc,"operate",lambda *a:pytest.fail("Should not open Calculator"))
    result=calc.run(calc.parse("Use calculator to divide 1 by 3, then multiply by 6"),lambda:None,lambda *_:None)
    assert not result["verified"] and "more digits" in result["reply"]


@pytest.mark.parametrize("change",["display","expression","missing button"])
def test_do_not_clear_changed_intermediate_result(change,monkeypatch):
    from backend import presence
    from types import SimpleNamespace as NS
    history=NS(Name="")
    display=NS(Name="Display is 0")
    events=[]
    reads=0
    def windows(_):
        nonlocal reads
        if "equalButton" in events:
            reads+=1
            if reads==2:
                if change=="display":
                    display.Name="Display is 999"
                else:
                    history.Name="Expression is 1 + 3 ="
        return {100},None
    def press(key):
        events.append(key)
        if key=="num2Button":
            display.Name="Display is 2"
        if key=="equalButton":
            history.Name="Expression is 2 + 2 ="
            display.Name="Display is 4"
        if key=="clearButton":
            pytest.fail("User changes would be lost")
    monkeypatch.setattr(presence,"app_windows",windows)
    controls={key:NS(GetInvokePattern=lambda k=key:NS(Invoke=lambda:press(k)))
              for key in ["num2Button","num4Button","plusButton","multiplyButton","equalButton","clearButton"]}
    controls.update(CalculatorExpression=history,CalculatorResults=display)
    if change=="missing button":
        del controls["multiplyButton"]
    assert calc.enter(calc.plan("(2+2)*2"),lambda:None,None,100,None,controls,None) is None
    assert events==([] if change=="missing button" else ["num2Button","plusButton","num2Button","equalButton"])
