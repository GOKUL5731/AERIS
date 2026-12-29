"""Verified, local lookups in the download that produced a saved PDF report."""
import hashlib
import re
import subprocess

from backend import live_watch
from backend.learned_documents import words


def receipt(name,rule="pdf"):
    with live_watch.store() as db:
        return db.execute("""SELECT s.entry,s.digest FROM pdf_sources s
          JOIN watch_reports r USING(rule,version,entry)
          JOIN automation_events e USING(rule,version,entry)
          WHERE s.rule=? AND e.status='done' AND r.name=?""",(rule,name)).fetchone()


_CONCEPTS = (
    {"deadline","deadlines","due","காலக்கெடு"},
    {"decision","decisions","decided","agreed","முடிவு"},
    {"cost","costs","price","pricing","fee","fees","கட்டணம்"},
    {"location","venue","இடம்"},
    {"result","results","outcome","outcomes","findings"},
    {"risk","risks","blocker","blockers"},
)


def search(doc,query,stop,label="Page"):
    chunks=[]
    terms=words(query)-{"was","were","has","have","had","pdf","file","original","report","page"}
    numbers={term for term in terms if term.isdecimal()}
    concepts=[group for group in _CONCEPTS if group & terms]
    for line in doc["text"].splitlines():
        stop()
        m=re.fullmatch(r"\[Page (\d+)\] (.+)",line)
        if not m:
            continue
        number=int(m[1])
        text=m[2]
        for i in range(0,len(text),480):
            excerpt=text[i:i+580]
            tokens=words(excerpt)
            if not numbers.issubset(tokens):
                continue
            score=2*len(terms & tokens) + sum(bool(group & tokens) and not bool(group & tokens & terms)
                                               for group in concepts)
            if score:
                chunks.append((score,number,excerpt))
    if not chunks:
        return False,f"I found no matching passage in the {label.lower()}s I could read."
    chunks.sort(key=lambda row:-row[0])
    best=chunks[0][0]
    candidates=[row for row in chunks[:9] if row[0]==best]
    def cite(row):
        _,page,body=row
        return f"[{label} {page}] {body}"
    if len(candidates)>1 and len(terms)>1:
        from backend.report_chat import select_evidence
        parts={i:row[2] for i,row in enumerate(candidates,1)}
        choice=select_evidence(parts,query,stop)
        if choice:
            number,quote=choice
            row=candidates[number-1]
            return True,f"{label} {row[1]} · “{quote}”\n\nContext\n{cite(row)}"
    return True,"Matching passages\n"+"\n\n".join(map(cite,candidates[:3]))


def office_answer(rule,name,query,stop):
    kind={"word":"Word","powerpoint":"PowerPoint"}[rule]
    record=receipt(name,rule)
    if not record:
        return False,f"This summary has no verified link to the original {kind} file. I can still search the saved summary."
    entry,digest=record
    return office_source(rule,entry,digest,query,stop)


def office_source(rule,entry,digest,query,stop,*,path=None):
    kind,label={"word":("Word","Paragraph"),"powerpoint":("PowerPoint","Slide"),"text":("text","Line")}[rule]
    match=re.search(r"\b(slide|paragraph|line|page)\s+(\d{1,6})\b",query,re.I)
    if match and match[1].casefold()!=label.casefold():
        return False,f"Choose a {label.lower()} number for this {kind} file."
    stop()
    try:
        if path is None:
            path=live_watch.candidates(rule,None).get(entry)
        if not path:
            return False,f"I couldn't find the original unchanged {kind} file in Downloads. The summary is still available."
        if rule=="text":
            from backend.named_documents import text_extract
            doc=text_extract(path,stop)
            if doc["digest"]!=digest:
                raise ValueError("Source changed")
        else:
            doc=live_watch.office_extract(path,digest)
        stop()
        if match:
            number=int(match[2])
            prefix=f"[Page {number}] "
            part=next((line for line in doc["text"].splitlines() if line.startswith(prefix)),None)
            if not part:
                return False,f"No readable text at {label.lower()} {number}. Check the original file."
            doc["text"]=part
            query=(query[:match.start()]+" "+query[match.end():]).strip()
        if match and re.fullmatch(r"(?:(?:show|read|open)(?: me)?|what(?:'s| is) (?:on|in)|what does\s+say)?",query,re.I):
            output=f"[{label} {number}] "+part[len(prefix):][:4500]
            if len(part)-len(prefix)>4500:
                output+="\nPreview shortened. Ask about a specific term."
            ok=True
        else:
            ok,output=search(doc,query,stop,label)
        stop()
        if (live_watch.entry_id(path)!=entry or
                hashlib.sha256(live_watch.document_bytes(path)).hexdigest()!=digest):
            raise ValueError("Source changed")
        return ok,f"Original {kind} · {path.name}\n{output}"
    except (OSError,ValueError,subprocess.SubprocessError):
        return False,f"I couldn't verify or read the original {kind} file. The summary is still available."


def answer(name,query,stop):
    record=receipt(name)
    if not record:
        return False,"This summary has no verified link to the original PDF. I can still search the saved summary."
    entry,digest=record
    return pdf_source(entry,digest,query,stop)


def pdf_source(entry,digest,query,stop,*,path=None):
    if re.search(r"\b(?:line|paragraph|slide)\s+\d+\b",query,re.I):
        return False,"Choose a page number for this PDF."
    page_match=re.search(r"\bpage\s+(\d{1,6})\b",query,re.I)
    page=int(page_match[1]) if page_match else None
    stop()
    try:
        if path is None:
            path=live_watch.candidates("pdf",None).get(entry)
        if path is None:
            return False,"I couldn't find the original unchanged PDF in Downloads. The saved summary is still available."
        doc=live_watch.extract(path,digest=digest,page=page)
    except (OSError,ValueError,subprocess.SubprocessError):
        return False,"I couldn't verify or read the original PDF. The saved summary is still available."
    stop()
    if doc.get("out_of_range"):
        return False,f"This PDF has {doc['pages']} pages. Choose a page from 1 to {doc['pages']}."
    if not doc["text"]:
        return False,"I couldn't recover text from the requested pages."
    notes=[]
    if page is None and doc["sampled"]<doc["pages"]:
        notes.append(f"Sampled {doc['sampled']} of {doc['pages']} pages. Ask for a page number to read it directly.")
    if doc["empty"]:
        notes.append("No text on pages "+", ".join(map(str,doc["empty"]))+".")
    if doc["clipped"]:
        notes.append("Some long pages were shortened.")
    if doc["ocr"]:
        notes.append("Windows OCR was used. Check names and figures in the original.")
    if page and re.fullmatch(r"(?:(?:show|read|open)(?: me)? |what(?:'s| is) on |what does )?page \d+(?: say)?",query,re.I):
        ok,result=True,doc["text"][:4500]
        if len(doc["text"])>4500:
            notes.append("Page preview shortened. Ask about a specific term on this page.")
    else:
        topic=query if not page else query[:page_match.start()]+" "+query[page_match.end():]
        ok,result=search(doc,topic,stop)
    stop()
    try:
        if (live_watch.entry_id(path)!=entry or
                hashlib.sha256(live_watch.document_bytes(path)).hexdigest()!=digest):
            raise ValueError()
    except (ValueError,OSError):
        return False,"The source PDF changed during the lookup. I discarded the answer."
    return ok,"\n".join([f"Original PDF · {path.name}",result,*notes])
