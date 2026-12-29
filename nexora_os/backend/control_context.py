"""Short-lived, one-use bindings for explicitly identified controls.

Only used under the local desktop execution lock. No field contents, DOM nodes
or coordinates are sent to the dashboard.
"""
from dataclasses import dataclass,replace
import re
import secrets
import time

from backend.task_intent import LEAD


@dataclass(frozen=True)
class Binding:
    plan: object
    window: object
    expires: float
    anchor: str=""


_recent={}


def clarification(key,text):
    """Ask once for missing data. Never infer a new destination or reset the expiry."""
    saved=_recent.get(key)
    if (not saved or saved.anchor or saved.expires<=time.monotonic()
            or saved.plan.kind not in {"point","field"} or not saved.plan.label):
        return
    line=LEAD.sub("",text.strip(),count=1)
    if not re.fullmatch(
        r"(?:type|enter|insert|write|fill (?:this|it|that field) with) "
        r"(?:it|that|this|(?:my|our|the|that|this) (?:full |first |last |previous |same )?"
        r"(?:name|city|address|email(?: address)?|phone(?: number)?|number|text|value|answer|result|thing))"
        r"(?: here| there| in that field| into it)?[.!?]*",line,re.I):
        return
    if saved.window:
        try:
            if not saved.window.current():
                return
        except Exception:
            return
    token=secrets.token_hex(16)
    del _recent[key]
    _recent[token]=replace(saved,anchor=key)
    return dict(kind="system",input_kind="typing",private=True,verified=False,control_ref=token,
                awaiting_field_value=True,spoken_summary="What exact text should I enter in the selected field?",
                reply='What exact text should I enter in the selected field? Reply in quotes or say “Aeris, the value is” followed by the text. Nothing sent.')


def pending_value(key):
    saved=_recent.get(key)
    return saved if saved and saved.anchor and saved.expires>time.monotonic() else None


def answer(text,*,spoken=False):
    """Only explicitly delimited data can complete a clarification without a verb."""
    from backend.guided_input import field_value
    if spoken:
        # Whisper may punctuate pauses inside the cue. Keep the data itself
        # case-sensitive and leave typed input and quoted punctuation intact.
        text=re.sub(r"^the[, ]+(value|text)[, ]+is[,: ]+",r"the \1 is ",text,flags=re.I)
        if re.fullmatch(r"[ck]ansel[.!?]*",text,re.I):
            return ("cancel","")
        text=re.sub(r'(?<=[”"])\.$',"",text)
    if re.fullmatch(r"(?:cancel|never mind|nevermind|skip|no thanks)[.!?]*",text,re.I):
        return ("cancel","")
    match=re.fullmatch(r"(?:the value is|the text is) (.+)",text,re.I)
    if match or text.startswith(('"','“')):
        raw=match[1] if match else text
        if spoken and match and not raw.startswith(('"','“')):
            raw=re.sub(r"(?<=\w)\.$","",raw)
        value=field_value(raw)
        return ("answer",value)


def bind(result,plan,window=None,token=None):
    if not result.get("verified") or plan.value or plan.kind not in {"field","point","point_control"}:
        return result
    now=time.monotonic()
    for key in list(_recent):
        if _recent[key].expires<=now or len(_recent)>=16:
            del _recent[key]
    key=token or secrets.token_hex(16)
    _recent[key]=Binding(plan,window,now+90)
    result["control_ref"]=key
    if window is not None:
        from backend.app_continuation import remember_window
        from backend.live_apps import WindowResult
        result["window_ref"]=remember_window(WindowResult("",plan.app,window))
    return result


def refers_to_window(plan):
    return not plan.title and bool(re.fullmatch(r"(?:it|(?:that|this|the same|the previous)(?: app| application| window)?)",plan.app,re.I))


def previous_window(key,plan):
    from backend.app_continuation import forget_window
    entry=forget_window(key)
    if not entry or entry[0]<=time.monotonic():
        return None,"I don't have a current window reference. Name the open application first."
    _,name,window,_=entry
    try:
        if window.current():
            return replace(plan,app=name,bound_window=window),window
    except Exception:
        pass
    return None,"The previous window changed. No input sent."


def named_field(line):
    """Recognize a newly named field within the previous form, without app lookup."""
    from backend.guided_input import InputPlan, field_value
    line=re.sub(r"^(?:no|actually|instead)[, ]+", "", line,flags=re.I)
    line=re.sub(r"\s+instead[.!?]*$", "", line,flags=re.I)
    field=r"(?:the )?(?P<label>[\w .'-]{1,60}?) (?:field|(?:text ?)?box|input)"
    entry=r"(?P<entry>[^\r\n]{1,400}?)"
    for pattern in (
        rf"(?:put|place|enter|type|write|insert)(?: exactly)? {entry} (?:in|into) {field}",
        rf"(?:fill(?: in| out)?|set) {field} (?:with|to|as) {entry}",
        rf"(?P<verb>click(?: on| in| inside)?|focus|select|highlight|point to|show me|mark|use) {field}(?:,? (?:and then|then|and) (?:enter|type|write|insert)(?: exactly)? {entry})?",
    ):
        m=re.fullmatch(pattern+r"[.!?]?",line,re.I)
        if not m:
            continue
        label=m["label"].strip()
        if label.casefold() in {"this","that","same","highlighted","selected"}:
            return None
        if re.search(r"\b(?:other|next|previous|different|and|or|then|in|into|on|click|submit|save|send|delete|press|field|box|input)\b",label,re.I) or label.casefold() in {"first","second","last"}:
            return ("invalid","")
        verb=(m.groupdict().get("verb") or "").lower()
        point=verb in {"highlight","point to","show me","mark","use"}
        value=field_value(m["entry"]) if m["entry"] else ""
        if value is None or (point and value):
            return ("invalid","")
        return ("destination",InputPlan("", "point" if point else "field",label,value,guide=True))


def instruction(text):
    line=LEAD.sub("",text.strip(),count=1)
    target=r"(?:(?:in|into|on|inside) )?(?:it|there|here|that|this|(?:that|this|the highlighted|the same) (?:field|box|button|control))"
    click=rf"(?:click|tap|focus|select) {target}"
    checked=re.fullmatch(click+r",? (?:and then|then|and) (?:verify|check for|confirm that) (.{1,90}?)(?: appears| is visible)?[.!?]*",line,re.I)
    if checked:
        return ("check",checked[1].strip('“”"'))
    if re.fullmatch(click+r"[.!?]*",line,re.I):
        return ("click","")
    if re.fullmatch(r"(?:highlight|mark|point (?:at|to)|show me) "+target+r"(?: again)?[.!?]*",line,re.I):
        return ("mark","")
    if destination:=named_field(line):
        return destination
    match=re.fullmatch(rf"(?:{click},? (?:and then|then|and) )?(?:type|enter|insert|write)(?: exactly)?(?:\s*:\s*| )(.+?) (?:there|here|(?:in|into) (?:it|that field|the highlighted field))[.!?]*",line,re.I)
    if not match:
        match=re.fullmatch(rf"(?:{click},? (?:and then|then|and) )?(?:type|enter|insert|write)(?: exactly)?(?:\s*:\s*| )(.+)|fill {target} with (.+)",line,re.I)
    if not match:
        return
    from backend.guided_input import field_value
    value=field_value(next(v for v in match.groups() if v))
    if value is None:
        return ("invalid","")
    return ("type",value)


def resolve(key,intent,person):
    saved=_recent.pop(key,None)
    if not saved or saved.expires<=time.monotonic():
        return None,"That control reference expired. Point out the control again."
    action,value=intent
    previous=saved.plan
    if action=="cancel":
        return None,"Cancelled the field request. Nothing sent."
    if action=="answer":
        if not saved.anchor or not value:
            return None,"I need a current field question and a clear value. Nothing sent."
        action="type"
    key=saved.anchor or key
    button=previous.kind=="point_control"
    expected=""
    if action=="check":
        if not button or not value.strip() or not value.isprintable():
            return None,"Choose a button and tell me what should appear after clicking it."
        expected,value=value,""
    if action=="invalid" or button and action=="type":
        return None,"Please name the field and quote the exact text to enter. Nothing sent."
    if action=="destination":
        same=not button and value.label.casefold()==previous.label.casefold()
        plan=replace(value,app=previous.app,title=previous.title,person=person,prior=key,
                     redirect=not same,runtime=previous.runtime if same else (),
                     role=previous.role if same else "")
    else:
        if action=="mark":
            kind="point_control" if button else "point"
        else:
            kind="click_control" if button else "field"
        plan=replace(previous,kind=kind,value=value,person=person,guide=action=="mark",expected=expected,
                     prior=key,redirect=False,focused=previous.kind=="field" and action=="type")
    if saved.window:
        try:
            if not saved.window.current():
                return None,"That window changed. Nothing sent."
        except Exception:
            return None,"I couldn't verify the earlier window. Nothing sent."
    return replace(plan,bound_window=saved.window),saved.window
