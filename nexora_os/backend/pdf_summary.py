"""Bounded, page-attributed extracts for automatic PDF reports."""
from collections import Counter
from dataclasses import dataclass
import re
import textwrap


SIGNALS = (
    ("Deadlines and dates", re.compile(
        r"\b(?:deadlines?|due (?:date|on|by)|no later than|by (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
        r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b|கடைசி தேதி|காலக்கெடு",re.I)),
    ("Decisions", re.compile(r"\b(?:decisions?|decided|approved|rejected|agreed|confirmed|cancelled|resolved)\b|முடிவு|ஒப்புதல்",re.I)),
    ("Actions and risks", re.compile(r"\b(?:action items?|next steps?|must|assigned|responsible|blocker|risks?|overdue)\b|செய்ய வேண்டும்|அபாயம்",re.I)),
    ("Results", re.compile(r"\b(?:conclusions?|findings?|results?|increased|decreased|reduced|achieved|total)\b|\d%|முடிவுகள்",re.I)),
)


@dataclass(frozen=True)
class Passage:
    page:int
    body:str
    category:str

    def quote(self):
        return f"[Page {self.page}] {self.body}"


def diverse(ranked):
    """Give each sentence template a turn before repeating numbered variants."""
    seen=set()
    later=[]
    for item in ranked:
        template=re.sub(r"\d+", "#", item.body.casefold())
        if template in seen:
            later.append(item)
        else:
            seen.add(template)
            yield item
    yield from later


def shortlist(text,stop):
    # Split before adding the page prefix. Never interpret a second page
    # marker embedded in the PDF as a source location.
    counts=Counter()
    records={}
    for line in text.splitlines():
        stop()
        match=re.fullmatch(r"\[Page (\d+)\] (.+)",line)
        if not match:
            continue
        page=int(match[1])
        local={}
        for sentence in re.split(r"(?<=[.!?।])\s+",match[2]):
            if not sentence:
                continue
            for body in ([sentence] if len(sentence)<=420 else textwrap.wrap(sentence,420,break_on_hyphens=False)):
                key=body.casefold()
                if key in records or key in local:
                    counts[key]+=1
                else:
                    local[key]=Passage(page,body,next((tag for tag,rx in SIGNALS if rx.search(body)),""))
        # Bound retained text even when pages contain thousands of short fragments.
        if len(local)>120:
            prioritized=sorted(local,key=lambda k:(bool(local[k].category),len(k)),reverse=True)
            keep=set(prioritized[:120])
            local={k:v for k,v in local.items() if k in keep}
        counts.update(local.keys())
        records.update(local)
    if not records:
        raise ValueError("No extractable text")
    candidates=list(records.values())
    if len(candidates)<=5:
        return candidates
    def score(item):
        return (bool(item.category),counts[item.body.casefold()]==1,
                bool(re.search(r"\d",item.body)),min(220,len(item.body)))
    # Reserve space for distinct evidence types and pages before filling
    # the remaining model context. Keep page order in the final prompt.
    ranked=list(diverse(sorted(candidates,key=score,reverse=True)))
    picked=set()
    seen=set()
    budget=6000
    def add(item):
        nonlocal budget
        if item in picked or len(picked)>=60:
            return
        cost=len(item.quote())+6
        if cost<=budget:
            picked.add(item)
            seen.add(item.page)
            budget-=cost
    for tag,_ in SIGNALS:
        for item in [r for r in ranked if r.category==tag][:2]:
            add(item)
    for item in ranked:
        if item.page not in seen:
            add(item)
    for item in ranked:
        add(item)
    return [item for item in candidates if item in picked]


def render(doc,stop,choose):
    items=shortlist(doc["text"],stop)
    stop()
    chosen=list(range(len(items)))
    if len(items)>5:
        prompt="\n".join(f"{i}. {item.quote()}" for i,item in enumerate(items,1))
        indexes=choose(prompt)
        if (isinstance(indexes,list) and len(indexes)==5 and
                all(type(i) is int and 1<=i<=len(items) for i in indexes) and len(set(indexes))==5):
            preferred=[items[i-1] for i in indexes]
            ranked=preferred+[s for s in items if s not in preferred]
        else:
            def rank(s):
                return bool(s.category),bool(re.search(r"\d",s.body)),min(len(s.body),220)
            ranked=sorted(items,key=rank,reverse=True)
        selected=set(list(diverse(ranked))[:5])
        chosen=[i for i,s in enumerate(items) if s in selected]
    stop()
    lines=["Key excerpts",*("- "+items[i].quote() for i in chosen)]
    # A poor model selection must not hide all explicit deadlines or decisions.
    for tag,_ in SIGNALS:
        extra=[s for i,s in enumerate(items) if i not in chosen and s.category==tag]
        if extra:
            lines.extend(["",tag,*("- "+s.quote() for s in extra[:2])])
    return "\n".join(lines)
