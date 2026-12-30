"""Resolve document requests by local calendar date, independently of filename."""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
import re
import time

DATES = r"\b(today|yesterday|this week|last week|\d{1,2} days? ago|\d{4}-\d{2}-\d{2})\b(?:'s)?"
DOWNLOADS = r"\b(?:in|from|to) (?:(?:my|the) )?downloads(?: folder| directory)?\b"
FORMATS = {"word":"docx", "powerpoint":"pptx", "presentation":"pptx", "excel":"xlsx",
           "spreadsheet":"xlsx", "workbook":"xlsx", "text":"txt","markdown":"md"}
KINDS = r"(pdf|word|docx|pptx|powerpoint|presentation|text|txt|markdown|md|excel|spreadsheet|workbook|xlsx|csv|file|document)s?"
ACTIONS = {"find":"find", "locate":"find", "show":"find", "list":"find", "open":"open",
           "summarize":"summary", "summarise":"summary", "analyze":"report", "analyse":"report"}


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    source: str
    label: str
    downloads_only: bool = False

    def timestamp(self, info):
        stamps = []
        if self.source not in ("modified",):
            created = getattr(info, "st_birthtime", None)
            if created is None:
                import os
                if os.name == "nt":
                    created = info.st_ctime
            if created is not None:
                stamps.append(created)
        if self.source not in ("created", "downloaded"):
            stamps.append(info.st_mtime)
        return max((s for s in stamps if self.start <= datetime.fromtimestamp(s).date() <= self.end), default=None)


def period(label, source):
    today = date.today()
    if label.endswith("week"):
        start = today - timedelta(days=today.weekday() + (7 if label=="last week" else 0))
        end = min(today, start + timedelta(days=6))
    elif "-" in label:
        start = end = date.fromisoformat(label)
    else:
        days = 0 if label=="today" else 1 if label=="yesterday" else int(label.split()[0])
        start = end = today - timedelta(days=days)
    return Period(start, end, source, label)


def normalize(command):
    text = " ".join(command.casefold().replace("’","'").strip(" .?!").split())
    text = re.sub(r"^(?:(?:hey )?(?:mira|kai|aeris)[, ]+)?(?:(?:can|could|would) you |please |you )?(?:please )?", "", text)
    text = re.sub(r"^(?:(?:give|show) me (?:a |the )?)?summary (?:of|for) ", "summarize ", text)
    verb, _, rest = text.partition(" ")
    # Correct only the read-only summary verb. Never infer an action from a filename.
    if verb.startswith("s") and 7 <= len(verb) <= 10 and max(
        SequenceMatcher(None,verb,v).ratio() for v in ("summarize","summarise")) >= .86:
        return "summarize "+rest
    return text


@dataclass(frozen=True)
class Recent:
    source: str
    label: str
    since: float
    until: float
    newest: bool
    downloads_only: bool = False

    def timestamp(self, info):
        stamp=info.st_mtime
        if self.source in ("created","downloaded"):
            import os
            stamp=getattr(info,"st_birthtime",info.st_ctime if os.name=="nt" else stamp)
        return stamp if self.since<=stamp<=self.until else None


def summary_target(text):
    """Extract the document phrase before interpreting its time or location."""
    text=re.sub(r" (?:please|for me)$","",text)
    verb=re.fullmatch(r"(?:summari[sz]e|explain|describe|tell(?: me)? about|give me (?:a )?(?:brief|overview|rundown) of) (.+)",text)
    question=re.fullmatch(r"(?:what is|what's) (.+) about|what (?:does|did) (.+) (?:say|contain|cover)",text)
    if not verb and not question:
        return
    return verb[1] if verb else question[1] or question[2]


def recent_summary(text):
    target=summary_target(text)
    if not target:
        return
    location=re.search(" "+DOWNLOADS+"$",target)
    if location:
        target=target[:location.start()]
    target=re.sub(r" (?:in|on|to) (?:(?:my|this|the) )?(?:system|computer|pc|laptop|device)$","",target)
    target=re.sub(r"^(?:my |the |th |that |a )","",target)
    event=r"(?:saved|downloaded|created|edited|updated|modified)"
    recency=r"(?:just now|just|recently|most recently|last|a moment ago|a few minutes ago|right now)"
    # Accept both "most recently saved PDF" and "PDF I just saved".
    prefix=re.match(r"^(latest|newest|most recent|recent|last|just|recently|most recently)(?: ("+event+r"))? ",target)
    when=source=None
    if prefix:
        when,source=prefix.groups()
        target=target[prefix.end():]
    suffix=re.search(r" (?:that |which )?(?:i |we |you |was |i've |i have )?(?:("+recency+r") ("+event+r")|("+event+r") ("+recency+r"))$",target)
    if suffix:
        if prefix:
            return
        when,source=suffix[1] or suffix[4],suffix[2] or suffix[3]
        target=target[:suffix.start()]
    if not when:
        return
    match=re.fullmatch(r"(?:([\w -]{1,60}?) )??"+KINDS+r"(?: files?| documents?)?",target)
    if not match:
        return
    name,fmt=match.groups()
    if name and re.search(r"\b(?:not|never|and|or|delete|send|share|open|upload|except|without|instead|from|only)\b",name):
        return
    ext="" if fmt in ("document","file") else FORMATS.get(fmt,fmt)
    source=source if source in ("downloaded","created") else "modified"
    now=time.time()
    if when in ("latest","newest","most recent","most recently","last"):
        window=Recent(source,"most recently",0,now,True)
    elif when in ("recently","recent"):
        window=Recent(source,"in the past 24 hours",now-86400,now,False)
    else:
        window=Recent(source,"in the past 15 minutes",now-900,now,False)
    return "summary",re.findall(r"[^\W_]+",name or ""),ext,replace(window,downloads_only=bool(location))


def parse(command, history=()):
    text = normalize(command)
    # A follow-up can refine the preceding user request, never an assistant's suggestion.
    if follow := re.fullmatch(r"(?:using (?:the )?automation[, ]+)?(?:you )?(?:access|check|search|look through) (?:all )?(?:the |my )?files? (?:from )?"+DATES,text):
        previous = next((t.content for t in reversed(history) if t.role=="user"), "")
        if previous:
            prior = parse(previous)
            if prior and prior[0]=="summary" and prior[3].label==follow[1]:
                return prior
        text = "find files "+follow[1]
    dates = list(re.finditer(DATES,text))
    if not dates:
        return recent_summary(text)
    if len(dates)!=1:
        return
    match = dates[0]
    target = " ".join((text[:match.start()]+" "+text[match.end():]).split())
    if description := summary_target(target):
        target = "summarize "+description
    target = re.sub(r"^(?:find|locate) (.+?) (?:and then|and|then) summari[sz]e (?:it|that)$",r"summarize \1",target)
    verb, _, rest = target.partition(" ")
    action = ACTIONS.get(verb)
    if not action:
        return
    source = re.search(r"\b(created|saved|downloaded|modified|changed|edited|updated)\b",rest)
    kind = ("downloaded" if source and source[1]=="downloaded" else
            "created" if source and source[1]=="created" else "modified" if source else "created or modified")
    downloads_only = bool(re.search(DOWNLOADS,rest))
    if downloads_only:
        if not source:
            kind = "downloaded"
        rest = re.sub(DOWNLOADS," ",rest)
    if source:
        rest = re.sub(r"\b(?:(?:that |which )?(?:i |we |you |was |were )?)?"+source[1]+r"\b"," ",rest)
    rest = " ".join(re.sub(r"\b(?:all|the|a|my|from|on|me|for)\b"," ",rest).split())
    rest = re.sub(r" (?:files?|documents?)$", "", rest) if re.fullmatch(KINDS+r" (?:files?|documents?)",rest) else rest
    found = re.fullmatch(r"(?:([\w -]{1,70}?) )?"+KINDS+r"(?: files?| documents?)?",rest)
    if not found:
        return
    title, fmt = found.groups()
    if title and re.search(r"\b(?:and|or|not|delete|send|share|opened|read|accessed|online|email|gmail|instead|except|upload|don't|never|without)\b",title):
        return
    ext = "" if fmt in {"file","document"} else FORMATS.get(fmt,fmt)
    try:
        window = replace(period(match[1],kind),downloads_only=downloads_only)
    except ValueError:
        return
    return action, re.findall(r"[^\W_]+",title or ""),ext,window
