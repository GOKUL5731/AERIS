"""Match spoken entries against the actual headers of a verified register."""
import re
from decimal import Decimal

GROUPS = (
    ("product","item","product name","item name","description"),
    ("quantity","qty","units","count","number of units"),
    ("unit price","price","price each","rate","price per unit"),
    ("unit cost","cost per unit","cost each","cost"),
    ("hours","hours worked"),
    ("hourly rate","rate per hour"),
)
NUMBER=r"-?(?:0|[1-9]\d{0,11})(?:\.\d{1,2})?"
NAME=r"[\w][\w &'-]{0,75}"


def parse(text):
    if re.fullmatch(r"(?:calculate|work out|compute|add|figure out) (?:the )?(?:line |row |grand )?totals?(?: for (?:each|every) (?:row|item|product))?",text,re.I):
        return ("auto_total",)
    match=re.fullmatch(r"(?:add|record|enter|log|put in) (.+)",text,re.I)
    if not match:
        return
    raw=match[1]
    if re.match(r"(?:(?:a|an|another|new) )?(?:task|note|reminder|column|row|appointment|event|contact|file|alarm)\b",raw,re.I):
        return
    if re.search(r"\b(?:then|delete|send|upload|download|execute|run|launch|open|share|email)\b",raw,re.I):
        return
    compact=re.fullmatch(rf"({NUMBER}) (?:units? of )?({NAME}?) (?:at|for) (?:₹|rs\.? ?|\$)?({NUMBER})(?: each| per unit)",raw,re.I)
    if compact:
        return ("named",compact[2],f"quantity {compact[1]} and price {compact[3]}")
    fields=re.fullmatch(rf"({NAME}?) with (.+)",raw,re.I)
    if fields:
        return ("named",fields[1],fields[2])
    if re.match(r"[\w -]{1,35}\s*[:=]",raw):
        return ("named","",raw)


def matches(columns,term):
    key=term.casefold()
    exact=[i for i,name in enumerate(columns) if name.casefold()==key]
    if exact:
        return exact
    return [i for i,name in enumerate(columns)
            if any(key in group and name.casefold() in group for group in GROUPS)]


def clean(column,raw):
    raw=raw.strip()
    if not raw or len(raw)>120 or "," in raw or not raw.isprintable():
        raise ValueError("Use one value per field.")
    if column.casefold() in {s for group in GROUPS[1:] for s in group}:
        raw=re.sub(r"^(?:₹|\$|rs\.?)\s*","",raw,flags=re.I)
        if not re.fullmatch(NUMBER,raw):
            raise ValueError("Give a number for "+column+".")
    return raw


def assign(layout,action):
    columns=layout.columns
    mapped=[""]*len(columns)
    _,subject,raw=action
    names=set(columns)
    names.update(alias for group in GROUPS for alias in group)
    labels="|".join(map(re.escape,sorted(names,key=len,reverse=True)))
    for pair in re.split(r"\s*,\s*(?:and )?|\s+and\s+(?=(?:"+labels+r")(?:[:=]|\s))",raw,flags=re.I):
        m=re.fullmatch(r"("+labels+r")(?:\s*[:=]\s*|\s+(?:(?:of|is) )?)(.+)",pair,re.I)
        found=matches(columns,m[1]) if m else []
        if len(found)!=1 or mapped[found[0]]:
            raise ValueError("I couldn't match each value to one column. Use "+", ".join(columns)+".")
        i=found[0]
        mapped[i]=clean(columns[i],m[2])
    if subject:
        available=[i for i,v in enumerate(mapped) if not v]
        named=[i for i in available if columns[i].casefold() in GROUPS[0] or
               columns[i].casefold() in {"name","title","customer","employee","student","book","service"}]
        candidates=named or available
        if len(candidates)!=1:
            raise ValueError("Which field holds the name? Use Add followed by column names and values for "+", ".join(columns)+".")
        i=candidates[0]
        mapped[i]=clean(columns[i],subject)
    return tuple(mapped)


def complete(columns,values,text):
    i=values.index("")
    answer=re.sub(r"^(?:the )?"+re.escape(columns[i])+r"(?: is|:)?\s+","",text.strip(),flags=re.I)
    if re.search(r"\b(?:then|send|delete|open|launch|add row|run|cancel|stop)\b",answer,re.I):
        raise ValueError("Give just the missing value or cancel.")
    return values[:i]+(clean(columns[i],answer),)+values[i+1:]


def total(layout):
    columns=layout.columns
    if layout.calculation:
        name,a,b=layout.calculation
        return name,a,b
    pairs=[]
    for group1,group2 in [(1,2),(1,3),(4,5)]:
        for a,col in enumerate(columns):
            for b,other in enumerate(columns):
                if col.casefold() in GROUPS[group1] and other.casefold() in GROUPS[group2]:
                    pairs.append((a,b))
    if len(pairs)!=1:
        raise ValueError("Which two columns should I multiply? Say Add a Total column multiplying one field by another.")
    if "total" in {c.casefold() for c in columns}:
        raise ValueError("A Total field already exists. Choose a new name for the calculated field.")
    return "Total",*pairs[0]


def summary(layout):
    name,a,b=layout.calculation
    if any(row[a] is None or row[b] is None for row in layout.rows):
        raise ValueError("Some rows are missing inputs. Fill those values before calculating a total.")
    amount=sum((Decimal(str(row[a]))*Decimal(str(row[b])) for row in layout.rows),Decimal(0))
    noun="entry" if len(layout.rows)==1 else "entries"
    return f"{name} across {len(layout.rows)} {noun} is {amount:,.2f}. {layout.columns[a]} × {layout.columns[b]} per entry."

