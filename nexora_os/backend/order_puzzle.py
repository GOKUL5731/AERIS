"""Bounded, exhaustive checks for small, explicitly named ordering problems."""
import itertools
import re


def solve(text):
    text=" ".join(text.split()).strip(" .!?")
    if not re.search(r"\b(?:valid|possible|all|every|allowed|legal)\b",text,re.I) or not re.search(
            r"\b(?:orders?|orderings?|sequences?|arrangements?|permutations?)\b",text,re.I):
        return
    header=re.search(r"\b(?:[2-9]|two|three|four|five|six|seven|eight|nine)?\s*"
        r"(?:talks|tasks|speakers|people|items|events|sessions|books|jobs|letters|presentations|teams|runners|meetings|projects)"
        r"(?: (?:named|called|labelled|labeled|are))?[: (]+"
        r"([A-Z]\s*(?:[-–—]|to|through)\s*[A-Z]\b|[A-Z](?:\s*,\s*(?:and )?[A-Z]\b| and [A-Z]\b)+)",text,re.I)
    if not header:
        return
    def reject(reason):
        return dict(kind="system",reply=reason,verified=False)
    labels=header[1].upper()
    interval=re.fullmatch(r"([A-Z])\s*(?:[-–—]|TO|THROUGH)\s*([A-Z])",labels)
    names=([chr(i) for i in range(ord(interval[1]),ord(interval[2])+1)] if interval else
           re.findall(r"\b[A-Z]\b",labels))
    counts="zero one two three four five six seven eight nine".split()
    first=header[0].split()[0].lower()
    count=int(first) if first.isdigit() else counts.index(first) if first in counts else len(names)
    if count!=len(names) or len(set(names))!=len(names) or not 2<=len(names)<=8:
        return reject("Please give two to eight distinct single-letter labels and a matching count.")
    prompt=r"(?:(?:please |can you )?(?:list|show|give|find|enumerate|provide|what are|how many|return|determine|report|write)(?: me)? )?(?:all |every |the )*(?:(?:possible|valid|allowed|legal) )?(?:orders?|orderings?|sequences?|arrangements?|permutations?)(?: are there)?(?: of| for)?"
    prefix=text[:header.start()].strip(" .,:;")
    if prefix and not re.fullmatch(r"(?:(?:there are|we have|given|arrange|schedule|consider|put)|"+prompt+r")",prefix,re.I):
        return
    tail=text[header.end():].strip(" ),:.;")
    tail=re.sub(r"^(?:where|with|rules|constraints|such that|must be ordered as follows)[: ]+","",tail,flags=re.I)
    tail=re.sub(r"[,;:.!? ]+(?:and )?"+prompt+r"(?: only)?$","",tail,flags=re.I)
    rules=[]
    for clause in re.split(r"\s*[,;:.]\s*(?:and )?|\s+and\s+",tail,flags=re.I):
        rule=re.fullmatch(r"([A-Z]) (?:(?:must |has to |should |can |cannot |can't )?(?:be |is |go |goes |comes |come |appear |appears |run |runs |follow |follows )?)"
                          r"(not )?(?:(immediately|directly|right) )?(before|after|first|last)(?: ([A-Z]))?",clause,re.I)
        if not rule or re.search(r"\bfollows?\b",clause,re.I):
            return reject(f"I couldn't verify the rule “{clause}”. Please state it using before, after, first or last.")
        a,neg,adj,relation,b=rule.groups()
        a,relation,b=a.upper(),relation.lower(),b.upper() if b else None
        if a not in names or (b and b not in names) or bool(b)!=(relation in ("before","after")) or (adj and not b):
            return reject(f"Check the labels and positions in “{clause}”.")
        rules.append((a,relation,b,bool(adj),bool(neg or re.search(r"\b(?:cannot|can't) ",clause,re.I))))
    if not 1<=len(rules)<=30:
        return reject("Please provide between one and thirty ordering rules.")
    def valid(order):
        pos={name:i for i,name in enumerate(order)}
        for a,rel,b,adj,neg in rules:
            if b:
                distance=(pos[b]-pos[a])*(1 if rel=="before" else -1)
                match=distance==1 if adj else distance>0
            else:
                match=pos[a]==(0 if rel=="first" else len(order)-1)
            if match==neg:
                return False
        return True
    matches=[order for order in itertools.permutations(names) if valid(order)]
    count_only=bool(re.search(r"\bhow many\b",text,re.I))
    if len(matches)>120 and not count_only:
        return reject(f"I verified {len(matches)} valid orders. That's too many to list here. Add another constraint or ask for a count.")
    lines=[f"{len(matches)} valid orders"] if count_only or not matches else ["- "+"-".join(order) for order in matches]
    return dict(kind="system",verified=True,reply="\n".join(lines))
