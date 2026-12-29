"""Handle explicit Calculator requests through the new window's UI Automation controls."""
import ast
from decimal import Decimal, localcontext
import re
import time


def spoken_numbers(expr):
    names="zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    tens="twenty thirty forty fifty sixty seventy eighty ninety".split()
    def number_words(m):
        if m[1] in names:
            return str(names.index(m[1]))
        return str((tens.index(m[1])+2)*10+(names.index(m[2]) if m[2] else 0))
    expr=re.sub(r"\b("+"|".join(tens)+r")(?:[ -]("+"|".join(names[1:10])+r"))?\b",number_words,expr)
    expr=re.sub(r"\b("+"|".join(names)+r")\b",number_words,expr)
    # Join spoken scales only for a well-formed group of digits. Keep
    # arithmetic separators such as "add ... and ..." outside the group.
    expr=re.sub(r"\b([1-9]) hundred(?: (\d{1,2})\b)?",lambda m:str(int(m[1])*100+int(m[2] or 0)),expr)
    expr=re.sub(r"\b([1-9]\d{0,2}) thousand(?: (\d{1,3})\b)?",lambda m:str(int(m[1])*1000+int(m[2] or 0)),expr)
    return re.sub(r"(?<=\d) point (?=\d)",".",expr)


def parse(text):
    from backend.task_intent import request_line
    text=request_line(text).casefold().replace("’","'")
    # Only discard constraints that a fresh, read-back-only calculation
    # already satisfies. Never strip an unrecognized second action.
    text=re.sub(r"(?:[.,;]\s*| (?:and )?)(?:please )?(?:(?:don't|do not|never) (?:change|edit|modify|touch|save|delete)|without (?:changing|editing|modifying|touching|saving|deleting)) (?:any |my |the )?(?:existing )?(?:files|documents)$","",text)
    visible=re.search(r"(?:[.,;]\s*|\s+)(?:(?:and then|then|and)\s+)?(?:leave|keep|leaving|keeping) (?:the |its )?(?:final )?(?:result|answer|display|calculator|window|it) (?:visible|open|on (?:the )?screen|displayed)$",text)
    if visible:
        text=text[:visible.start()].rstrip()
    app=r"(?:the )?(?:windows )?(?:calculator|calc)(?: app)?"
    match=re.fullmatch(rf"(?:open|start|launch|use|bring up) {app}(?:[.,;:]? (?:and then|then|and|to)|[.,;:])? (.+)",text)
    if match:
        expr=re.sub(rf" (?:in|using|on|with) {app}$","",match[1])
    else:
        match=re.fullmatch(rf"(.+?) (?:in|using|on|with) {app}",text)
        if not match:
            match=re.fullmatch(rf"{app} (?:la|open panni) (.+?)(?: (?:calculate |add )?pannu(?:nga)?)?",text)
        if not match:
            return
        expr=match[1]
    expr=expr.removesuffix(" please").removesuffix(" for me").rstrip("=")
    action=expression(expr.replace(r"\*","*"))
    if visible and action and action[0]=="calculate":
        return (*action,"visible")
    return action


def expression(expr):
    # Sequence words mean "apply to the running result", unlike ordinary
    # infix operators, which retain mathematical precedence.
    clauses=re.split(r"(?:[,;.]\s*|\s+)(?:and then|then|after that)[,:]?\s+",expr)
    if len(clauses)>1:
        from backend.calculation_session import continuation
        initial=single_expression(clauses[0])
        if not initial or initial[0]!="calculate" or len(clauses)>10:
            return
        combined=initial[1]
        for clause in clauses[1:]:
            operation=continuation(clause)
            if not operation:
                return
            combined=f"({combined}){operation[1]}{operation[2]}"
        return ("calculate",combined)
    return single_expression(expr)


def single_expression(expr):
    expr=spoken_numbers(expr)
    if not re.match(r"^(?:(?:add|subtract|multiply|divide|calculate|compute|solve|evaluate|work out|what is|what's|enter|type|find|sum|do)\b|[\d(+-])",expr):
        return
    if re.search(r"\b(?:then|task|note|reminder|close|open|launch|switch|minimize|maximize|list|show|check)\b",expr):
        return
    expr=re.sub(r"^(?:calculate|compute|solve|evaluate|work out|what is|what's|enter|type|find|do) (?:the )?","",expr)
    expr=expr.translate(str.maketrans("×÷−","*/-"))
    for word,symbol in [(r"plus","+"),("minus","-"),(r"times|multiplied by|x","*"),(r"divided by|over","/")]:
        expr=re.sub(r"\b(?:"+word+r")\b",symbol,expr)
    expr=re.sub(r"(?<=\d)x(?=\d)","*",expr)
    number=r"(\d+(?:\.\d+)?)"
    percent=re.fullmatch(number+r"\s*(?:%|percent|per cent) of (-?\d+(?:\.\d+)?)",expr)
    if percent:
        if len(percent[1])>15 or len(percent[2])>15:
            return ("invalid",)
        factor=format(Decimal(percent[1])/100,"f")
        return ("calculate",percent[2]+"*"+factor)
    pair=re.fullmatch(r"(add|subtract|multiply|divide|sum of) "+number+r" (and|by|to|from) "+number,expr)
    if pair:
        verb,a,join,b=pair.groups()
        if join=="from" and verb=="subtract":
            a,b=b,a
        elif join not in {"add":["and","to"],"sum of":["and"],"subtract":[],"multiply":["by","and"],"divide":["by"]}[verb]:
            return ("invalid",)
        expr=a+{"add":"+","sum of":"+","subtract":"-","multiply":"*","divide":"/"}[verb]+b
    expr=re.sub(r"^(?:add|multiply|divide|subtract|sum of) ","",expr)
    if not re.fullmatch(r"[0-9.+*/() -]{1,100}",expr) or re.search(r"\d\s+\d",expr):
        return ("invalid",)
    return ("calculate",expr.replace(" ",""))


def display_number(value):
    text=format(value,"f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def direct_answer(text):
    """Pure arithmetic has no desktop side effects or conversational suffix."""
    from backend.math_dialog import arithmetic
    return arithmetic(text)


def plan(expression,*,exact=False):
    from fractions import Fraction
    if not re.fullmatch(r"[0-9.+*/()-]{1,100}",expression):
        raise ValueError("Use numbers and basic arithmetic signs.")
    stages=[]
    def evaluate(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            token=ast.get_source_segment(expression,node)
            if not re.fullmatch(r"\d+(?:\.\d+)?",token) or len(token)>15:
                raise ValueError("Use up to 15 characters per number.")
            return Fraction(token) if exact else Decimal(token)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            value=evaluate(node.operand)
            return -value if isinstance(node.op,ast.USub) else value
        if isinstance(node,ast.BinOp):
            a,b=evaluate(node.left),evaluate(node.right)
            if isinstance(node.op,ast.Add):
                op,result="+",a+b
            elif isinstance(node.op,ast.Sub):
                op,result="-",a-b
            elif isinstance(node.op,ast.Mult):
                op,result="*",a*b
            elif isinstance(node.op,ast.Div):
                if not b:
                    raise ValueError("Division by zero is undefined.")
                op,result="/",a/b
            else:
                raise ValueError("Use addition, subtraction, multiplication or division.")
            stages.append((a,op,b,result))
            return result
        raise ValueError("I couldn't read the arithmetic expression.")
    try:
        tree=ast.parse(expression,mode="eval")
    except SyntaxError:
        raise ValueError("I couldn't read the arithmetic expression.") from None
    with localcontext() as ctx:
        ctx.prec=40
        if not isinstance(tree.body,ast.BinOp):
            raise ValueError("Give a calculation with two numbers and an operator.")
        evaluate(tree.body)
    if not 1<=len(stages)<=10:
        raise ValueError("Give me one to ten arithmetic operations.")
    return stages


def buttons(value):
    digits=format(abs(value),"f")
    if len(digits)>16:
        raise ValueError("Intermediate value needs more display digits.")
    return [("decimalSeparatorButton" if ch=="." else "num"+ch+"Button") for ch in digits]+(["negateButton"] if value<0 else [])


def observe(name):
    raw=name.replace("−","-").replace("\u200e","").rstrip()
    m=re.search(r"(?<![0-9.,+-])(-?\d[\d,]*(?:\.\d+)?)$",raw)
    if not m or re.search(r"\d",raw[:m.start()]):
        return
    return Decimal(m[1].replace(",",""))


def operate(stages,stop,window=None):
    from backend import presence
    import uiautomation as ui
    before,_=presence.app_windows("calculator")
    stop()
    previous=window.pop("previous",None) if window is not None else None
    if previous and previous[0] in before:
        handle,pid,expression,answer=previous
        try:
            root=ui.ControlFromHandle(handle)
            controls={c.AutomationId:c for c,d in ui.WalkControl(root,maxDepth=14) if c.AutomationId}
            unchanged=(root.ProcessId==pid and controls["CalculatorExpression"].Name==expression
                       and observe(controls["CalculatorResults"].Name)==answer)
        except Exception:
            unchanged=False
        if not unchanged:
            return
        stop()
        return enter(stages,stop,window,handle,root,controls,previous)
    stop()
    handle=presence.launch("calculator")
    if type(handle)!=int or handle in before or handle not in presence.app_windows("calculator")[0]:
        return
    root=ui.ControlFromHandle(handle)
    end=time.monotonic()+4
    while time.monotonic()<end:
        stop()
        controls={c.AutomationId:c for c,d in ui.WalkControl(root,maxDepth=14) if c.AutomationId}
        if {"equalButton","CalculatorResults","CalculatorExpression","num0Button","clearButton"}<=controls.keys():
            break
        time.sleep(.1)
    else:
        return
    return enter(stages,stop,window,handle,root,controls,None)


def enter(stages,stop,window,handle,root,controls,previous):
    from backend import presence
    display=controls["CalculatorResults"]
    history=controls.get("CalculatorExpression")
    if not history or (not previous and history.Name.strip() not in ("","Expression is")):
        return
    if observe(display.Name)!=(previous[3] if previous else 0):
        return
    ops={"+":"plusButton","-":"minusButton","*":"multiplyButton","/":"divideButton"}
    steps=[]
    for index,(a,op,b,result) in enumerate(stages):
        ids=(["clearButton"] if index or previous else [])+buttons(a)+[ops[op]]+buttons(b)+["equalButton"]
        if not all(key in controls for key in ids):
            return
        steps.append((ids,op,result))
    expression=previous[2] if previous else history.Name
    actual=previous[3] if previous else 0
    for ids,op,result in steps:
        operand=""
        for key in ids:
            stop()
            if handle not in presence.app_windows("calculator")[0]:
                return
            if key=="clearButton" and (history.Name!=expression or observe(display.Name)!=actual):
                return
            controls[key].GetInvokePattern().Invoke()
            # UI Automation can return before Calculator consumes a digit.
            # Wait for each prefix without ever replaying a possibly sent key.
            if key.startswith("num") and key.endswith("Button"):
                operand+=key[3:-6]
                for _ in range(20):
                    stop()
                    if observe(display.Name)==Decimal(operand):
                        break
                    time.sleep(.035)
                else:
                    return
            elif key=="decimalSeparatorButton":
                operand+="."
            else:
                operand=""
        deadline=time.monotonic()+1.8
        while time.monotonic()<deadline:
            stop()
            actual=observe(display.Name)
            expression=history.Name
            if expression.rstrip().endswith("=") and actual is not None and (actual==result or op=="/" and abs(actual-result)<=abs(result)*Decimal("1e-15")):
                time.sleep(.08)
                if history.Name==expression and observe(display.Name)==actual and handle in presence.app_windows("calculator")[0]:
                    break
            time.sleep(.04)
        else:
            return
    if window is not None and "CalculatorExpression" in controls:
        if history.Name!=expression or observe(display.Name)!=actual:
            return
        window["current"]=(handle,root.ProcessId,expression,actual)
    return actual


def visible_result(current,answer):
    """Read back the same display and hit-test it without taking focus."""
    if not current:
        return False
    import win32gui as gui
    import uiautomation as ui
    handle,pid,expression,_=current
    if not gui.IsWindowVisible(handle) or gui.IsIconic(handle):
        return False
    root=ui.ControlFromHandle(handle)
    if root.ProcessId!=pid:
        return False
    controls={c.AutomationId:c for c,_ in ui.WalkControl(root,maxDepth=14)
              if c.AutomationId in {"CalculatorResults","CalculatorExpression"}}
    display=controls["CalculatorResults"]
    rect=display.BoundingRectangle
    if display.IsOffscreen or rect.right<=rect.left or rect.bottom<=rect.top:
        return False
    center=((rect.left+rect.right)//2,(rect.top+rect.bottom)//2)
    return (gui.GetAncestor(gui.WindowFromPoint(center),2)==gui.GetAncestor(handle,2)
            and controls["CalculatorExpression"].Name==expression
            and observe(display.Name)==answer)


def run(action,stop,signal,window=None):
    from fastapi import HTTPException
    response=dict(kind="system",input_kind="calculation",private=True,verified=False)
    if action[0]=="invalid":
        return dict(response,reply="Which calculation should I enter? For example, add 5 and 10.")
    expression=action[1]
    visible=action[2:]==("visible",)
    if visible and window is None:
        window={}
    shown=False
    try:
        stages=plan(expression)
    except ValueError as exc:
        return dict(response,reply=str(exc))
    try:
        for a,_,b,_ in stages:
            buttons(a)
            buttons(b)
    except ValueError:
        return dict(response,reply="An intermediate value needs more digits than I can enter exactly. I didn't change Calculator.")
    signal("execution")
    try:
        import pythoncom
        pythoncom.CoInitialize()
        try:
            actual=operate(stages,stop,window)
            if visible and actual is not None:
                try:
                    shown=visible_result(window.get("current"),actual)
                except Exception:
                    shown=False
        finally:
            pythoncom.CoUninitialize()
    except HTTPException:
        raise
    except Exception:
        actual=None
    stop()
    signal("verification")
    expected=stages[-1][-1]
    if actual is None or not (actual==expected or stages[-1][1]=="/" and abs(actual-expected)<=abs(expected)*Decimal("1e-15")):
        return dict(response,reply=f"{expression} = {expected:.16g}. I calculated it locally but couldn't verify the Calculator display.")
    if visible and not shown:
        return dict(response,reply=f"Calculator displayed {display_number(actual)}, but I couldn't confirm the result was still visible. I left the window open.")
    if window is not None:
        window["answer"]=actual
    sign="=" if actual==expected else "≈"
    return dict(response,verified=True,reply=f"{expression} {sign} {display_number(actual)}\nVerified in Windows Calculator.",
                spoken_summary=f"The answer is {display_number(actual)}.")

