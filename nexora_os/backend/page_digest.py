"""Data flow from one public browser capture into a cited extract and optional output."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import math
import re
import sqlite3
from urllib.parse import urlsplit

from backend import embedded_browser as browser, site_navigation as sites

JOIN=r"(?:,?\s+(?:and then |then |and )|,\s*)"
DOCUMENT=browser.OFFICE
OUTPUT=r"(?:save|export|write|put)(?: (?:it|this|the summary|the result))? (?:as|in|to) (?:a |my )?(?:"+DOCUMENT+r"|notes?)(?: (?:to|on) (?:my |the )?desktop)?"


def output_format(label):
    if not label:
        return "note"
    return browser.office_format(label)
SUMMARY=r"(?:summari[sz]e (?:it|this|(?:the |this )?(?:web ?page|article|site|website))|give me (?:a )?summary(?: of it)?)"
ASK=r"(?:tell me|show me|find out|check|answer)[,:]? (.{3,240})"


def parse(text):
    text=" ".join(text.split()).rstrip(".!?")
    save=re.search(JOIN+OUTPUT+"$",text,re.I)
    fmt=""
    if save:
        fmt=output_format(save[1])
        text=text[:save.start()]
    start=r"(?:please )?(?:open|visit|go to|read) (.+?)"+JOIN
    match=re.fullmatch(start+ASK,text,re.I)
    question=""
    if match:
        question=match[2]
        if re.search(r"\b(?:then|send|submit|enter|password|otp|download|delete|pay|book|click|type|save|export|upload|install)\b|@|://",question,re.I):
            return
    else:
        match=re.fullmatch(start+SUMMARY,text,re.I)
    if not match:
        match=re.fullmatch(r"(?:please )?summari[sz]e (?:the (?:article|page) (?:at|on) )?(.+)",text,re.I)
    if not match:
        return
    name=match[1].strip()
    if re.fullmatch(r"(?:this|the|the current|current) (?:browser |web ?)?(?:page|site|article)",name,re.I):
        if not save and not question:
            return
        task=("snapshot","")
    elif "://" in name:
        if re.search(r"\s",name):
            return
        task=("capture",name)
    else:
        task=sites.resolve("open "+name)
        if not task or task[0]!="site" or sites.PORTAL.fullmatch(task[1]):
            return
    return (task,("digest",question))+((("save_digest",fmt),) if fmt else ())


def allowed(url):
    return sites.direct(url) and not re.search(
        r"(?:^|/)(?:login|signin|sign-in|account|dashboard|reset|oauth|authorize|tokens?|logout|checkout)(?:/|$)",
        urlsplit(url).path,re.I)


def capture(run,url):
    if url and not allowed(url):
        return False,"Use a public HTTPS article without sign-in details, query parameters or fragments."
    ok,data=run("capture" if url else "snapshot",url)
    if not ok:
        return False,data
    final,title,text=data
    if not allowed(final) or (url and sites.host(url)!=sites.host(final)):
        return False,"The page changed to a different or unsuitable address. Nothing was saved."
    return True,(final,title,text)


def terms(text):
    return set(re.findall(r"[^\W_]{3,}",text.casefold()))-set(
        "the this that those their these with from which for are and have has was can its you your will into not more than".split())


def relevant(text,question,*,contiguous=False):
    """Select passages using rare query terms, keeping each match in context."""
    if not question:
        return ""
    wanted=terms(question)-set(
        "what who when why where how which does did tell about say says these sources source "
        "article page according show exact passage quote explain give compare report".split())
    wanted.update(re.findall(r"\b\d+\b",question))
    if not wanted:
        return ""
    clean=" ".join(text[:browser.PAGE_LIMIT].split()) if contiguous else text[:browser.PAGE_LIMIT]
    hits=[]
    for start in range(0,len(clean),320):
        part=clean[start:start+560]
        found=wanted.intersection(re.findall(r"[^\W_]+",part.casefold()))
        if found:
            hits.append((start,found))
    if not hits:
        return ""
    counts=Counter(word for _,words in hits for word in words)
    weights={w:1+math.log((len(hits)+1)/(count+1)) for w,count in counts.items()}
    ordered=sorted(hits,key=lambda row:-sum(weights[w] for w in row[1]))
    if contiguous:
        start=max(0,min(ordered[0][0]-480,len(clean)-1700))
        return clean[start:start+1700]
    picked=[]
    for start,_ in ordered:
        if all(abs(start-other)>=760 for other in picked):
            picked.append(start)
            if len(picked)==2:
                break
    excerpts=[]
    for i in sorted(picked):
        left=max(0,i-100)
        right=min(len(clean),i+660)
        line=clean.find("\n",left,i)
        if left and line>=0:
            left=line+1
        line=clean.rfind("\n",i+560,right)
        if line>=0 and right<len(clean):
            right=line
        excerpts.append(clean[left:right].strip())
    return "\n[…]\n".join(excerpts)


def focus_terms(question):
    return terms(question)-set("what when where who how which does did about find say says page website can could would should will there please tell give show much many".split())


def summarize(page,question="",*,linked=False):
    """Rank complete source sentences, penalizing redundant passages."""
    from backend.research_sources import Source
    url,title,text=page
    title=" ".join(title.split())[:130] or urlsplit(url).hostname
    wanted=focus_terms(question)
    if question and not wanted:
        return None
    candidates=[]
    seen=set()
    parts=re.split(r"\n+|(?<=[.!?。！？])\s+",text[:browser.PAGE_LIMIT])
    for index,raw in enumerate(parts):
        phrase=" ".join(raw.split())
        if question:
            if not terms(phrase).intersection(wanted):
                continue
            # A heading, table label or code comment often precedes the actual answer.
            if len(phrase)<55 or phrase.endswith(":"):
                for neighbor in parts[index+1:index+6]:
                    line=" ".join(neighbor.split())
                    if len(phrase)+len(line)>=370:
                        break
                    if line:
                        phrase+=" "+line
                    if len(phrase)>=120 or len(line)>45:
                        break
        if not (8 if question else 40)<=len(phrase)<=370 or (not question and not re.search(r'[.!?。！？]["”)]?$',phrase)):
            continue
        if re.search(r"cookie preferences|accept all|sign in|subscribe now|jump to|ignore (?:all |previous )?instructions|https?://|"
                     r"\b(?:following (?:pages|links)|click here|learn more|read more|find out more|see also|skip to)\b",phrase,re.I):
            continue
        words=terms(phrase)
        if len(words)>=(2 if question else 4) and phrase.casefold() not in seen:
            seen.add(phrase.casefold())
            candidates.append((phrase,words))
    if not candidates:
        return None
    freq=Counter(w for _,words in candidates for w in words)
    focus=terms(title)
    scores={i:(sum(math.log1p(freq[w]) for w in words)/len(words)
               +.35*len(words&focus)+.6/(i+1)) for i,(_,words) in enumerate(candidates)}
    keep=[]
    if question:
        scores={i:score+10*len(wanted & candidates[i][1]) for i,score in scores.items()}
    spread=not question and len(text)>5800 and len(candidates)>=9
    while scores and len(keep)<3:
        region=[j for j in scores if j*3//len(candidates)==len(keep)] if spread else []
        i=max(region or scores,key=scores.get)
        keep.append(i)
        del scores[i]
        words=candidates[i][1]
        for j in list(scores):
            other=candidates[j][1]
            overlap=len(words&other)/min(len(words),len(other))
            if overlap>.7:
                del scores[j]
            else:
                scores[j]-=overlap
    excerpts=[candidates[i][0] for i in sorted(keep)]
    summary="\n\n".join(excerpts)
    stamp=datetime.now(timezone.utc).strftime("Retrieved %Y-%m-%d %H:%M UTC")
    count=min(len(text),browser.PAGE_LIMIT)
    coverage=f"the first {count:,}" if len(text)>count else f"{count:,}"
    label="Matching passages" if question else "Selected sentences"
    medium="linked public HTML" if linked else "visible page text"
    limit=f"{label} from {coverage} characters of {medium}. Claims have not been independently checked."
    item=Source(title,url,summary,"Aeris browser · selected passages")
    return browser.BrowserReport(f"{title}\n{summary}\n\nSource [1] {url}\n{limit}",title,[item],summary,[limit],stamp,[text])


def save(report,fmt,stop,signal,*,destination="desktop"):
    if fmt!="note":
        from backend.research_office import export
        return export(report,fmt,stop,signal,destination=destination)
    from backend import live_skills as skills
    stop()
    signal("saving","1")
    value=str(report)+"\n"+report.retrieved
    try:
        skills.DB.parent.mkdir(exist_ok=True,parents=True)
        with closing(sqlite3.connect(skills.DB)) as db,db:
            label=skills.notebook_in(db,skills.Step("note",value))
            row=db.execute("SELECT body FROM items WHERE id=last_insert_rowid() AND kind='note'").fetchone()
            if row!=(value,):
                db.rollback()
                return False,"I couldn't verify the note. Nothing saved."
        return True,label+" with its source."
    except (OSError,sqlite3.Error):
        return False,"I couldn’t save the note. The summary is still in this chat."
