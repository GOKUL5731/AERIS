"""Compare locally verified source documents associated with two completed reports."""
from difflib import SequenceMatcher
import hashlib
import re
import subprocess

from backend import live_watch, pdf_questions
from backend.learned_documents import words

LABEL={"pdf":"Page","word":"Paragraph","powerpoint":"Slide"}
REQUEST=re.compile(
    r"(?:compare|what changed (?:between|in)|show (?:the )?differences between) "
    r"(?:(?:my|the) )?(?:last |latest |most recent )(?:two |2 )(?:original )?"
    r"(pdfs?|word|powerpoint)(?: files| documents| presentations| decks| downloads)?"
    r"(?: (?:for|about|regarding) (.{1,120}))?",re.I)
FOLLOW=re.compile(r"(?:compare (?:the |these )?originals|compare (?:the |these )?original (?:files|documents)|"
                  r"what changed (?:in|between) (?:the |these )?originals)(?: (?:for|about|regarding) (.{1,120}))?",re.I)


def sections(doc):
    return [(int(m[1]),m[2]) for line in doc["text"].splitlines()
            if (m:=re.fullmatch(r"\[Page (\d+)\] (.+)",line))]


def focus(text,other):
    """Show the first changed span even if the rest of a long page is identical."""
    if len(text)<=440:
        return text
    offset=next((i for i,(x,y) in enumerate(zip(text,other)) if x!=y),min(len(text),len(other)))
    start=max(0,min(offset-120,len(text)-430))
    return ("…" if start else "")+text[start:start+430]+("…" if start+430<len(text) else "")


def changes(old,new,label,topic,stop,order=("Earlier","Later")):
    before,after=sections(old),sections(new)
    first,second=label if isinstance(label,tuple) else (label,label)
    if (not before and not old.get("plain")) or (not after and not new.get("plain")):
        return False,"I couldn't extract text from both files."
    matcher=SequenceMatcher(None,[s for _,s in before],[s for _,s in after],autojunk=False)
    removed,added={},{}
    operations=matcher.get_opcodes()
    for op,a,b,c,d in operations:
        stop()
        if op=="delete":
            for n,s in before[a:b]:
                removed.setdefault(s,[]).append(n)
        elif op=="insert":
            for n,s in after[c:d]:
                added.setdefault(s,[]).append(n)
    moved={s for s in removed.keys() & added.keys() if len(removed[s])==len(added[s])==1}
    terms=words(topic)
    results=[]
    for op,a,b,c,d in operations:
        if op=="equal":
            continue
        stop()
        for j in range(max(b-a,d-c)):
            i,x=before[a+j] if a+j<b else (None,"")
            k,y=after[c+j] if c+j<d else (None,"")
            if terms and not terms.intersection(words(x+" "+y)):
                continue
            if op=="delete" and x in moved:
                continue
            if op=="insert" and y in moved:
                results.append(f"Moved · {first} {removed[y][0]} → {second} {k}\n{focus(y,'')}")
            elif x and y:
                results.append(f"{order[0]} [{first} {i}] {focus(x,y)}\n{order[1]} [{second} {k}] {focus(y,x)}")
            elif x:
                results.append(f"Removed [{first} {i}] {focus(x,'')}")
            else:
                results.append(f"Added [{second} {k}] {focus(y,'')}")
    if not results:
        return True,"No matching text changes found." if terms else "The extracted text matches in reading order."
    shown=[]
    budget=5000
    for item in results:
        if len(item)>budget:
            break
        shown.append(item)
        budget-=len(item)+2
    return True,f"Showing {len(shown)} of {len(results)} text changes.\n\n"+"\n\n".join(shown)


def compare(rows,topic,stop):
    rule=rows[0][0]
    if rule not in LABEL or len(rows)<2:
        return False,"I need two completed summaries of the same document type. Both original downloads must still be available."
    files=[]
    docs=[]
    try:
        paths=live_watch.candidates(rule,None)
        for row in reversed(rows[:2]):
            stop()
            record=pdf_questions.receipt(row[2],rule)
            if not record or record[0] not in paths:
                return False,"I couldn't locate both verified originals in Downloads. You can still compare their saved summaries."
            entry,digest=record
            path=paths[entry]
            files.append((path,entry,digest))
            doc=(live_watch.extract(path,digest=digest) if rule=="pdf" else live_watch.office_extract(path,digest))
            docs.append(doc)
        ok,result=changes(*docs,LABEL[rule],topic,stop)
        for path,entry,digest in files:
            stop()
            if live_watch.entry_id(path)!=entry or hashlib.sha256(live_watch.document_bytes(path)).hexdigest()!=digest:
                raise ValueError("Document changed")
    except (ValueError,OSError,subprocess.SubprocessError):
        return False,"I couldn't verify both original files. I discarded the comparison."
    limits="Compared extracted text in summary completion order. Formatting and images are excluded."
    if rule=="pdf":
        if any(d["sampled"]<d["pages"] or d["empty"] or d["clipped"] for d in docs):
            limits+=" Partial PDF coverage. Some pages or text were omitted."
        if any(d["ocr"] for d in docs):
            limits+=" OCR was used. Check names and figures in the originals."
    elif rule=="powerpoint":
        limits+=" Hidden slides and speaker notes are excluded."
    return ok,f"Earlier · {files[0][0].name}\nLater · {files[1][0].name}\n{limits}\n\n{result}"


class Comparison(str):
    """Only a completed readback can create a verified comparison."""


def selected(first,second,stop,*,topic="",expected=(),order=("Earlier","Later")):
    from backend.live_workbench import reparse
    paths=(first,second)
    docs=[]
    labels=[]
    notes=["Compared extracted text in selection order. Formatting and images are excluded."]
    try:
        for path in paths:
            if not path.is_absolute() or path.drive.startswith("\\\\") or any(reparse(p) for p in (path,*path.parents)):
                return "Choose local documents without links or redirected folders."
        if first.samefile(second):
            return "Choose two different documents to compare."
        for path in paths:
            stop()
            ext=path.suffix.lower()
            if ext not in {".pdf",".txt",".md",".docx",".pptx"}:
                return "Choose PDF, DOCX, PPTX, TXT or Markdown files."
            raw=live_watch.document_bytes(path)
            digest=hashlib.sha256(raw).hexdigest()
            if expected and expected[len(docs)] and digest!=expected[len(docs)]:
                return "A source changed since the last comparison. Compare the current files again."
            if ext==".pdf":
                doc=live_watch.extract(path,digest=digest)
                labels.append("Page")
                if doc["sampled"]<doc["pages"] or doc["empty"] or doc["clipped"]:
                    notes.append(f"Partial PDF coverage for {path.name}. Some pages or text were omitted.")
                if doc["ocr"]:
                    notes.append(f"OCR was used for {path.name}. Check names and figures.")
            elif ext in (".docx",".pptx"):
                doc=live_watch.office_extract(path,digest)
                labels.append("Paragraph" if ext==".docx" else "Slide")
                if ext==".pptx" and "Slide" not in labels[:-1]:
                    notes.append("Hidden slides and speaker notes are excluded.")
            else:
                lines=raw.decode("utf-8-sig").splitlines()
                if len(lines)>2500 or len(raw)>2_000_000:
                    return "Choose a shorter text file with up to 2,500 lines."
                doc=dict(text="\n".join(f"[Page {i}] {line}" for i,line in enumerate(lines,1)),digest=digest,plain=True)
                labels.append("Line")
            docs.append(doc)
        if labels[0]!=labels[1]:
            pairs=[]
            for doc in docs:
                aligned=[]
                for number,line in sections(doc):
                    for sentence in re.split(r"(?<=[.!?।])\s+"," ".join(line.split())):
                        if sentence:
                            aligned.append(f"[Page {number}] {sentence}")
                pairs.append(aligned)
            if all(len(parts)<=2500 for parts in pairs):
                for doc,parts in zip(docs,pairs):
                    doc["text"]="\n".join(parts)
        ok,output=changes(*docs,tuple(labels),topic,stop,order)
        if not ok:
            return output
        for path,doc in zip(paths,docs):
            stop()
            if hashlib.sha256(live_watch.document_bytes(path)).hexdigest()!=doc["digest"]:
                return "A selected document changed during comparison. I discarded the results."
        stop()
        if topic:
            notes.append(f"Filtered by keyword · {topic}.")
        result=Comparison(f"{order[0]} · {first.name}\n{order[1]} · {second.name}\n"+" ".join(notes)+"\n\n"+output)
        result.order=order
        result.sources=paths
        result.digests=tuple(doc["digest"] for doc in docs)
        return result
    except (OSError,ValueError,subprocess.SubprocessError):
        return "I couldn't verify both documents. Choose readable, unencrypted local files up to 30 MiB each."
