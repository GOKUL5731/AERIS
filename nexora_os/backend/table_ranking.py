"""Explainable ordering of user-selected table rows. No document text is executed."""
from dataclasses import dataclass,replace
import re

from backend.live_data import TableError


@dataclass(frozen=True)
class Ranking:
    field: str
    order: tuple
    filters: tuple = ()
    sheet: str = ""
    offset: int = 0
    why: str = ""
    op: str = "ranking"

    def fields(self):
        return [self.field,*(item[0] for item in self.order+self.filters)]


HELP = "Try “Rank model by lowest price then highest rating where battery at least 8”. Use your column headings and up to four priorities and four requirements."
OPS = {"above":">","over":">","below":"<","under":"<","at least":">=","at most":"<=","is":"=","equals":"="}


def requirements(text):
    result=[]
    for rule in text.split(" and "):
        m=re.fullmatch(r"(.+?) (at least|at most|above|over|below|under|is|equals|>=|<=|=|>|<) (.+)",rule)
        if not m or len(result)>=4:
            raise TableError(HELP)
        result.append((m[1],OPS.get(m[2],m[2]),m[3]))
    return tuple(result)


def parse(text,sheet,previous):
    if text=="compare options":
        raise TableError(HELP)
    if isinstance(previous,Ranking):
        old=replace(previous,sheet=sheet or previous.sheet,offset=0,why="")
        if text.startswith("why not "):
            return replace(old,why=text[8:],offset=previous.offset)
        if text in ("more options","show more options","next options"):
            return replace(old,offset=previous.offset+5)
        if text in ("remove filters","remove requirements"):
            return replace(old,filters=())
        if text.startswith(("prioritize ","prioritise ")):
            field=text.split(" ",1)[1]
            order=sorted(old.order,key=lambda pair:pair[0]!=field)
            if order[0][0]!=field:
                raise TableError("Choose a priority from "+", ".join(x[0] for x in old.order)+".")
            return replace(old,order=tuple(order))
        if text.startswith("what if ") and re.search(r" (?:at least|at most|above|over|below|under|is|equals|>=|<=|=|>|<) ",text):
            changes=requirements(text[8:])
            filters=tuple(f for f in old.filters if not any(
                c[0]==f[0] and c[1][0]==f[1][0] for c in changes))+changes
            if len(filters)>4:
                raise TableError(HELP)
            return replace(old,filters=filters)
    m=re.fullmatch(r"(?:rank|compare|sort) (.+?) by (.+)",text)
    if not m or (not text.startswith("rank ") and not m[2].startswith(("lowest ","highest ","least ","most "))):
        return
    order,_,limits=m[2].partition(" where ")
    priorities=[]
    for part in re.split(r",\s*(?:then )?| (?:then|and) ",order):
        p=re.fullmatch(r"(lowest|highest|least|most) (.+)",part)
        if not p or len(priorities)>=4 or any(f==p[2] for f,_ in priorities):
            raise TableError(HELP)
        priorities.append((p[2],p[1] in ("highest","most")))
    return Ranking(m[1],tuple(priorities),requirements(limits) if limits else (),sheet)


def calculate(sheet,q,stop):
    from backend.table_questions import Calculation,column,key,numeric
    label=column(sheet,q.field)
    order=[(column(sheet,name),high) for name,high in q.order]
    rules=[(column(sheet,name),op,value if op=="=" else numeric(value)) for name,op,value in q.filters]
    rows=[]
    missing=excluded=0
    target=None
    problem=""
    if q.why:
        found=[row for row in sheet.rows if key(row[label])==q.why]
        if len(found)!=1:
            return f"Found {len(found)} matching rows. Rank by a column with unique names."
        target=found[0]
    for pos,row in zip(sheet.positions,sheet.rows):
        stop()
        try:
            if not row[label]:
                missing+=1
                continue
            for i,op,value in rules:
                if not row[i]:
                    raise TableError("Missing value")
                if op=="=":
                    passes=key(row[i])==value
                else:
                    n=numeric(row[i])
                    passes={">":n>value,">=":n>=value,"<":n<value,"<=":n<=value}[op]
                if not passes:
                    if row is target:
                        problem=f"{sheet.columns[i]} is {row[i][:70]}. Required {op} {value}."
                    excluded+=1
                    break
            else:
                scores=[]
                for i,high in order:
                    n=numeric(row[i])
                    scores.append(n.copy_negate() if high else n)
                rows.append((tuple(scores),pos,row))
        except TableError:
            if row is target:
                problem=f"Missing or invalid {sheet.columns[i]}."
            missing+=1
    rows.sort(key=lambda item:item[0])
    scope=f"{sheet.name} · {len(rows)} of {len(sheet.rows)} eligible · {excluded} outside requirements · {missing} incomplete or invalid"
    priority=" then ".join(("highest " if high else "lowest ")+sheet.columns[i] for i,high in order)
    if rules:
        priority+=" where "+" and ".join(f"{sheet.columns[i]} {op} {value}" for i,op,value in rules)
    if target is not None:
        if not problem:
            scores=next(score for score,_,row in rows if row is target)
            top,_,winner=rows[0]
            if top==scores:
                problem="Tied for first." if len(rows)>1 and rows[1][0]==top else "Already the best match."
            else:
                i,high=order[next(j for j,v in enumerate(scores) if v!=top[j])]
                problem=f"{winner[label][:100]} has {'higher' if high else 'lower'} {sheet.columns[i]} ({winner[i][:70]} vs {target[i][:70]})."
        lead=f"{target[label][:100]} · {problem}"
        return Calculation(lead+"\n"+priority,lead)
    if not rows:
        return Calculation("No eligible options. "+scope+"\n"+priority,"No eligible options. "+scope)
    if q.offset>=len(rows):
        return Calculation("No more options. "+scope,"No more options.")
    ties=sum(score==rows[0][0] for score,_,_ in rows)
    lead=(f"{ties} tied for first" if ties>1 else "Best match · "+rows[0][2][label][:100])
    if ties==1 and len(rows)>1:
        first,second=rows[:2]
        j=next(i for i in range(len(order)) if first[0][i]!=second[0][i])
        idx,high=order[j]
        lead+=f" · {'higher' if high else 'lower'} {sheet.columns[idx]} than {second[2][label][:100]} ({first[2][idx]} vs {second[2][idx]})"
    lines=[lead,scope,priority]
    fields=list(dict.fromkeys([i for i,_ in order]+[i for i,_,_ in rules]))
    for n,(_,pos,row) in enumerate(rows[q.offset:q.offset+5],q.offset+1):
        detail=" · ".join(f"{sheet.columns[i]} {row[i][:70]}" for i in fields)
        lines.append(f"{n}. {row[label][:100]} · {detail} · row {pos}")
    if q.offset+5<len(rows):
        lines.append("Say “more options” for the next five.")
    return Calculation("\n".join(lines),lead+". "+scope)
