"""On-demand, read-only document specialists. Worker messages contain offsets only."""
from dataclasses import dataclass
import re
from uuid import uuid4

from .registry import AgentRegistry, AgentSpec
from ..core.event_bus import EventBus


@dataclass(frozen=True)
class Specialist:
    label: str
    aliases: tuple
    pattern: str


CATALOG = {
    "deadlines": Specialist("Deadlines", ("deadline","deadlines","due dates","due date"),
        r"\b(?:deadlines?|due(?! to\b)|no later than|before close of business|submit by|expires? on|"
        r"by (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|\d{1,2}\b))\b|கடைசி தேதி|காலக்கெடு"),
    "actions": Specialist("Action items", ("action items","actions","tasks","next steps"),
        r"\b(?:action items?|next steps?|must|needs? to|assigned to|responsible for|to[- ]do|please (?:send|review|submit|confirm))\b|செய்ய வேண்டும்"),
    "decisions": Specialist("Decisions", ("decisions","decision","approvals"),
        r"\b(?:decisions?|decided|agreed|approved|rejected|cancelled|resolved|confirmed|voted)\b|முடிவு|ஒப்புதல்"),
    "risks": Specialist("Risks", ("risks","risk","blockers","issues"),
        r"\b(?:risks?|blockers?|blocked|overdue|at stake|delays?|delayed|unresolved|dependency|dependencies)\b|அபாயம்|தாமதம்"),
    "costs": Specialist("Costs", ("costs","budget","fees","expenses","prices"),
        r"\b(?:budget|costs?|expenses?|fees?|prices?|invoices?|amount payable|USD|INR|EUR|GBP)\b|[$₹€£]\s*\d|கட்டணம்"),
    "results": Specialist("Results", ("results","findings","outcomes","conclusions"),
        r"\b(?:results?|findings?|outcomes?|conclusions?|increased|decreased|achieved|reduced|improved)\b|\d\s*%|முடிவுகள்"),
}
ALIASES = {term:key for key,spec in CATALOG.items() for term in spec.aliases}
PAGE_SIZE = 6


def topic_list(text):
    topics = re.split(r"(?:, *and |, *| and | & )", text)
    if all(topic in ALIASES for topic in topics):
        return tuple(dict.fromkeys(ALIASES[topic] for topic in topics))


def follow_topics(text):
    """Only complete, source-relative questions can select document checks."""
    text = " ".join(text.casefold().strip(" .?!").split())
    text = re.sub(r" (?:in|from) (?:this|that) (?:document|file|transcript|pdf)$", "", text)
    match = re.fullmatch(
        r"(?:what about|how about|and|any|are there any|were there any|what are|what were|"
        r"list|show me|tell me about) (?:the )?(.{2,120})", text)
    if match:
        topics = topic_list(match[1])
        if topics:
            return topics
    patterns = {
        "decisions": r"what (?:decisions? (?:was|were) made|(?:was|got) decided|did (?:they|we) (?:agree on|decide))|enna mudivu eduthanga|என்ன முடிவு எடுத்தார்கள்",
        "actions": r"what (?:do we (?:have|need) to do(?: next)?|needs to be done|should we do next)|aduthu enna seiyanum|அடுத்து என்ன செய்ய வேண்டும்",
        "costs": r"how much (?:will|does|did) (?:it|this|that) cost|evlo selavu|எவ்வளவு செலவு",
        "risks": r"(?:what|which) (?:risks|issues|blockers) (?:came up|were (?:raised|identified))",
        "results": r"what did (?:they|we) (?:find|achieve|conclude)|what was the outcome",
        "deadlines": r"when (?:is|was) (?:it|this|that) due|when do we need to submit",
    }
    for topic, pattern in patterns.items():
        if re.fullmatch(pattern, text):
            return (topic,)


def parse(text):
    normalized = " ".join(text.casefold().strip(" .?!").split())
    match = re.fullmatch(r"(?:(?:use (?:my |the )?(?:document )?agents to )?(?:extract|identify|list|pull out|find) "
                         r"(?:the )?(.{2,120}?) (?:from|in) (.+))", normalized)
    if not match:
        return
    topics = topic_list(match[1])
    if topics:
        return topics,match[2]


def passages(text, stop):
    rows=[]
    for line in text.splitlines():
        stop()
        match=re.fullmatch(r"\[Page (\d+)\] (.+)",line)
        if not match:
            continue
        for sentence in re.split(r"(?<=[.!?।])\s+",match[2]):
            if sentence.strip():
                rows.append((int(match[1]),sentence))
    return tuple(rows)


def worker_for(task, topic, rows, stop):
    """The closure receives no file handles, path, other tools or chat history."""
    pattern=re.compile(CATALOG[topic].pattern,re.I)
    def run(message):
        if (message.get("task_id")!=task or message.get("sender")!="document.planner"
                or message.get("receiver")!="document."+topic or message.get("message_type")!="task_assignment"
                or message.get("payload")!={"task":topic,"passages":len(rows)}):
            return {"ok":False}
        hits=[]
        for index,(_,text) in enumerate(rows):
            if index%64==0:
                stop()
            if pattern.search(text):
                hits.append(index)
        return dict(ok=True,task_id=task,sender=message["receiver"],receiver="document.planner",
                    message_type="evidence",payload={"indices":hits},status="complete")
    return run


def validated_indices(result,task,topic,rows,agent_id):
    if (result.get("ok") is not True or result.get("agent_id")!=agent_id or result.get("task_id")!=task
            or result.get("sender")!="document."+topic or result.get("receiver")!="document.planner"
            or result.get("message_type")!="evidence" or result.get("status")!="complete"):
        raise ValueError("Invalid worker response")
    indices=result["payload"]["indices"]
    if not isinstance(indices,list) or any(type(i) is not int for i in indices):
        raise ValueError("Invalid evidence references")
    pattern=re.compile(CATALOG[topic].pattern,re.I)
    if indices!=[i for i,(_,body) in enumerate(rows) if pattern.search(body)]:
        raise ValueError("Unverified evidence references")
    return indices


def review(doc, topics, label, stop, offset=0):
    """Schedule one worker at a time. All quotes are sliced from the original extraction."""
    if not topics or not set(topics)<=CATALOG.keys():
        raise ValueError("Unknown document specialization")
    rows=passages(doc["text"],stop)
    if not rows:
        raise ValueError("No readable passages")
    checks=[]
    sections=[]
    task=uuid4().hex
    registry=AgentRegistry(EventBus(history_limit=0))
    for topic in dict.fromkeys(topics):
        stop()
        definition=CATALOG[topic]
        spec=AgentSpec("document."+topic, "Identify "+definition.label.lower()+" in supplied passages",
                       ["evidence."+topic],["passage_match"],[],permissions=["read"],model="local-pattern-v1")
        agent_id=registry.create_agent(spec,worker=worker_for(task,topic,rows,stop))["agent_id"]
        request=dict(task_id=task,sender="document.planner",receiver=spec.name,message_type="task_assignment",
                     payload={"task":topic,"passages":len(rows)},status="pending")
        try:
            result=registry.run_agent(agent_id,request)
            indices=validated_indices(result,task,topic,rows,agent_id)
        except (KeyError,TypeError,ValueError,OSError,RuntimeError):
            checks.append(dict(topic=topic,verified=False,count=0))
            sections.append(definition.label+"\nCheck unavailable.")
            continue
        checks.append(dict(topic=topic,verified=True,count=len(indices)))
        lines=[definition.label]
        if not indices:
            lines.append("No matching wording in the text I could read.")
        for index in indices[offset:offset+PAGE_SIZE]:
            location, body = rows[index]
            match = re.search(definition.pattern,body,re.I)
            start = max(0,match.start()-125)
            excerpt = ("…" if start else "")+body[start:start+360]+("…" if len(body)>start+360 else "")
            lines.append(f"[{label} {location}] {excerpt}")
        if len(indices)>PAGE_SIZE:
            lines.append(f"Showing {offset+1}–{min(offset+PAGE_SIZE,len(indices))} of {len(indices)} matching passages.")
        sections.append("\n".join(lines))
    stop()
    notes=[]
    if doc.get("sampled",0)<doc.get("pages",0):
        notes.append(f"Sampled {doc['sampled']} of {doc['pages']} pages.")
    if doc.get("clipped") or doc.get("empty"):
        notes.append("Some pages were shortened or unreadable.")
    if doc.get("ocr"):
        notes.append("Check OCR text against the original.")
    if label in ("Paragraph","Slide"):
        notes.append("Text only. Images and speaker notes were excluded.")
    return "\n\n".join(sections+notes),checks
