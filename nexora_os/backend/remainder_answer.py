"""Check small, explicitly stated classroom remainder puzzles without app input."""
import math
import re

from backend.task_intent import LEAD


def solve(command,remember=None):
    text=LEAD.sub("", " ".join(command.lower().split()),count=1)
    start=re.match(
        r"(?:(?:without opening (?:any )?(?:apps|applications)|no apps)[,.: ]+)?"
        r"(?:(?:find|give me|what is|what's|determine|work out) )?(?:the )?"
        r"(?:smallest|least|lowest|minimum) positive (?:whole number|number|integer)"
        r"(?: (?:that|which))?(?: (?:gives|leaves|has|with|satisfying))?[: ,]+",text)
    if not start:
        return
    tail=text[start.end():]
    if not re.search(r"\b(?:remainders?|mod(?:ulo)?)\b",tail):
        return
    def response(message,ok=False):
        return dict(kind="system",verified=ok,reply=message,private=True)
    proof_request=(r"(?:show|explain|demonstrate|verify|prove)(?: (?:me )?(?:why|how))?"
                   r"(?: you (?:checked|verified|know|found))?(?: that)?"
                   r"(?: (?:it|this|the answer|the result)(?: is|'s) (?:the )?(?:smallest|least|minimum)(?: (?:one|number|integer))?"
                   r"| (?:it|the answer|your answer|your work|your checks?|your steps|the checks?))?")
    tail=re.sub(r"[.?!;, ]+(?:and )?"+proof_request+r"[.?! ]*$","",tail)
    short=re.search(r"[.?!;, ]+(?:just the answer|answer only|only the number)[.?! ]*$",tail)
    if short:
        tail=tail[:short.start()]
    pairs=[]
    for clause in re.split(r"\s*(?:[,;]\s*(?:and )?|\band\b)\s*",tail.rstrip(" .?!")):
        m=re.fullmatch(r"(?:(?:leaves|gives|has) )?(?:(?:a )?remainder(?: of)? )?(\d{1,5}) (?:when divided by|on division by|mod|modulo) (\d{1,5})",clause)
        if not m or len(pairs)>=10:
            return response("Please give each remainder and divisor separately, such as “remainder 2 when divided by 5”.")
        r,d=map(int,m.groups())
        if not d or r>=d:
            return response("Use a positive divisor and a remainder smaller than that divisor.")
        pairs.append((r,d))
    answer=check(pairs,short=bool(short))
    if remember and answer["verified"]:
        remember(answer,"remainders",tuple(pairs))
    return answer


def check(pairs,short=False,candidate=None):
    def response(message,ok=False):
        return dict(kind="system",verified=ok,reply=message,private=True)
    # Positive candidates start at one, even when every remainder is zero.
    period=math.lcm(*(d for _,d in pairs))
    limit=min(period,100000)
    result=next((i for i in range(1,limit+1) if all(i%d==r for r,d in pairs)),None)
    if result is None:
        if limit<period:
            return response(f"No match from 1 through {limit}. I haven't checked the full range.")
        return response(f"No solution. I checked 1 through {period}, and the remainders repeat every {period} integers.",True)
    checks=[]
    for r,d in pairs:
        q,rem=divmod(result,d)
        if rem!=r or q*d+r!=result:
            return response("I couldn't verify all the remainders.")
        checks.append(f"{result} = {d} × {q} + {rem}")
    if short:
        return response(str(result),True)
    comparison=""
    if candidate is not None:
        bad=[f"{candidate} divided by {d} leaves {candidate%d} instead of {r}." for r,d in pairs if candidate%d!=r]
        if candidate<=0:
            comparison=f"{candidate} isn't positive."
        elif bad:
            comparison=" ".join(bad)
        elif candidate!=result:
            comparison=f"{candidate} meets all the conditions, but {result} is smaller."
        else:
            comparison=f"Yes, {candidate} is the minimum."
        comparison+="\n"
    proof=f"I checked every positive integer below {result}. None met all the conditions." if result>1 else "1 is the first positive integer."
    if result>1 and len(pairs)>1:
        candidates=[i for i in range(1,result+1) if all(i%d==r for r,d in pairs[:-1])]
        if len(candidates)<=10:
            r,d=pairs[-1]
            proof+=f" Matching all but the last condition through {result}: "+", ".join(map(str,candidates))+f". Their remainders on division by {d} are "+", ".join(str(i%d) for i in candidates)+f". The first match for {r} is {result}."
    return response(comparison+f"The smallest positive integer is {result}.\n"+"\n".join(checks)+"\n"+proof,True)
