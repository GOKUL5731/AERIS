"""Read-only math turns. Context contains validated numbers and operators only."""
from decimal import Decimal,localcontext
from fractions import Fraction
import re
import secrets
import threading
import time

from backend import calculator_action as calc,remainder_answer
from backend.task_intent import request_line


_problems={}
_lock=threading.Lock()
_number=r"-?\d{1,16}(?:\.\d{1,16}|/[1-9]\d{0,15})?"
_explain=r"(?:show (?:me )?(?:the steps|your (?:work|steps)|how(?: you (?:checked|got|calculated) (?:that|it))?)|explain(?: (?:why|it|that|your answer))?|check (?:it|that|your answer)(?: again)?|double[- ]check(?: it)?|are you sure|why)"


def remember(answer,kind,data):
    key=secrets.token_hex(16)
    now=time.monotonic()
    with _lock:
        for old in list(_problems):
            if _problems[old][0]<=now or len(_problems)>=64:
                del _problems[old]
        _problems[key]=(now+300,kind,data)
    answer.update(math_ref=key,input_kind="calculation")


def number(value):
    """Use decimal notation only when the decimal terminates."""
    d=value.denominator
    for factor in (2,5):
        while d%factor==0:
            d//=factor
    if d!=1:
        return str(value)
    with localcontext() as ctx:
        ctx.prec=len(str(abs(value.numerator)))+value.denominator.bit_length()+1
        return calc.display_number(Decimal(value.numerator)/value.denominator)


def evaluate(expr,explain=False,candidate=None,save=None):
    try:
        stages=calc.plan(expr,exact=True)
    except ValueError as exc:
        return dict(kind="system",reply=str(exc),verified=False)
    result=stages[-1][-1]
    value=number(result)
    lines=[]
    if candidate is not None:
        lines.append(("Yes. " if Fraction(candidate)==result else "No. ")+f"{expr} = {value}.")
    if explain:
        for a,op,b,c in stages:
            lines.append(f"{number(a)} {op} {number(b)} = {number(c)}")
    spoken=" ".join(lines) if lines else value
    answer=dict(kind="system",reply="\n".join(lines) or value,spoken_summary=spoken,verified=True)
    if save:
        save(answer,"expression",expr)
    return answer


def arithmetic(text,save=None):
    line=request_line(text).casefold().replace("’","'")
    line=re.sub(r"^(?:without opening (?:any )?(?:apps|applications)|no apps)[,.: ]+","",line)
    line=re.sub(r"^(?:give|tell|show) me ","",line)
    constraint=r"(?:just (?:give me )?(?:the )?(?:answer|result|number)(?: (?:to|for))?|(?:the )?(?:answer|result|number) only|no explanation|nothing else)"
    expr=re.sub(r"^"+constraint+r"[,.: ]+|[?!.,;: ]+"+constraint+r"$","",line)
    explain=re.search(r"[?!.,;: ]+(?:and )?"+_explain+r"$",expr)
    if explain:
        expr=expr[:explain.start()]
    assertion=re.fullmatch(r"(?:is |does |check whether |verify that )?(.+?)\s*(?:=|\bequals?(?: to)?\b)\s*("+_number+r")",expr)
    if assertion:
        expr=assertion[1].strip()
    # A date or phone number alone is ambiguous. Never treat it as subtraction.
    if re.fullmatch(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|\+?\d{2,4}-\d{3,4}-\d{4}",expr):
        return
    action=calc.expression(expr)
    if not action or action[0]!="calculate" or not re.search(r"[\d)][+*/-]",action[1]):
        return
    return evaluate(action[1],bool(explain),assertion[2] if assertion else None,save)


def follow(text,key):
    if not key:
        return
    line=request_line(text).casefold().replace("’","'")
    check=re.fullmatch(r"(?:why (?:not|isn't it|is it not)|is(?: it| the answer)?|could it be|what about|how about|check) ("+_number+r")(?: instead| correct| right)?",line)
    literal=r"(\d{1,15}(?:\.\d{1,14})?)"
    edit=re.fullmatch(r"(?:replace|change|switch) (?:the )?"+literal+r" (?:with|to|for) "+literal,line)
    reverse=re.fullmatch(r"(?:use|try|make it|what if we use) "+literal+r" instead of "+literal,line)
    if not check and not edit and not reverse and not re.fullmatch(_explain,line):
        return
    with _lock:
        previous=_problems.get(key)
    if not previous or previous[0]<=time.monotonic():
        return dict(kind="system",verified=False,reply="Please repeat the calculation so I can check it again.")
    _,kind,problem=previous
    if edit or reverse:
        old,new=edit.groups() if edit else reverse.groups()[::-1]
        if kind!="expression":
            return dict(kind="system",verified=False,reply="Please give the updated remainders and divisors together.")
        matches=list(re.finditer(r"(?<![\d.])"+re.escape(old)+r"(?![\d.])",problem))
        if len(matches)!=1:
            return dict(kind="system",verified=False,math_ref=key,
                        reply=f"Please restate the calculation. I found {len(matches)} matches for {old} in {problem}.")
        match=matches[0]
        revised=problem[:match.start()]+new+problem[match.end():]
        return evaluate(revised,True,save=remember)
    candidate=check[1] if check else None
    if kind=="remainders":
        if candidate and not re.fullmatch(r"-?\d+",candidate):
            return dict(kind="system",verified=False,reply="Please give a whole number to check.")
        result=remainder_answer.check(problem,candidate=int(candidate) if candidate else None)
    else:
        result=evaluate(problem,not check,candidate)
    result.update(math_ref=key,input_kind="calculation")
    return result
