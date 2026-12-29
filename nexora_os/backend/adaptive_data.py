"""Local data tasks. Generate pure functions without exposing the actual input to the model."""
import hashlib
import json
import math
import operator
import re
import threading
from collections import OrderedDict

from fastapi import HTTPException
from backend.ide import python_project as project
from backend.ide.python_sandbox import VerificationError,run

_cache=OrderedDict()
_lock=threading.Lock()


def parse(text):
    match=re.fullmatch(
        r"(?:(?:could|can|would) you )?(?:please )?"
        r"((?:calculate|compute|sort|group|transform|convert|extract|find|filter|remove duplicates|"
        r"deduplicate|count|reverse|rank|normalize|return|give me|get|rotate|merge|flatten|split|"
        r"reorder|rearrange|pick|keep|select|sum|multiply|double|square|round|identify|determine)"
        r"\b[^{}\[\]\r\n]{0,180}?)\s*:?\s*(\[[^\r\n]+\])\s*[.?!]?",text.strip(),re.I)
    if not match or re.search(r"\b(?:execute|command|files?|password|shell|download|upload|send|"
                              r"delete|install|script|open|launch|run|then|do not|don't|never)\b",match[1],re.I):
        return None
    try:
        values=json.loads(match[2])
    except (ValueError,RecursionError):
        return None
    if not isinstance(values,list) or not 1<=len(values)<=128:
        return None
    if all(type(x) in (int,float) and abs(x)<1e15 and math.isfinite(x) for x in values):
        kind="numbers"
    elif all(isinstance(x,str) and len(x)<=120 and x.isprintable() for x in values):
        kind="strings"
    else:
        return None
    task=" ".join(match[1].split())
    return task+" (input is a list of "+kind+")",values


def count_threshold(task,values):
    # Numeric boundaries are exact rules. Do not ask a model to guess the cut-off.
    match=re.fullmatch(
        r"count (?:[a-z ]{1,60} )?(above|over|greater than|below|under|less than|at least|at most) "
        r"(-?\d+(?:\.\d+)?)(?: (?:minutes?|hours?|seconds?|days?|ms|kg|km|units?|rupees|dollars|percent))?"
        r"(?: in| from| for)? \(input is a list of numbers\)",task,re.I)
    if not match or re.search(r"\b(?:not|and|or|distinct|unique|except|excluding|consecutive)\b",task,re.I):
        return None
    op=match[1].casefold()
    test={"above":operator.gt,"over":operator.gt,"greater than":operator.gt,"below":operator.lt,
          "less than":operator.lt,"under":operator.lt,"at least":operator.ge,"at most":operator.le}[op]
    cutoff=float(match[2])
    hits=[x for x in values if test(x,cutoff)]
    summary=f"{len(hits)} of {len(values)} {op} {match[2]}."
    return dict(kind="system",private=True,input_kind="calculation",verified=True,
                reply=summary+("\nMatching values · "+", ".join(map(str,hits)) if hits else ""),
                spoken_summary=summary)


def solve(request,check_stop,signal):
    task,values=request
    check_stop()
    direct=count_threshold(task,values)
    if direct:
        return direct
    key=hashlib.sha256(task.encode()).digest()
    with _lock:
        saved=_cache.get(key)
    try:
        check_stop()
        if saved:
            source,cases=saved
        else:
            signal("planning")
            cases=project.read_cases(project.generate(task,
                "Create three independent input/expected output tests for this transformation. "
                "Each input must be a short list of the requested type. Include repeated values "
                "and a boundary. Use distinct inputs and at least two different outputs.","cases"))
            if (len(cases)!=3 or len({json.dumps(x) for x,_ in cases})!=3
                    or len({json.dumps(y) for _,y in cases})<2
                    or not all(isinstance(x,list) and all(
                        isinstance(v,str) if isinstance(values[0],str) else type(v) in (int,float)
                        for v in x) for x,_ in cases)):
                raise VerificationError("Insufficient test coverage")
        feedback=""
        for attempt in range(3):
            check_stop()
            if attempt or not saved:
                signal("planning")
                source=project.generate(
                    "Requirement: "+task+"\n"+feedback+
                    "\nThe parameter value IS the flat list. Never unpack parameters. "
                    "Use constants for any ranks or thresholds in the requirement. "
                    "Example calls and expected results:\n"+
                    "\n".join(f"solve({x!r}) == {y!r}" for x,y in cases[:2])[:900],
                    "Write only a Python function def solve(value): accepting one flat list directly. "
                    "Return a JSON-compatible result. No IO, example calls, hardcoded answers, "
                    "markdown, or top-level code. Solve the general problem.","code")
                source=re.sub(r"^\x60\x60\x60(?:python|py)?\s*|\x60\x60\x60$","",source.strip()).strip()+"\n"
            signal("verification")
            _,failure=project.evaluate(source,cases,check_stop)
            if not failure:
                signal("execution")
                report=run(source,[values],check_stop)
                if "error" not in report:
                    result=json.dumps(report["results"][0],ensure_ascii=False,allow_nan=False)
                    if len(result)>3500:
                        raise VerificationError("Result too long")
                    check_stop()
                    with _lock:
                        _cache[key]=(source,cases)
                        if len(_cache)>32:
                            _cache.popitem(last=False)
                    note="Reused" if saved and not attempt else "Repaired" if attempt else "Created"
                    return dict(kind="system",private=True,input_kind="calculation",
                                reply=f"{result}\n\n{note} a local function. Passed 3 AI-generated tests.",
                                spoken_summary=result if len(result)<200 else "The result is in chat.")
                failure="The function also needs to handle a list of length "+str(len(values))
            feedback="\nTry a different algorithm. Previous failure: "+failure[:350]
    except HTTPException as exc:
        if exc.status_code not in (429,503):
            raise
        check_stop()
    except (ValueError,SyntaxError,RecursionError,OSError,TypeError,OverflowError):
        pass
    with _lock:
        if saved and _cache.get(key) is saved:
            del _cache[key]
    return repair_offer(task) or dict(kind="system",private=True,input_kind="calculation",verified=False,
                reply="I couldn’t verify a solution for this list. Give me one example of the output you expect.")


def repair_offer(goal):
    """Draft a standalone implementation brief. Sending still uses tool_bridge confirmation."""
    if (not goal.isprintable() or not 8<=len(goal)<=300 or re.search(
            r"[@\\/:=]|https?|\b(?:token|secret|passw\w*|credentials?|api key|account|"
            r"delete|uninstall|disable|erase|bypass|send|publish|pay|purchase|login|"
            r"never|don't|not|without|in my project|then)\b",goal,re.I)):
        return None
    from backend.live_skills import plan
    draft=("Ask Codex to build a standalone Aeris helper with tests in a new project. "
           "Use synthetic inputs only. Do not change Windows or the running app. "
           "Implement this capability: "+goal)
    steps=plan(draft)
    if len(steps)!=1 or steps[0].kind!="builder" or steps[0].value!=draft:
        return None
    return dict(kind="system",private=True,input_kind="helper",verified=False,
                reply="I couldn’t verify this task with my current tools. I prepared a Codex request to build and test a separate helper. Review it before sending. Nothing has been sent or installed.",
                suggestion=draft)
