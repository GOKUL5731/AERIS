"""Infer web destinations from user words and public evidence, never from a generated URL."""
from concurrent.futures import ThreadPoolExecutor,wait
from dataclasses import dataclass
from html.parser import HTMLParser
import json
import re
import secrets
import threading
import time
from urllib.parse import urljoin,urlsplit

import httpx
from backend import portal_memory
from backend.knowledge.public_fetch import product_page
from backend.price_compare import SearchLinks
from backend.research_sources import ERRORS

PAGE=r"(?:official )?(?:web ?site|web ?page|home ?page|login page|sign in page)"
NAV=r"(?:open|reopen|visit|go (?:back )?to|take me (?:back )?to|bring up|pull up|navigate to|show me|launch|find)"
BLOCKED=re.compile(r"\b(?:my|our|private|password|passcode|pin|otp|token|credentials?|key|secret|"
                   r"account|username|email|payment|files?|folders?|documents?|localhost|"
                   r"do not|not|never|don't|skip|without|stop|cancel|then|and|using|with|for|"
                   r"download|delete|install|build|create|edit|develop|generate|design|make|"
                   r"tell|explain|what|where|why|how|is|does|can|click|submit|enter|fill|type|"
                   r"need|want|looking|cannot|open|access|please|help|working|click|request|visit|take|"
                   r"send|share|upload|instead|except|avoid|ignore|should|would|could|if|whether|or)\b")
ROLES=r"student|employee|faculty|admission|customer|staff|patient|parent|supplier|vendor"
PORTAL=re.compile(r"(.+?) (?:("+ROLES+r") )?(?:portal|login|sign in)$")
_pool=ThreadPoolExecutor(max_workers=4,thread_name_prefix="site-directory")
_cache={}
_lock=threading.Lock()
_questions={}


@dataclass(frozen=True)
class Question:
    role:str
    query:str=""
    options:tuple=()
    remembered:tuple=()

    def ask(self,reason=""):
        token="portal-"+secrets.token_hex(16)
        now=time.monotonic()
        with _lock:
            for old in list(_questions):
                if _questions[old][0]<=now or len(_questions)>=32:
                    _questions.pop(old)
            _questions[token]=(now+180,self)
        labels=[]
        if self.remembered:
            labels=list(self.remembered)
            message="Which "+self.role+" should I open? Choose a number or tell me the organization."
        elif self.options:
            labels=[urlsplit(url).hostname+urlsplit(url).path.rstrip("/") for url,_ in self.options]
            message="Which site should I open for "+self.query+"?"
        else:
            message="Which school or organization is the "+self.role+" for?"
        spoken=reason+message
        if self.remembered:
            spoken+=" "+" ".join(f"{i}. {name}." for i,name in enumerate(labels,1))
        elif labels:
            spoken+=" Say a number from 1 to "+str(len(labels))+", or cancel."
        return dict(kind="system",private=True,input_kind="browser",choice=token,
                    choices=labels,reply=reason+message,spoken_summary=spoken)


def known_portal(role):
    """Use saved names only. The browser still checks the institution's current link."""
    names=tuple(name for name in reversed(portal_memory.lookup()) if name.endswith(" "+role))
    if len(names)==1:
        return "site",names[0]
    return Question(role,remembered=names).ask()


def resume(token,answer):
    from backend.browser_choice import spoken_number
    with _lock:
        entry=_questions.pop(token,None)
    if not entry or entry[0]<=time.monotonic():
        return dict(kind="system",private=True,input_kind="browser",reply="That website question expired. Ask me to open the site again.")
    pending=entry[1]
    value=" ".join(answer.casefold().split()).strip(" .!?")
    if value in {"cancel","stop","never mind","nevermind","no thanks","vendam","வேண்டாம்"}:
        return dict(kind="system",private=True,input_kind="browser",reply="Cancelled. No page opened.")
    if pending.options:
        number=spoken_number(re.sub(r"^(?:the |option |number )+","",value))
        if not number or number>len(pending.options):
            return pending.ask("Choose one of the listed numbers. ")
        return "site_selected",(pending.query,pending.options[number-1])
    value=re.sub(r"^(?:it's |it is |for |the school is |the organization is )","",value)
    value=re.sub(r"^(?:[a-z] ){2,}[a-z]$",lambda m:m[0].replace(" ",""),value)
    if pending.remembered:
        number=spoken_number(re.sub(r"^(?:the |option |number )+","",value))
        if number is not None:
            if not 1<=number<=len(pending.remembered):
                return pending.ask("Choose one of the listed numbers. ")
            matches=[pending.remembered[number-1]]
        else:
            matches=[]
            for name in pending.remembered:
                org,role=PORTAL.fullmatch(name).groups()
                if value in (name,org,role) or role and value in (role+" portal",role+" login"):
                    matches.append(name)
        if matches:
            if len(matches)>1:
                return Question(pending.role,remembered=tuple(matches)).ask()
            if matches[0] not in portal_memory.lookup():
                return Question(pending.role).ask("That saved portal has expired. ")
            return "site",matches[0]
    # A follow-up may name the school by itself or repeat the original request.
    explicit=resolve(value)
    if explicit and explicit[0]=="site" and PORTAL.fullmatch(explicit[1]):
        return explicit
    if (not public_name(value) or re.search(r"\b(?:run|launch|start|quit|send|close|read|search|show|find|"
            r"set|change|turn|call|save|move|play|remove|copy|go|my|yes|no|portal|login)\b",value)
            or len(value.split())>6):
        return pending.ask("Use just the organization name, or say cancel. ")
    return "site",value+" "+pending.role


def public_name(text):
    return (bool(re.fullmatch(r"[a-z][a-z -]{1,72}",text)) and not BLOCKED.search(text)
            and len(text.split())<=9)


def navigation_words(text):
    q=" ".join(text.casefold().replace("’","'").split()).rstrip(" .!?")
    q=re.sub(r"\b("+ROLES+r")[- ]?(?:portal|log ?in|sign in)\b(?: page\b)?",r"\1 portal",q)
    q=re.sub(r"[, ]+(?:for me(?: please)?|please)$","",q)
    return q


def resolve(text):
    q=navigation_words(text)
    q=re.sub(r"^(?:(?:can|could|would) you )?(?:please )?(?:(?:i meant|i mean|no)[, ]+)?","",q)
    q=re.sub(r"^(?:i (?:need|want|would like)|i'd like) (?:to (?:get to|go to|access|visit|open|see) )?(?!to\b)","open ",q)
    q=re.sub(r"\s+(?:inside|in|using) (?:the )?(?:aeris |built-in )?browser$","",q)
    verb=re.match(NAV+r" (?:the )?",q)
    if verb:
        q=q[verb.end():]
        if re.search(r"\b(?:"+ROLES+r") portal(?: web ?page)?$",q):
            q=re.sub(r"^(?:my|our) ","",q)
    tanglish=re.search(r" (?:ah |a )?open (?:pannu(?:nga)?|panu(?:nga)?|பண்ணு(?:ங்க)?)$",q)
    if tanglish:
        q=q[:tanglish.start()]
    if verb or tanglish:
        q=re.sub(r" again$","",q)
        if re.fullmatch(r"(?:(?:my|our) )?(?:saved )?portal",q):
            return "site_name","portal"
        if re.fullmatch(r"(?:(?:my|our) )?(?:college|university|school) (?:student )?portal",q):
            return "site_name","student portal"
    suffix=re.fullmatch(r"(.+) "+PAGE,q)
    prefix=re.fullmatch(PAGE+r" (?:for|of) (.+)",q)
    if suffix or prefix:
        q=(suffix or prefix)[1]
    missing=re.fullmatch(r"(?:my |our )?("+ROLES+r") ?(?:portal|login)",q)
    if missing:
        return "site_name",missing[1]+" portal"
    reverse=re.fullmatch(r"("+ROLES+r") ?(?:portal|login) (?:of|for|at) (.+)",q)
    if reverse:
        q=reverse[2]+" "+reverse[1]+" portal"
    if not public_name(q):
        return
    q=re.sub(r"([a-z])("+ROLES+r")(?=portal|login)",r"\1 \2",q)
    q=re.sub(r"\b("+ROLES+r")[- ]?(portal|login)\b",r"\1 \2",q)
    q=re.sub(r"^((?:[a-z] ){2,}[a-z]) ",lambda m:m[1].replace(" ","")+" ",q)
    q=re.sub(r" portal (?:login|sign in)$"," portal",q)
    if suffix and suffix[0].endswith(("login page","sign in page")) and not q.endswith("portal"):
        q+=" login"
    portal=PORTAL.fullmatch(q)
    if not (suffix or prefix or portal and (verb or tanglish or portal[2])):
        return
    if portal and portal[1] in ROLES.split("|"):
        return "site_name",portal[1]+" portal"
    return "site",q


def interpret(text):
    """For indirect requests the local model extracts a name, never an address or an action."""
    from backend.presence import Conversation,answer,HTTPException
    q=navigation_words(text)
    purpose=re.fullmatch(
        r"(?:(?:could|can|would) you )?(?:please )?(?:take me to|show me|bring me to|get me to|open)"
        r" (?:the (?:place|page|site) )?where i can (?:see|view|check|access|find) my "
        r"([a-z -]{2,36}?) (?:at|from|for|with) (?:the )?([a-z -]{2,72})",q)
    if purpose and (not public_name(purpose[2]) or not public_name(purpose[1])):
        return
    if (not re.fullmatch(r"[a-z ,'-]{6,160}",q)
            or not purpose and not re.search(r"\b(?:web ?site|web ?page|portals?|log ?in|sign ?in|home ?page)\b",q)
            or not re.search(r"\b(?:open|need|visit|get|take|show|looking|bring|go|find|access|want)\b",q)
            or re.search(r"\b(?:not|never|avoid|without|don't|cannot|can't|should|if|whether|how|what|password|token|passcode|email|account|"
                         r"otp|secret|credentials|type|submit|enter|fill|click|create|generate|write|"
                         r"build|edit|design|download|send|upload|share|then|and|or|compare|research|why|explain)\b",q)):
        return
    # Don't let the model substitute a different audience or choose between roles.
    roles=set(re.findall(r"\b("+ROLES+r")s?\b",q))
    if len(roles)>1:
        return
    schema={"type":"object","properties":{
        "organization":{"type":"string"},
        "destination":{"enum":["none","website","portal",*[role+" portal" for role in ROLES.split("|")]]}},
        "required":["organization","destination"],"additionalProperties":False}
    system=("Extract a request to visit one public website. Copy ONLY the organization or brand "
            "from the user's words. Do not include other words or invent a URL. "
            "Use student portal for student login, website for a homepage. Use none if ambiguous, "
            "asking for advice or not requesting navigation. Do not perform login.")
    if purpose:
        schema["properties"].pop("organization")
        schema["required"]=["destination"]
        system=("Classify which person's records are requested. For academic grades use student portal. "
                "For payroll or salary slips use employee portal. For medical records use patient portal. "
                "For unspecified things, stuff, ambiguous records or unrelated topics use none.")
    try:
        data=json.loads(answer(Conversation(text="my "+purpose[1] if purpose else q),control_plan=(system,schema)))
        org=purpose[2] if purpose else data["organization"].casefold().strip()
        dest=data["destination"]
    except HTTPException as exc:
        if exc.status_code not in (429,503):
            raise
        return
    except (TypeError,ValueError,KeyError,AttributeError):
        return
    if (dest=="none" or dest not in schema["properties"]["destination"]["enum"]
            or not public_name(org) or not re.search(r"\b"+re.escape(org)+r"\b",q)
            or re.search(r"\b(?:student|need|open|login|portal|show|site|website|please|page|access)\b",org)):
        return
    if purpose:
        if dest in ("portal","website") or roles and dest!=next(iter(roles))+" portal":
            return
        return "site",org+" "+dest
    if dest=="website" and re.search(r"\b(?:portals?|log ?in|sign ?in)\b",q):
        return
    requested=next(iter(roles))+" portal" if roles else "portal"
    if dest!="website" and (not re.search(r"\b(?:portals?|log ?in|sign ?in)\b",q) or dest!=requested):
        return
    return "site",org if dest=="website" else org+" "+dest


def search(query):
    with httpx.stream("GET","https://html.duckduckgo.com/html/",params={"q":query},
                      headers={"User-Agent":"AerisDesktop/1.0"},timeout=5,trust_env=False) as response:
        if response.status_code!=200:
            return []
        parser=SearchLinks()
        raw=bytearray()
        for chunk in response.iter_bytes(16384):
            raw.extend(chunk)
            if len(raw)>512*1024:
                return []
        parser.feed(raw.decode("utf8","replace"))
        return parser.links


class Directory(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
        self.text=[]
        self.title=[]
        self.hidden=0
        self.in_title=False
        self.anchor=None

    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","noscript","template"):
            self.hidden+=1
        if self.hidden:
            return
        if tag=="title":
            self.in_title=True
        if tag=="a":
            info=dict(attrs)
            self.anchor=(info.get("href") or "",[info.get("aria-label") or ""])

    def handle_data(self,data):
        if not self.hidden:
            self.text.append(data)
            if self.in_title:
                self.title.append(data)
            if self.anchor:
                self.anchor[1].append(data)

    def handle_endtag(self,tag):
        if tag in ("script","style","noscript","template"):
            self.hidden=max(0,self.hidden-1)
        if tag=="title":
            self.in_title=False
        if tag=="a" and self.anchor:
            href,parts=self.anchor
            self.links.append((" ".join(" ".join(parts).casefold().split()),href))
            self.anchor=None


def direct(url):
    from backend.embedded_browser import public_address
    if not isinstance(url,str) or not public_address(url) or len(url)>420:
        return False
    u=urlsplit(url)
    return not (u.query or u.fragment or re.search(r"logout|signout|unsubscribe|download|\.pdf$|\.exe$",u.path,re.I))


def read(url):
    final,html=product_page(url)
    if not direct(final):
        raise ValueError("Unsafe redirect")
    page=Directory()
    page.feed(html)
    return final,page


def host(url):
    return urlsplit(url).hostname.removeprefix("www.")


def matches_name(domain,name):
    parts=domain.split(".")
    return (len(parts)==2 or len(parts)==3 and parts[1] in {"co","edu","gov","ac","org","com"} and len(parts[2])==2) and parts[0]==re.sub("[^a-z]","",name)


def candidate(query,links,stop,*,choices_allowed=False):
    portal=PORTAL.fullmatch(query)
    name=portal[1] if portal else query
    words=set(name.split())
    if not words or words.intersection({"this","that","it","a","an","some"}):
        return
    domains={}
    for url in links:
        if direct(url):
            domains.setdefault(host(url),urlsplit(url)._replace(path="/").geturl())
    # Use independent institution pages to identify login links. Never take a
    # login endpoint from a search snippet, or infer it by adding a suffix.
    roots=[url for domain,url in domains.items()
           if re.search(r"\.(?:edu|gov|ac)(?:\.[a-z]{2})?$",domain)
           or matches_name(domain,name)][:5]
    if not roots:
        return
    jobs=[_pool.submit(read,url) for url in roots]
    try:
        for _ in range(60):
            stop()
            if all(j.done() for j in jobs):
                break
            wait(jobs,timeout=.1)
        choices={}
        for job in jobs:
            if not job.done() or job.cancelled():
                continue
            try:
                root,page=job.result()
            except ERRORS:
                continue
            domain=host(root)
            tokens=set(re.findall(r"[a-z]+"," ".join(page.text).lower()))
            title=set(re.findall(r"[a-z]+"," ".join(page.title).lower()))
            match=matches_name(domain,name)
            institution=bool(re.search(r"\.(?:edu|gov|ac)(?:\.[a-z]{2})?$",domain))
            if not words<=tokens or not (match or institution):
                continue
            if not portal:
                if match or institution and words<=title:
                    choices[root]=root
                continue
            for label,href in page.links:
                if not href or not re.fullmatch(r"(?:(?:the|online) )?(?:("+ROLES+r")s?['’]? )?(?:log ?in|sign ?in|portal)(?: here)?",label):
                    continue
                if portal[2] and not label.startswith(portal[2]):
                    continue
                target=urljoin(root,href)
                if not direct(target) or target==root:
                    continue
                dest=host(target)
                if not (dest==domain or dest.endswith("."+domain) or
                        institution and dest in domains and
                        re.sub("[^a-z]","",name) in dest.split(".")[0]):
                    continue
                choices[target]=root
        if len(choices)==1:
            return next(iter(choices.items()))
        if choices_allowed and 2<=len(choices)<=5:
            return Question("",query,tuple(choices.items()))
    finally:
        for job in jobs:
            job.cancel()


def selected(query,option,run,stop,signal):
    signal("research","0")
    checked=candidate(query,option,stop,choices_allowed=True)
    if checked!=option and not (isinstance(checked,Question) and option in checked.options):
        return False,"That link changed or couldn’t be verified. No page opened. Please ask for the site again."
    return visit(query,option,run,stop)


def reopen_alternative(value,run,stop,signal):
    query,origin=value
    signal("research","0")
    stop()
    checked=candidate(query,[origin],stop)
    if (not checked or not matches_name(host(checked[0]),query)
            or host(checked[0])!=host(origin)):
        return False,"I couldn’t verify the saved website. No page opened."
    ok,reply=visit(query,checked,run,stop)
    if not ok:
        return False,reply
    return True,f"I couldn’t find {query} in Windows, so I opened your saved web alternative at {host(origin)}."


def navigate(query,run,stop,signal):
    if not query:
        return False,"Which school or organization is the portal for?"
    signal("research","0")
    portal=PORTAL.fullmatch(query)
    topic=query+" official website"
    links=[]
    with _lock:
        saved=_cache.get(query)
        if saved and saved[0]>time.monotonic():
            links=list(saved[1])
        else:
            links=portal_memory.lookup(web=not portal).get(query,{}).get("origins",[])
    if links:
        # Re-read the official source instead of trusting a cached login URL.
        if result:=candidate(query,links,stop):
            return visit(query,result,run,stop)
        links=[]
    for term in dict.fromkeys([topic,(portal[1] if portal else query)+" official website"]):
        stop()
        try:
            links.extend(search(term))
        except ERRORS:
            pass
        if not links:
            continue
        signal("research",str(len(set(links))))
        result=candidate(query,links,stop,choices_allowed=True)
        if result:
            break
    else:
        ok,rows=run("discover",topic)
        if not ok:
            return False,"I couldn’t verify the website. "+str(rows)
        result=candidate(query,links+[url for _,url in rows],stop,choices_allowed=True)
    if isinstance(result,Question):
        return False,result
    if not result:
        return False,"I found search results but couldn’t verify one destination. Which official site should I use?"
    return visit(query,result,run,stop)


def visit(query,result,run,stop):
    from backend.embedded_browser import ConnectionFailure
    portal=PORTAL.fullmatch(query)
    url,source=result
    stop()
    ok,reply=run("visit",url)
    recovered=False
    if not ok and isinstance(reply,ConnectionFailure) and direct(url):
        stop()
        checked=candidate(query,result,stop)
        if checked!=result:
            return False,"The connection failed and I couldn't verify the same link again. I stopped."
        stop()
        ok,reply=run("visit",url)
        recovered=ok
    if not ok:
        return False,reply
    if not reply.casefold().endswith("("+urlsplit(url).hostname+")."):
        return False,"The page redirected to a different site. Check the address before signing in."
    with _lock:
        if len(_cache)>=32:
            _cache.pop(next(iter(_cache)))
        _cache[query]=(time.monotonic()+1800,result)
        remembered=portal_memory.remember(query,result,web=not portal)
    note=" The connection failed once. I rechecked the link and tried again." if recovered else ""
    if portal:
        note+=" Saved on this PC for 30 days." if remembered else ""
        return True,f"Opened {query} at {host(url)}. I followed the link from {host(source)}."+note
    reply+=note
    if remembered:
        return True,reply+" I’ll use this website for 30 days if I can’t find the app on this PC."
    return True,reply
