"""Plan a source-backed deliverable from the user's outcome, before opening any page."""
import json
import re

from fastapi import HTTPException
from backend import page_digest
from backend.mixed_sequence import Sequence

SOURCE=re.compile(r"https?://[^\s<>]+|\b(?:this|the current) (?:web ?page|page|article|site)\b",re.I)
FORMAT=re.compile(r"\b(?:word(?: document| report)?|docx|pdf(?: report| file)?|power ?point(?: presentation| deck)?|pptx|slide deck|slides|presentation|notes)\b",re.I)
REQUEST=re.compile(r"^(?:(?:can|could|would|will) you |please |hey |kindly )*(?:make|give|build|draft|prepare|write|create|turn|put|convert|use|summari[sz]e|condense|distill|save|export|i (?:need|want|would like)|i'd like|pull together|get me)\b",re.I)
EXCLUDE=re.compile(r"\b(?:no|not|never|avoid|instead|without|except|don't|dont|skip|only if|or|either|"
                   r"send|post|share|publish|email|upload|download|pay|delete|replace|overwrite|edit|"
                   r"then|password|passcode|otp|login|private|account|token|secret|click|fill|submit|"
                   r"remind|schedule|task|excel|compare|verbatim|translate|screenshot|print|"
                   r"how|why|example|instructions|tutorial on|word count|one word|single word|"
                   r"word for word|word limit|word meaning|define|open|launch|instead of|don’t)\b|"
                   r"\d+[- ]*(?:word|slide|page)|@|[;]",re.I)
SCHEMA={"type":"object","properties":{
    "intent":{"enum":["summary","focused","other"]},
    "topic":{"type":"string"},
    "outputs":{"type":"array","items":{"enum":["docx","pptx","note","pdf"]},"maxItems":4}},
    "required":["intent","topic","outputs"],"additionalProperties":False}
SYSTEM="""Extract document requirements as JSON. The user has supplied a web page.
Examples:
Save this page as a PDF => {"intent":"summary","topic":"","outputs":["pdf"]}
Turn this page into a presentation => {"intent":"summary","topic":"","outputs":["pptx"]}
Write a Word report and slides from this page => {"intent":"summary","topic":"","outputs":["docx","pptx"]}
Prepare slides on solar energy based on this page => {"intent":"focused","topic":"solar energy","outputs":["pptx"]}
Take notes on admissions from this page => {"intent":"focused","topic":"admissions","outputs":["note"]}
How do I open Word? => {"intent":"other","topic":"","outputs":[]}
Copy the subject exactly if specified. Otherwise use summary and an empty topic.
Use other for advice, extra actions or unrelated requests. Extract only requested formats."""


def formats(text):
    result=[]
    for match in FORMAT.finditer(text):
        word=match[0].lower()
        fmt="docx" if word.startswith(("word","docx")) else "pdf" if word.startswith("pdf") else "note" if word=="notes" else "pptx"
        if fmt not in result:
            result.append(fmt)
    return result


def plan(text,answer):
    from backend.presence import Conversation
    from backend import page_recipes
    if len(text)>700 or not REQUEST.match(text):
        return
    sources=list(SOURCE.finditer(text))
    if len(sources)!=1:
        return
    match=sources[0]
    name=match[0].rstrip(".,!?")
    if "://" in name:
        if not page_digest.allowed(name):
            return
        source=("capture",name)
    else:
        source=("snapshot","")
    prompt=text[:match.start()]+"this page"+text[match.end():]
    outputs=formats(prompt)
    if not outputs or EXCLUDE.search(prompt) or any(c in prompt for c in '"“”' + chr(96)):
        return
    rule,subject=page_recipes.classify(prompt,FORMAT)
    if subject and not page_digest.focus_terms(subject):
        rule=""
    def sequence(topic,method):
        return Sequence((source,("digest",topic),*(("save_digest",fmt) for fmt in outputs)),
                        recipe=rule if topic.casefold()==subject else "",planner=method)
    if page_recipes.verified(rule):
        return sequence(subject,"learned")
    try:
        data=json.loads(answer(Conversation(text=prompt),control_plan=(SYSTEM,SCHEMA)))
        if not isinstance(data,dict) or set(data)!=set(SCHEMA["required"]):
            return
        if (not isinstance(data["outputs"],list) or len(data["outputs"])!=len(outputs)
                or set(data["outputs"])!=set(outputs) or not isinstance(data["topic"],str)):
            return
        topic=data["topic"].strip()
        if data["intent"]=="focused":
            if (not 3<=len(topic)<=150 or not page_digest.focus_terms(topic)
                    or not re.search(r"(?<!\w)"+re.escape(topic)+r"(?!\w)",prompt,re.I)
                    or FORMAT.search(topic) or SOURCE.search(topic)):
                return
        elif data["intent"]!="summary" or topic:
            return
    except HTTPException as exc:
        if exc.status_code not in (409,429,503):
            raise
        if rule and exc.status_code in (429,503):
            return sequence(subject,"offline")
        return
    except (TypeError,ValueError,KeyError):
        return
    return sequence(topic,"model")

# Follow-ups refer to a source snapshot attached to the preceding chat turn.
# A request for "this page" continues to refer to the live browser instead.
_OUTPUT=r"(?:a |an |my )?(?:word(?: report| document)?|docx|pdf(?: report| file)?|power ?point(?: presentation| deck)?|pptx|slide deck|slides|presentation|notes)"
_OUTPUTS=_OUTPUT+r"(?: (?:and|plus) "+_OUTPUT+r"){0,2}"
_REFERENCE=(r"(?:it|that|this|these sources|those sources|(?:this|that|the|our) "
            r"(?:report|summary|research|comparison|findings|results|source|article above)|"
            r"(?:the )?(?:first|second|third|last|\d+(?:st|nd|rd|th)) (?:source|article|page)|source (?:number )?#?\d+)")
_PREFIX=r"(?:(?:can|could|would) you )?(?:please )?(?:also |now )?"
_FOCUS=r"(?: (?:about|on|focused on|focusing on) ([\w -]{3,100}))?"


def library(text):
    """The user explicitly selects their library. Never substitute a live web search."""
    text=" ".join(text.split()).rstrip(".!?")
    if "research" not in text.casefold() or EXCLUDE.search(text):
        return
    source=r"((?:my |the )?(?:(?:last|latest|previous) (?:saved )?research|saved research|research #\d+)(?: (?:on|about|for) [\w -]{1,150}| #\d+)?)"
    create=re.fullmatch(_PREFIX+r"(?:make|prepare|give|create|write|build|draft)(?: me)? ("+
                        _OUTPUTS+r") (?:from|using|based on) "+source,text,re.I)
    if create:
        outputs,selector=create.groups()
    else:
        convert=re.fullmatch(_PREFIX+r"(?:turn|put|save|convert|export|make) "+source+
                             r" (?:into|to|in|as) ("+_OUTPUTS+r")",text,re.I)
        if not convert:
            return
        selector,outputs=convert.groups()
    selector=re.sub(r"^the ","",selector,flags=re.I)
    return Sequence((("library_research",selector),*(("save_digest",fmt) for fmt in formats(outputs))))


def follow(text,ref):
    """Build an export using an existing report, with no page navigation or inference."""
    if not ref:
        return
    text=" ".join(text.split()).rstrip(".!?")
    if EXCLUDE.search(text) or len(text)>300:
        return
    direct=re.fullmatch(_PREFIX+r"(?:turn|put|save|convert|export|make) ("+_REFERENCE+
                        r") (?:into|to|in|as) ("+_OUTPUTS+r")"+_FOCUS,text,re.I)
    if direct:
        reference,requested,topic=direct.groups()
    else:
        reverse=re.fullmatch(_PREFIX+r"(?:make|prepare|give|create|write|build|draft)(?: me)? ("+
                             _OUTPUTS+r")"+_FOCUS+r" (?:from|using|based on|for) ("+_REFERENCE+r")",text,re.I)
        if not reverse:
            return
        requested,topic,reference=reverse.groups()
    if topic and (FORMAT.search(topic) or re.search(r"\b(?:and|desktop|computer|drive|folder|windows)\b",topic,re.I)):
        return
    number=re.search(r"\b(first|second|third|last|\d+)",reference,re.I)
    steps=[]
    if not number and not topic and reference.casefold() in ("that","this","it"):
        from backend import embedded_browser
        try:
            topic=getattr(embedded_browser.saved_report(ref),"last_focus","")
        except ValueError:
            pass  # The save step reports expiry without reading the current tab.
    if number or topic:
        index=number[1].lower() if number else ""
        steps.append(("source_extract",(index,topic or "")))
    steps.extend(("save_digest",fmt) for fmt in formats(requested))
    return Sequence(tuple(steps),report_ref=ref)


def follow_ref(ref,question):
    """Keep a question scoped to this reply without mutating another turn's report."""
    from backend import embedded_browser as browser
    match=re.search(r"\b(?:about|containing|on) (.+)$",question,re.I)
    try:
        previous=browser.saved_report(ref)
    except ValueError:
        return ""
    topic=match[1].strip(" .!?") if match and len(match[1])<=120 else ""
    if topic==getattr(previous,"last_focus",""):
        return ref
    result=browser.BrowserReport(str(previous),previous.topic,previous.items,previous.summary,
                                 previous.issues,previous.retrieved,previous.pages)
    if hasattr(previous,"document_id"):
        result.document_id=previous.document_id
    result.last_focus=topic
    return browser.remember(result,derived_from=ref)


def extract(report,index,topic,stop):
    """Keep the original retrieval time and only the requested evidence."""
    from backend import embedded_browser as browser
    from backend.research_sources import Source
    from backend.browser_choice import spoken_number
    selected=range(len(report.items))
    if index:
        n=len(report.items) if index=="last" else spoken_number(index)
        if not n or n>len(report.items):
            raise ValueError(f"I have {len(report.items)} sources. Choose a listed source number.")
        selected=[n-1]
    items=[]
    pages=[]
    passages=[]
    for i in selected:
        stop()
        item=report.items[i]
        page=report.pages[i] if i<len(report.pages) else item.excerpt
        excerpt=item.excerpt
        if topic:
            focused=page_digest.summarize((item.url,item.title,page),topic)
            excerpt=focused.summary if focused else page_digest.relevant(page,topic,contiguous=True)
        if not excerpt:
            continue
        items.append(Source(item.title,item.url,excerpt,item.origin))
        pages.append(page)
        passages.append(f"[{len(items)}] {item.title}\n{excerpt}")
    if not items:
        raise ValueError("I couldn't find matching text in those sources. Nothing saved.")
    title=topic or items[0].title
    summary="\n\n".join(passages)
    limit="Excerpts from the earlier capture. The live pages have not been rechecked."
    links="\n".join(f"[{i}] {item.url}" for i,item in enumerate(items,1))
    result=browser.BrowserReport(f"{title}\n{summary}\n\n{links}\n{limit}",title,items,summary,
                                 [limit],report.retrieved,pages)
    if hasattr(report,"document_id"):
        result.document_id=report.document_id
    return result
