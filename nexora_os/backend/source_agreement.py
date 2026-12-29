"""Local comparison of cited text. Source agreement is not proof of truth."""
from collections import defaultdict
from decimal import Decimal
import re
from urllib.parse import urlsplit

QUESTION=re.compile(
    r"(?:(?:do|did) (?:they|(?:these |the |both |all )?(?:sources|pages|articles|reports)) (?:agree|disagree|conflict)"
    r"|(?:where|how) do (?:they|(?:these |the )?(?:sources|pages|articles)) (?:agree|disagree|differ|conflict)"
    r"|(?:check|compare|cross[- ]?check) (?:these |the )?(?:sources for )?(?:agreement|discrepancies|conflicts|contradictions)"
    r"|(?:are there|show|find) (?:any )?(?:conflicts|contradictions|discrepancies)(?: between (?:these|the) sources)?)"
    r"(?: (?:on|about|regarding|for) (.{1,120}?))?[?.!]*",re.I)

# Preserve dates and qualifiers in the surrounding text. Compare one slot at a time.
MEASURE=re.compile(
    r"(?<![\w.,+\-–/])(?P<number>(?:\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.\d{1,8})?)\s*"
    r"(?P<unit>%|percent(?:age points?)?|per cent|kilomet(?:er|re)s?|km|met(?:er|re)s?|m|cm|mm|"
    r"kilograms?|kg|grams?|g|hours?|hrs?|minutes?|mins?|seconds?|secs?|days?|months?|years?|"
    r"watts?|kW|kilowatt[- ]hours?|kilowatts?|kWh|Wh|GB|MB|TB|mAh|°C|°F|"
    r"students?|participants?|people|users?|employees?|tickets?|seats?|units?|rupees?|dollars?)"
    r"(?![\w/-])")
UNITS={}
for group,factor,variants in [
    ("length",1000,"kilometer kilometers kilometre kilometres km"),("length",1,"meter meters metre metres m"),
    ("length",".01","cm"),("length",".001","mm"),("mass",1000,"kg kilogram kilograms"),
    ("mass",1,"gram grams g"),("duration",3600,"hour hours hr hrs"),
    ("duration",60,"minute minutes min mins"),("duration",1,"second seconds sec secs"),
    ("power",1000,"kW kilowatt kilowatts"),("power",1,"watt watts"),("energy",1000,"kWh"),
    ("energy",1,"Wh"),("percent",1,"% percent")]:
    for variant in variants.split():
        UNITS[variant]=(group,Decimal(factor))
for alias in ("kilowatt hour","kilowatt hours","kilowatt-hour","kilowatt-hours"):
    UNITS[alias]=UNITS["kWh"]
UNITS["per cent"]=UNITS["%"]


def signatures(sentence):
    for m in MEASURE.finditer(sentence):
        unit=m["unit"]
        group,scale=UNITS.get(unit,(unit.removesuffix("s"),1))
        value=Decimal(m["number"].replace(",",""))*scale
        frame=sentence[:m.start()]+" <"+group+"> "+sentence[m.end():]
        frame=re.sub(r"\b(?:is|was|of|at|equals|has|a|an|the)\b"," ",frame.casefold())
        frame=" ".join(frame.strip(" .!?").split())
        if len(re.findall(r"[^\W\d_]{3,}",frame))>=2:
            yield ("number",frame),value
    words=sentence.casefold().rstrip(".!?")
    if re.search(r"\b(?:is|are|was|were|can|cannot|will|does|do|did|has|have|must|should)\b",words):
        words=words.replace("cannot","can not")
        if re.search(r"\bnot (?:only|just|necessarily|always)\b",words):
            return
        base=re.sub(r"\b(is|are|was|were|can|will|does|do|did|has|have|must|should) not ",r"\1 ",words)
        yield ("polarity",base),base!=words


def topic_words(text):
    words=set(re.findall(r"\w+",text.casefold()))-{"the","of","a","an","and","for","their","in","to"}
    return {re.sub(r"(?<=[a-z]{4})(?:ments?|ing|ed|s)$","",word) for word in words}


def compare(sources,pages=(),topic="",stop=lambda:None):
    if len(sources)<2:
        return False,"I need at least two sources to compare their claims."
    keywords=topic_words(topic)
    groups=defaultdict(dict)
    repeated={}
    findings={}
    for i,source in enumerate(sources,1):
        stop()
        text=pages[i-1] if i<=len(pages) else source.excerpt
        for raw in re.split(r"\n+|(?<=[.!?])\s+",text[:120000]):
            if not 18<=len(raw)<=320:
                continue
            sentence=" ".join(raw.split())
            if not sentence.endswith((".","?","!",":")) or re.search(r"https?://|\[\d+\]",sentence):
                continue
            lower=sentence.casefold()
            if keywords and not keywords.intersection(topic_words(lower)):
                continue
            if len(sentence)>=45:
                earlier=repeated.setdefault(lower,i)
                if earlier!=i:
                    findings.setdefault((3,earlier,i),f"Repeated wording [{earlier}] [{i}] · {sentence}")
            for key,value in signatures(sentence):
                others=groups[key]
                for j,(prior,other) in others.items():
                    if i==j or sentence.casefold()==other.casefold():
                        continue
                    if key[0]=="polarity":
                        if prior==value:
                            continue
                        rank,label=0,"Possible contradiction"
                    elif prior!=value:
                        rank,label=1,"Different figures for similar wording"
                    else:
                        rank,label=2,"Matching figures after unit conversion"
                    findings.setdefault((rank,j,i),f"{label}\n[{j}] {other}\n[{i}] {sentence}")
                others.setdefault(i,(value,sentence))
    if not findings:
        return False,"I found no comparable figures, opposing statements or repeated sentences in the available text. Agreement is unclear."
    lines=[findings[k] for k in sorted(findings)[:5]]
    hosts=[(urlsplit(s.url).hostname or "").removeprefix("www.") for s in sources]
    if len(set(hosts))<len(hosts):
        lines.append("Some pages share a host. They may use the same underlying source.")
    lines.append("Check dates, scope and definitions before drawing conclusions. Repetition does not establish independence.")
    return True,"\n\n".join(lines)
