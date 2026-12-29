"""Compile and test missing read-only routes from typed slots. No generated Python runs."""
from contextlib import closing
from dataclasses import dataclass
from difflib import SequenceMatcher
import hashlib
import re
import sqlite3
from threading import Lock

from backend import dated_documents as dates, live_learning, live_skills

# Only semantic slot layouts are retained, never a sentence, date, filename or file body.
_session = {}
_lock = Lock()
_LIMIT = 96
_VERBS = {"summarize":"summary","summarise":"summary","summary":"summary","recap":"summary",
          "summaries":"summary","summarizing":"summary","summarising":"summary",
          "locate":"find","find":"find","show":"find","list":"find"}
_FILLER = set("a an the this that these those all my our me i we it for of from in on to by and give get please can could would you want need like provide short brief quick go through using automation pull up read out then do with was were just back about into".split())
_DOCS = {"pdf","docx","pptx","txt","md"}
_SOURCES = {"saved":"modified","edited":"modified","modified":"modified","updated":"modified",
            "created":"created","downloaded":"downloaded"}


@dataclass(frozen=True)
class Rule:
    key: str
    # Opcode followed by the positions of type, date, and optional origin.
    code: tuple
    query: tuple
    reused: bool


def slots(text):
    text = dates.normalize(text)
    matches = list(re.finditer(dates.DATES,text))
    if len(matches)!=1 or len(text)>240:
        return
    m = matches[0]
    text = text[:m.start()]+" @ "+text[m.end():]
    if text.count("@")!=1 or not re.fullmatch(r"[a-z@ ,]+",text):
        return
    layout, values = [], []
    for token in text.replace(","," ").split():
        if token=="@":
            slot,value="date",m[1]
        elif token in _SOURCES:
            slot,value="origin",_SOURCES[token]
        elif token in ("file","files","document","documents") or token in _FILLER:
            continue
        elif token in _VERBS:
            slot,value="action",_VERBS[token]
        elif token.startswith("s") and len(token)>=7 and max(
                SequenceMatcher(None,token,t).ratio() for t in ("summarize","summarise","summary"))>=.84:
            slot,value="action","summary"
        else:
            label=token.removesuffix("s")
            value=dates.FORMATS.get(label,label)
            if value not in _DOCS:
                return
            slot="format"
        if slot in layout:
            return
        layout.append(slot)
        values.append(value)
    if not {"format","date","action"}.issubset(layout):
        return
    return layout,values


def execute(code, values):
    op,action,fmt,day,origin=code
    if op not in ("summary","find") or values[action]!=op or values[fmt] not in _DOCS:
        raise ValueError("Invalid repair")
    return op,[],values[fmt],dates.period(values[day],values[origin] if origin>=0 else "created or modified")


def compile_rule(layout, values):
    action=layout.index("action")
    code=(values[action],action,layout.index("format"),layout.index("date"),
          layout.index("origin") if "origin" in layout else -1)
    # Verify generated instructions against independent fixtures before first use.
    for ext,day in (("pdf","yesterday"),("docx","today"),("pptx","last week")):
        sample={"action":code[0],"date":day,"format":ext,"origin":"modified"}
        canonical=("summarize" if code[0]=="summary" else "find")+" "+ext
        if code[-1]>=0:
            canonical+=" modified"
        if execute(code,[sample[k] for k in layout])!=dates.parse(canonical+" "+day):
            return
    return code


def disk(key=None, code=None, *, clear=False):
    import json
    with closing(sqlite3.connect(live_skills.DB,timeout=.15)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS route_repairs (key TEXT PRIMARY KEY, program TEXT NOT NULL)")
        if clear:
            db.execute("DELETE FROM route_repairs")
        elif code:
            db.execute("INSERT OR REPLACE INTO route_repairs VALUES (?,?)",(key,json.dumps(code)))
            db.execute("DELETE FROM route_repairs WHERE rowid NOT IN (SELECT rowid FROM route_repairs ORDER BY rowid DESC LIMIT ?)",(_LIMIT,))
        elif key:
            row=db.execute("SELECT program FROM route_repairs WHERE key=?",(key,)).fetchone()
            if row:
                return tuple(json.loads(row[0]))


def repair(command):
    parsed=slots(command)
    if not parsed:
        return
    layout,values=parsed
    op=values[layout.index("action")]
    key=hashlib.sha256(("v1:"+op+":"+",".join(layout)).encode()).hexdigest()
    with _lock:
        code=_session.get((live_skills.DB,key))
    if not code:
        try:
            if live_learning.setting():
                code=disk(key)
        except (OSError,sqlite3.Error,ValueError,TypeError,RecursionError):
            code=None
    # A saved program cannot change the operation, substitute a date or reorder the roles.
    expected=(op,layout.index("action"),layout.index("format"),layout.index("date"),
              layout.index("origin") if "origin" in layout else -1)
    reused=code==expected and all(type(v)==int for v in code[1:])
    if not reused:
        code=compile_rule(layout,values)
    if code:
        try:
            return Rule(key,code,execute(code,values),reused)
        except ValueError:
            return


def record(rule,result):
    if not rule or not result.get("document_summary") or result.get("verified") is not True:
        return
    with _lock:
        if len(_session)>=_LIMIT:
            _session.pop(next(iter(_session)))
        _session[live_skills.DB,rule.key]=rule.code
    result["route_repair"]="reused" if rule.reused else "verified"
    try:
        if live_learning.setting():
            disk(rule.key,rule.code)
    except (OSError,sqlite3.Error):
        pass
