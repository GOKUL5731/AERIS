"""Text-only time blocks. No calendar entries, timers or persistent state."""
import re
from backend.task_intent import LEAD

CLOCK=r"(?:[01]\d|2[0-3]):[0-5]\d"
START=r"(?:(?:0?[1-9]|1[0-2])(?::[0-5]\d)?\s*[ap]m|(?:[01]?\d|2[0-3]):[0-5]\d)"
WORDS="zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS="twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER=rf"(?:\d{{1,3}}|(?:{'|'.join(TENS)})(?:[ -](?:{'|'.join(WORDS[1:10])}))?|{'|'.join(WORDS)})"
HOURS=rf"{NUMBER}[ -]*(?:hours?|hrs?|h)"
MINS=rf"{NUMBER}[ -]*(?:minutes?|mins?|m)"
DURATION=rf"({HOURS}(?: *(?:and )?{MINS})?|{MINS})"
LABEL=r"[\w][\w -]{0,44}?"
UNCHANGED="The schedule is unchanged."


def failure(reason,editing):
    prefix=UNCHANGED+" " if editing else ""
    return dict(kind="chat",verified=False,reply=prefix+reason)

def number(text):
    if text.isdigit():
        return int(text)
    words=text.lower().replace("-"," ").split()
    if words[0] in TENS:
        return 10*(TENS.index(words[0])+2)+(WORDS.index(words[1]) if len(words)>1 else 0)
    return WORDS.index(words[0])


def minutes(text):
    return sum(number(amount)*(60 if unit.lower()=="h" else 1)
               for amount,unit in re.findall(rf"({NUMBER})[ -]*([hm])",text,re.I))

def time_value(text):
    parts=re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)?",text,re.I)
    hour=int(parts[1])
    if parts[3]:
        hour=hour%12+(12 if parts[3].lower()=="pm" else 0)
    return hour*60+int(parts[2] or 0)

def clock(value):
    return f"{value//60:02d}:{value%60:02d}"

def previous(history):
    # Only cross a failed schedule edit. Unrelated chat turns end this context.
    while (len(history)>=3 and history[-1].role=="assistant"
           and history[-1].content.startswith(UNCHANGED+" ")
           and history[-2].role=="user"):
        history=history[:-2]
    if not history or history[-1].role!="assistant":
        return
    rows=[]
    for row in history[-1].content.splitlines():
        m=re.fullmatch(rf"({CLOCK})–({CLOCK}) ({LABEL})",row)
        if not m or rows and end!=time_value(m[1]):
            return
        if not rows:
            start=time_value(m[1])
        end=time_value(m[2])
        if end<=time_value(m[1]) or len(rows)>=30:
            return
        rows.append((m[3],end-time_value(m[1])))
    if rows:
        return start,rows


def item(text):
    if task:=re.fullmatch(rf"({LABEL})(?:\s*:\s*| (?:for )?){DURATION}",text,re.I):
        if re.search(r"\b(?:days?|weeks?|hours?|minutes?|hundred|thousand)$",task[1],re.I):
            return
        return task[1],minutes(task[2])
    if task:=re.fullmatch(rf"(?:a |an )?{DURATION} (?:for )?({LABEL})",text,re.I):
        return task[2],minutes(task[1])


def adjustment(line):
    label=rf"(?:the )?({LABEL})"
    for pattern,mode,reverse in [
        (rf"(?:lengthen|extend|increase) {label} by {DURATION}","add",False),
        (rf"(?:shorten|reduce|cut) {label} by {DURATION}","subtract",False),
        (rf"(?:add|give) {DURATION} to {label}","add",True),
        (rf"(?:subtract|take|remove) {DURATION} (?:from|off) {label}","subtract",True),
        (rf"make {label} {DURATION} longer","add",False),
        (rf"make {label} {DURATION} shorter","subtract",False),
        (rf"(?:set|change|adjust) {label} to {DURATION}(?: instead)?","set",False),
        (rf"make {label} (?:last )?{DURATION}(?: instead)?","set",False),
    ]:
        if m:=re.fullmatch(pattern,line,re.I):
            name,amount=m.groups()[::-1] if reverse else m.groups()
            return mode,name,minutes(amount)
    if m:=re.fullmatch(rf"give {label} ({NUMBER}) more (minutes?|hours?)",line,re.I):
        return "add",m[1],minutes(m[2]+" "+m[3])
    if m:=re.fullmatch(rf"(?:(?:move|shift|change|set) (?:the )?(?:start(?: time)?|schedule) to|start(?: it| the schedule)? at) ({START})(?: instead)?",line,re.I):
        return "start","",time_value(m[1])
    if m:=re.fullmatch(rf"(?:insert|add) (.+?) (after|before) {label}",line,re.I):
        if entry:=item(m[1]):
            return m[2].lower(),m[3],entry
    if m:=re.fullmatch(rf"(?:move|put) {label} (after|before) {label}",line,re.I):
        return "move-"+m[2].lower(),m[3],m[1]


def index_of(rows,label):
    matches=[i for i,(name,_) in enumerate(rows) if name.casefold()==label.casefold()]
    return matches[0] if len(matches)==1 else None


def plan(text,history):
    line=" ".join(LEAD.sub("",text.strip()).rstrip(".!?").split())
    line=re.sub(r"[.;] (?:return|show|give|output) only (?:the )?(?:time )?ranges and labels$|[.;] no extra text$","",line,flags=re.I)
    m=re.fullmatch(rf"(?:(?:make|create|build|give me|write|plan) (?:a |my )?)?(?:text-only )?(?:schedule|itinerary|timeline) (?:starting |from |starts )?(?:at )?({START})(?:,? with |[: ,]+)(.+)",line,re.I)
    if m:
        start=time_value(m[1])
        items=re.sub(rf"({HOURS}) and (?={MINS}\b)",r"\1 ",m[2],flags=re.I)
        rows=[item(part) for part in re.split(r"[,;]\s*(?:and )?|\s+and\s+",items,flags=re.I)]
        if not all(rows):
            return
    else:
        context=previous(history)
        if not context:
            return
        start,rows=context
        line=re.sub(r"^(?:actually|instead|no|sorry)[, ]+","",line,flags=re.I)
        line=re.sub(r",? (?:and |then )?(?:update|adjust|shift|recalculate) (?:the rest|the remaining times|everything else|the schedule)$","",line,flags=re.I)
        edits=[adjustment(part) for part in re.split(r"(?:[,;.] | )(?:and then |then |and )(?=add |give |cut |make |set |lengthen |extend |reduce |shorten |move |insert |shift |change |start )",line,flags=re.I)]
        if not edits[0]:
            return
        if not all(edits) or len(edits)>10:
            return failure("I couldn't verify every schedule change. Please separate the changes.",True)
        for mode,label,amount in edits:
            if mode=="start":
                start=amount
                continue
            i=index_of(rows,label)
            if i is None:
                return failure(f"Which schedule item do you mean by “{label}”? Please use a unique label.",True)
            if mode.startswith("move-"):
                source=index_of(rows,amount)
                if source is None or source==i:
                    return failure("Please name two different, uniquely labelled schedule items.",True)
                amount=rows.pop(source)
                i-=int(source<i)
                mode=mode[5:]
            if mode in ("before","after"):
                rows.insert(i+int(mode=="after"),amount)
            else:
                name,duration=rows[i]
                rows[i]=(name,amount if mode=="set" else duration+(-amount if mode=="subtract" else amount))
    if not 1<=len(rows)<=30 or any(d<=0 for _,d in rows) or start+sum(d for _,d in rows)>=1440:
        return failure("Use at most 30 items, positive durations and a finish before midnight.",not m)
    result=[]
    for name,duration in rows:
        result.append(f"{clock(start)}–{clock(start+duration)} {name}")
        start+=duration
    return dict(kind="chat",verified=True,reply="\n".join(result))
