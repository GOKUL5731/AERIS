"""Ground conversational requests in explicit actions, literal payloads and scoped references."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Intent:
    kind: str
    value: str | tuple[str,str]
    follow: bool = False


LEAD = re.compile(r"^(?:(?:hi|hey|hello|okay|ok|now|next|then)[,!\s]+)*(?:(?:(?:can|could|would|will) (?:you|u)|i (?:want|need) you to|would you mind)[, ]+)?(?:please[, ]+)?",re.I)
FOLDER = r"(?:downloads|documents|desktop|pictures|videos|music)"
EXPLORER = r"(?:(?:the|a new) )?(?:(?:windows|file) )?explorer(?: window)?"
RESULT_RANKS = {
    word:str(i)
    for words in ("first second third fourth fifth sixth seventh eighth ninth tenth",
                  "one two three four five six seven eight nine ten",
                  "1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th",
                  "1 2 3 4 5 6 7 8 9 10")
    for i,word in enumerate(words.split(),1)
}
ORDINAL = "|".join(RESULT_RANKS)
BOUNDARY = re.compile(r"\b(?:if|unless|instead|except|before|after|without|don't|never)\b|(?:,|;|\bthen\b|\band\b) *(?:then )?(?:open|send|run|save|close|launch|delete|post|click|type|download|install)\b",re.I)


def request_line(text):
    """Strip conversational framing only after literal payloads have been separated."""
    line=LEAD.sub(""," ".join(text.split()),count=1).rstrip(" .!?")
    line=re.sub(r",? (?:please|for me)$","",line,flags=re.I)
    return re.sub(r"(?:[.,;!] | (?:and )?)(?:please )?(?:(?:don['’]t|do not) (?:close|change|touch)(?: or (?:close|change|touch))?|without (?:closing|changing|touching)) (?:any |the )?other (?:apps|applications|windows)$","",line,flags=re.I)


def planned_lines(text):
    """Compile a new draft and its edits before requesting a single editor write."""
    protect=r"(?:(?:do not|don't|don’t|never) (?:touch|change|modify|close|edit)|without (?:touching|changing|modifying|closing|editing)) (?:any )?(?:my |the )?(?:existing|other|open) (?:notepad )?(?:documents|files|windows|tabs|apps)"
    start=re.match(
        r"(?:open|launch|start|bring up|create) (?:a |the )?(?:(?:new|fresh) )?(?:blank )?(?:windows )?notepad(?: window| document)?"
        r"(?:[,;.]? "+protect+r")?"
        r"[,;.]? (?:and then |then |and )?(?:write|type|insert|enter)(?: exactly)? (?:a |an |the following |these )?"
        r"(?:(\d{1,2}|two|three|four|five|six|seven|eight|nine)[ -])?lines?(?: list| note| message)?(?: exactly)?[: \r\n]+",
        text,re.I)
    if not start:
        return
    tail=text[start.end():]
    if not tail.startswith(('"',"“")) and not re.search(r'\b(?:replace|change|substitute)\b',strip_draft_constraints(tail),re.I):
        return
    unclear=Intent("clarify","Please quote each line and specify each replacement separately. No window was opened.")
    if len(tail)>3000 or "\x00" in tail:
        return unclear
    strings=[]
    def quote_line(match):
        strings.append(match[1] or match[2])
        return "\x00"+str(len(strings)-1)+"\x00"
    masked=re.sub(r'"([^"\r\n]+)"|“([^”\r\n]+)”',quote_line,tail)
    if re.search(r'["“”]',masked):
        return unclear
    for _ in range(3):
        masked=re.sub(r"(?:[.;,]\s*| +)(?:and |then )?(?:"+protect+r"|(?:leave|keep) (?:it|the (?:document|draft|file|window)) (?:open (?:and )?)?unsaved)[.! ]*$","",masked,flags=re.I)
        masked=strip_draft_constraints(masked)
    chunks=re.split(r"(?:[.;,]\s*|\s+)(?:(?:and then|then|and) )?(?=(?:replace|change|substitute)\b)",masked.rstrip(" .!"),flags=re.I)
    if len(chunks)>11:
        return unclear
    token=r"\x00\d+\x00"
    def unpack(part):
        return strings[int(part[1:-1])] if re.fullmatch(token,part) else part
    rows=re.split(r"\s*(?:[,;]\s*(?:and )?|\n| and )\s*",chunks[0].strip(),flags=re.I)
    count=start[1]
    if count:
        n=int(count) if count.isdigit() else "two three four five six seven eight nine".split().index(count.lower())+2
        if len(rows)!=n:
            return unclear
    if not all(re.fullmatch(token,r) for r in rows) and not (
            count and all(re.fullmatch(r"[\w -]+: [\w .-]+",r) for r in rows)):
        return unclear
    value="\n".join(map(unpack,rows))
    atom=rf"(?:{token}|[\w.-]+)"
    for edit in chunks[1:]:
        rule=re.fullmatch(rf"(?:replace|change|substitute) (?:all )?({atom}) (?:with|to) ({atom})",edit,re.I)
        if not rule:
            return unclear
        old,new=map(unpack,rule.groups())
        occurrences=value.count(old)
        if not occurrences or (occurrences>1 and not re.match(r"\w+ all ",edit,re.I)):
            return Intent("clarify","The text to change is missing or occurs several times. Specify the exact text or say replace all. No window was opened.")
        value=value.replace(old,new)
        if len(value)>1500:
            return unclear
    return Intent("type",value)


def literal(text):
    # Only strip explicit trailing instructions outside quoted content.
    text=LEAD.sub("",text.strip(),count=1)
    planned=planned_lines(text)
    if planned:
        return planned
    match=re.fullmatch(
        r"(?:(?:open|launch|start|bring up) (?:a |the )?(?:(?:new|fresh) )?(?:(?:blank|empty) )?notepad(?: window)?(?:,? (?:and then|then|and)|,)|"
        r"(?:in|into|on) (?:the |that |my )?(?:empty|blank) notepad (?:tab|window),?) "
        r"(?:type|insert|write|enter)(?: in it)?(?: (?:exactly|verbatim))?(?:\s*:\s?| )(.+)",text,re.I|re.S)
    if not match:
        return
    value=match[1]
    # Named exports and generated compositions must retain their own validation.
    if re.search(r"(?: and(?: then)?| then|,) (?:save|export|send|post|publish|upload)\b",value,re.I):
        return
    if not (re.search(r"\b(?:exactly|verbatim|unsaved|blank|don['’]t save|do not save|\w+[- ]line list)\b",text,re.I)
            or re.match(r"^(?:hey|hi|hello)[, ]",text,re.I)):
        return
    value=strip_draft_constraints(value)
    return format_draft(value,bool(re.match(r"(?:in|into|on) ",text,re.I)))


def strip_draft_constraints(value):
    ban=r"(?:don['’]t|do not|never) "
    avoid=r"(?:save(?: it| the (?:file|document))?|close (?:any |the )?other (?:apps|applications|windows))"
    tail=r"(?:[.!;,] | (?:and )?)(?:please )?(?:"+ban+avoid+r"(?: or "+avoid+r")?|without saving(?: it)?(?: or closing (?:any )?other (?:apps|windows))?)[.! ]*$"
    value=re.sub(tail,"",value,flags=re.I)
    value=re.sub(r"[.!;,] (?:please )?(?:leave|keep) (?:it|this|the (?:file|document)) unsaved(?: and (?:don't|don’t|do not) (?:close|change|touch)(?: or (?:change|close|touch))? (?:any )?other (?:apps|applications|windows))?[.! ]*$","",value,flags=re.I)
    return value


def format_draft(value,follow):
    lines=re.fullmatch(r"(?:a |an )?([2-9]|two|three|four|five|six|seven|eight|nine)[ -]line (?:list|note|message):\s*(.+)",value,re.I|re.S)
    if lines:
        count=lines[1].lower()
        n=int(count) if count.isdigit() else "two three four five six seven eight nine".split().index(count)+2
        items=re.split(r"[\r\n]+|,\s*|;\s*",lines[2])
        if len(items)!=n or not all(i.strip() for i in items):
            return Intent("clarify","Please separate each line clearly. Nothing was typed.")
        value="\n".join(i.strip() for i in items)
    if len(value)>1 and (value[0],value[-1]) in [('"','"'),('“','”')]:
        value=value[1:-1]
    return Intent("type",value,follow)


def search_query(text):
    # Presentation instructions belong to the plan, not the provider query.
    return re.sub(r"(?:,? (?:and then|and|then)|,) (?:please )?(?:show|display|list|bring up)(?: me)? (?:the |my |those )?(?:search )?results(?: in (?:the |your )?(?:aeris )?browser)?[.!?]*$","",text,flags=re.I).strip()


def parse(text,*,result_context=False):
    draft=literal(text)
    if draft:
        return draft
    line=request_line(text)
    line=re.sub(r"(?:,? and |[.;] )(?:do not|don't|don’t) (?:close|change|touch) anything else$","",line,flags=re.I)
    if BOUNDARY.search(line):
        return
    from backend.embedded_browser import wikipedia
    steps=re.split(r"(?:[,;.]? (?:and then|then|and) |[.;] )(?=(?:use|read|tell|report|find|give|show|look at|extract|list|what|when|identify|provide|return|check|calculate|subtract|quote)\b)",line,maxsplit=1,flags=re.I)
    select=r"(?:open|visit|follow|go to|show)(?: me)? (?:the )?"
    m=re.fullmatch(select+r"(?:("+ORDINAL+r") (?:search )?(?:result|link)|(?:search )?(?:result|link) (?:number |#)?("+ORDINAL+r"))(?: (?:from|in|of|on) (?:that|the|my|this|the last) (?:search|results|search results|results page))?",steps[0],re.I)
    if not m and result_context:
        m=re.fullmatch(select+r"(?:("+ORDINAL+r") one|(?:number |#)("+ORDINAL+r"))",steps[0],re.I)
    if m:
        index=RESULT_RANKS[(m[1] or m[2]).lower()]
        if len(steps)==1:
            return Intent("result",index,True)
        if re.search(r"\b(?:send|save|post|delete|download|click|submit|install|upload|type|purchase)\b",steps[1],re.I):
            return Intent("clarify","Which page information should I read? Nothing opened.")
        kind="caption" if re.search(r"\b(?:caption|figcaption)\b",steps[1],re.I) else "facts"
        return Intent("result_"+kind,(index,steps[1]),True)
    facts=r"\b(?:birth|death|born|died|date of birth|date of death|life dates|lifespan|known for|occupation|nationality|education|spouse|capital|population|area|founded|official languages?)\b"
    if len(steps)==2 and (article:=wikipedia(steps[0])) and article[0]=="wikipedia":
        if re.search(r"\b(?:caption|figcaption)\b",steps[1],re.I):
            return Intent("article_caption",(article[1],steps[1]))
        if re.search(facts,steps[1],re.I) or re.search(r"\b(?:page|article|bullets?|points?|table|its|their|from it)\b",steps[1],re.I):
            return Intent("article_facts",(article[1],steps[1]))
        return Intent("clarify","What information should I read from that article?")
    if len(steps)==1 and (article:=wikipedia(line)) and article[0]=="wikipedia":
        return Intent("wikipedia",article[1])
    if re.search(facts,line,re.I) and re.search(r"\b(?:page|article|infobox|on screen|browser)\b",line,re.I) and re.match(
            r"(?:read|from|using|based on|look|use|check|what|when|tell|find|extract|report|give|show|list|identify|on|return|provide|according to)\b",line,re.I):
        return Intent("facts",line)
    drive=r"(?:[a-z]:?\s+drive|(?:drive|local disk|disk) (?:[a-z]:?|\([a-z]:\))|[a-z]:[\\/]?)"
    folder=r"(?:my |the )?("+FOLDER+"|"+drive+r")(?: folder| directory)?"
    direct=r"(?:show(?: me)?|open|view|browse(?: to)?|take me to|go to|navigate to|bring up)"
    explorer=rf"(?:{EXPLORER}|(?:the )?file(?:s| manager)?)"
    same=r"(?:that|the same|this) (?:(?:(?:file|windows) )?explorer )?window"
    move=rf"(?:{direct}|switch to)"
    for pattern,follow in [
        (rf"(?:in|using) {EXPLORER},? {direct} {folder}",False),
        (rf"(?:open|start|launch|bring up) {EXPLORER},? (?:in|at|to|(?:and |and then |then ){direct}) {folder}",False),
        (rf"{direct} {folder}(?: (?:in|using|with) {explorer})?",False),
        (rf"{move} {folder} (?:in {same}|there|in it)",True),
        (rf"in {same},? {move} {folder}",True)]:
        if m:=re.fullmatch(pattern,line,re.I):
            value=m[1].lower()
            if re.fullmatch(drive,value):
                letter=re.sub(r"^(?:drive|local disk|disk) \(?","",value)[0]
                value=letter.upper()+":"
            return Intent("folder",value,follow)
    if m:=re.fullmatch(r"(?:search (?:the )?(?:web|internet|online)(?: for)?|look online for|search for|look up) (.+)",line,re.I):
        query=search_query(m[1])
        if line.lower().startswith("look up "):
            if not re.search(r" (?:online|on the web|on the internet)$",query,re.I):
                return
            query=re.sub(r" (?:online|on the web|on the internet)$","",query,flags=re.I)
        if query and len(query)<=300 and not re.search(r"\b(?:password|passcode|secret|otp|api key)\b|@|://",query,re.I):
            return Intent("results",query)
    if re.search(r"\b(?:caption|figcaption)\b",line,re.I) and re.search(r"\b(?:photo|picture|figure|image|diagram|photograph|illustration|chart|graph)\b",line,re.I):
        if re.match(r"(?:look at|read|tell me|what(?:'s| is| does)|show|give me|find|check|quote|copy out)\b",line,re.I):
            return Intent("caption",line)
    if re.search(r"\b(?:page|article|infobox|table|on screen)\b",line,re.I) and re.search(r"\b(?:subtract|minus|gap|difference|add|sum|total|bullet[s]?|points?)\b",line,re.I) and re.match(r"(?:from|on|using|use|read|tell|look|find|what|extract|give|check|show|list|calculate|subtract|add|sum)\b",line,re.I):
        return Intent("facts",line)
    return None


def constrained_summary(text):
    """Extract source clauses only, without handing their content to the action router."""
    m=re.fullmatch(r"(.{0,180}?(?:summari[sz]e|summary|condense|recap|sum up|boil down).{0,155}?)[\n:]+\s*(.+)",text.strip(),re.I|re.S)
    style=r"\b(?:exactly )?(two|three|four|five|six|[2-6]) (?:bullet(?:ed)?(?: points?)?|bullets|points)\b"
    count=re.search(style,m[1],re.I) if m else None
    if count:
        source=m[2].strip()
    else:
        suffix=re.fullmatch(r"(?:summari[sz]e|recap|condense|sum up)(?: this| the following)?[:\s]+(.+?)\s+(?:in|as|into|using) "+style+r"[.!?]*",LEAD.sub("",text.strip()),re.I|re.S)
        if not suffix:
            return
        source=suffix[1].strip()
        count=re.search(style,suffix[0][suffix.end(1):],re.I)
    if not count:
        return
    n=int(count[1]) if count[1].isdigit() else "two three four five six".split().index(count[1].lower())+2
    parts=[s.strip(" \t-•") for s in re.split(r"[\n;]+|(?<=[.!?])\s+(?=[A-Z])",source) if s.strip()]
    if len(parts)<n:
        parts=[s.strip() for part in parts for s in re.split(r",? (?:and |while |then )(?=[A-Z])",part) if s.strip()]
    if len(parts)<n:
        return dict(kind="system",verified=False,reply="I couldn't separate that into enough distinct points without adding information.")
    lines=[" ".join(parts[i*len(parts)//n:(i+1)*len(parts)//n]) for i in range(n)]
    return dict(kind="system",verified=True,reply="\n".join("- "+s for s in lines))
