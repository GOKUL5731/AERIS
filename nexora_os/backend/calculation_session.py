"""Short-lived verified calculations, scoped to the latest private dashboard reply."""
from decimal import Decimal
import re
import secrets
import time

from backend import calculator_action as calc

# Access only inside the desktop execution lock.
_sessions={}
REF=r"(?:that|it|this|the (?:answer|result|total)|that (?:answer|result|total))"


def parse(text,ref):
    text=" ".join(text.lower().split()).rstrip(".?!")
    text=re.sub(r"^(?:now|then|and then),? ","",text)
    if ref and re.fullmatch(r"(?:save|put|export|write|record) (?:that|it|this|the (?:answer|result|calculations?|history)|these calculations) (?:in|to|as|into) (?:an? )?(?:excel(?: (?:sheet|workbook|file|spreadsheet))?|spreadsheet)",text):
        return ("excel",)
    if not ref:
        return
    return continuation(text)


def continuation(text):
    """A single operation on the preceding result, with no app or file actions."""
    phrase=calc.spoken_numbers(text)
    number=r"(\d{1,12}(?:\.\d{1,12})?)"
    rules=[
        (rf"(?:multiply {REF} by|times|{REF} times|multiply by) {number}","*"),
        (rf"(?:divide {REF} by|divide by|{REF} divided by) {number}","/"),
        (rf"(?:add|plus|{REF} plus) {number}(?: to {REF})?","+"),
        (rf"(?:subtract|minus|{REF} minus) {number}(?: from {REF})?","-"),
    ]
    for pattern,operator in rules:
        if m:=re.fullmatch(pattern,phrase):
            return ("next",operator,m[1])
    for verb,factor in [("double","2"),("triple","3"),("halve","0.5")]:
        if re.fullmatch(verb+" "+REF,phrase):
            return ("next","*",factor)
    if m:=re.fullmatch(rf"(?:what is |calculate )?{number}(?: percent|%) of {REF}",phrase):
        return ("next","*",format(Decimal(m[1])/100,"f"))


def export(rows,stop,signal):
    from backend import workbook_register as books,table_questions
    signal("document")
    def cell(value):
        if len(value.replace(".","").lstrip("-0"))<=15 and Decimal(str(float(value)))==Decimal(value):
            return float(value)
        return value
    layout=books.Layout("Calculator history",("Step","Expression","Result"),
                        tuple((i,expr,cell(value)) for i,(expr,value) in enumerate(rows,1)))
    path,digest=books.publish(layout,stop)
    token,indexed=books.remember(path,digest,layout)
    table_questions.forget()
    summary="Saved the verified calculations to Excel."
    if not indexed:
        summary+=" Workbook history is unavailable."
    return dict(kind="system",private=True,input_kind="office",verified=True,workbook_ref=token,
                workbook_has_rows=True,reply=f"{summary}\nLast result · {rows[-1][1]}\n{path}",spoken_summary=summary)


def run(action,ref,stop,signal):
    now=time.monotonic()
    for key in list(_sessions):
        if _sessions[key][0]<=now:
            del _sessions[key]
    rows=()
    window={}
    if action[0] in ("next","excel"):
        if ref not in _sessions:
            return dict(kind="system",input_kind="calculation",private=True,verified=False,
                        reply="That calculation expired. Please give me the starting calculation again.")
        _,rows,window["previous"]=_sessions[ref]
        if action[0]=="excel":
            try:
                return export(rows,stop,signal)
            except (ValueError,OSError):
                return dict(kind="system",input_kind="calculation",private=True,verified=False,
                            calculation_ref=ref,reply="I couldn't verify the workbook. Your calculation is still available.")
        if len(rows)>=100:
            return dict(kind="system",input_kind="calculation",private=True,verified=False,
                        calculation_ref=ref,reply="This calculation history is full. Save it to Excel or start a new calculation.")
        action=("calculate",rows[-1][1]+action[1]+action[2])
    result=calc.run(action,stop,signal,window)
    if result["verified"]:
        token=secrets.token_hex(16)
        rows+=((action[1],format(window["answer"],"f")),)
        if ref:
            _sessions.pop(ref,None)
        while len(_sessions)>=32:
            del _sessions[next(iter(_sessions))]
        _sessions[token]=(time.monotonic()+600,rows,window.get("current"))
        result["calculation_ref"]=token
        if len(rows)>1:
            result["reply"]="\n".join(f"{expr} = {value}" for expr,value in rows[-5:-1])+"\n"+result["reply"]
    elif rows:
        result["calculation_ref"]=ref
    return result
