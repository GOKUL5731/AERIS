"""Original defensive study notes. Only answer from an installed library copy."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import re
import sqlite3

from backend import learned_documents as library

SOURCE = "https://heimdalsecurity.com/blog/cyber-attack/"
FTC = "https://consumer.ftc.gov/articles/how-spot-avoid-and-report-tech-support-scams"
CISA = "https://www.cisa.gov/sites/default/files/publications/Ransomware_Executive_One-Pager_and_Technical_Document-FINAL.pdf"
TITLE = "Heimdal cyber threats and defensive responses"
WILEY = "https://onlinelibrary.wiley.com/book/10.1002/9781119367741"
BOOK = "Advanced Penetration Testing: Hacking the World's Most Secure Networks"
SCOPE = "Based on Wiley's public listing and contents only. These are original study questions, not chapter summaries."
READING = [
    ("1–28", "Medical records", "Who should be able to read patient records, and how would you review unusual access?"),
    ("29–55", "Research protection", "Which research folders are shared externally and when should access expire?"),
    ("57–75", "Theft prevention", "Which financial changes need independent verification before release?"),
    ("77–101", "Pharmaceutical work", "What evidence would show that a critical dataset remained accurate?"),
    ("103–135", "Sensitive inventory", "Who reconciles inventory changes with authorized requests?"),
    ("137–174", "Sensitive intelligence", "How can investigators share evidence while limiting exposure of personal details?"),
    ("175–191", "Security exercises", "What are the approved scope, stop conditions and recovery plan for an exercise?"),
    ("193–212", "Journalism", "Which communications could identify a confidential source, and who may access them?"),
    ("213–234", "Closing review", "What evidence would demonstrate that a reported problem was fixed?"),
]

# First term is the display name. Remaining terms are alternative search names.
NOTES = """
# Fraud
Phishing|email phishing|phishing attacks
A deceptive message asks you to trust a link, attachment or request. Open the service independently and report an unexpected sign-in request.
Spear phishing|targeted phishing
A personalized lure may mention a real project or colleague. Verify unusual requests through a contact method you already know.
Unauthorized disclosure|data leak|data exposure
Information reaches someone outside the approved audience. Restrict the shared item and tell its owner what was exposed, without recirculating the data.
Whaling|executive phishing
This targeted deception aims at senior decision makers. Require an independent check on urgent transfers even when the request sounds familiar.
# Malicious software
Spyware
Covert monitoring can expose private activity. Review unexpected recording permissions and ask a trusted technician to investigate an unfamiliar monitoring app.
Rootkit|rootkits
Software can conceal unauthorized changes deep in a system. If trusted tools disagree about system integrity, arrange an independent recovery check.
Computer virus|malware virus|virus
A virus attaches to a host such as a document or program. Quarantine flagged files and use a verified clean copy.
Trojan horse|trojan|trojan horse malware
An apparently useful program hides an unwanted function. Check the publisher and avoid installers from unsolicited messages.
Drive-by download|drive by downloads
An unexpected download starts during browsing. Close the page, leave the file unopened and check browser updates.
Ransomware
Suddenly unreadable files and a payment demand can indicate extortion. Disconnect the affected device from the network, contact incident support and keep offline backups disconnected until recovery is safe.
Botnet
A group of compromised devices acts under outside control. Unexpected traffic alone is insufficient evidence. Ask the device owner to investigate alerts and apply supported updates.
Logic bomb|time bomb|time bombs and logic bombs
Harmful program behavior may wait for a date or condition. Review unexpected scheduled changes with the software owner and preserve event records.
Blended threat
An incident can combine several kinds of harm. Correlate email, endpoint and account alerts before declaring recovery.
Internet worm|computer worm|worm
A worm spreads between systems on its own. Isolate affected machines and coordinate updates across the managed fleet.
Remote access Trojan|RAT malware
Malware gives someone hidden control of a device. If control is unexpected, disconnect it and contact trusted support from a separate device.
Exploit kit
A collection of software attacks may target outdated components. Keep supported browsers current and report security warnings instead of dismissing them.
Adware
Unwanted software injects advertising into normal work. Review newly installed extensions and remove untrusted ones through the browser settings.
# Social engineering
Vishing|voice phishing
A caller impersonates someone trustworthy to obtain information or approval. Hang up and call the organization using its official number.
Smishing|SMS phishing|text phishing
A fraudulent text may claim a delivery failed. Check the order in the official app instead of following the message link.
Tech support scam|customer support scams|technical support scam
A surprise warning asks you to call a number or grant remote control. Close it, refuse access and contact the vendor independently.
Catfishing
A false personal identity is used to build trust. Stop sending personal information or money and report suspicious profiles.
Dumpster diving
Discarded records can expose private information. Use secure disposal for documents and approved erasure procedures for old devices.
# Network and service threats
Malvertising
An advertisement leads to harmful content. Treat browser warnings as a reason to stop and obtain software from its publisher.
DNS attacks|DNS attack|DNS poisoning
Tampering with name resolution may send a familiar address to the wrong destination. A failed lookup alone is not proof. Stop at certificate warnings and ask the network administrator to verify configuration.
URL injection
Unknown pages appear under a legitimate site. Have the site owner review publishing history and restore authorized content.
Flooding|flooding attacks
Excess traffic can overwhelm capacity. Compare demand with normal peaks and contact the hosting provider for traffic protection.
Passive attacks|eavesdropping
Someone observes communications without visibly changing them. Prefer encrypted services and keep private information off untrusted channels.
Denial of service|DoS|DDoS|distributed denial of service
A service becomes unavailable under pressure. Distributed incidents involve multiple sources. Check provider status and legitimate traffic spikes before attributing an outage.
Website defacement|web page defacing
Unexpected public changes may indicate lost publishing control. Preserve a record, alert the site owner and check recent authorized releases.
Cyber sabotage|internet sabotage
Deliberate disruption can affect operations or data integrity. Follow the continuity plan and validate recovery copies before use.
Wi-Fi sniffing|wifi sniffing|wireless eavesdropping
Wireless traffic may be observed by others. Verify the network with its owner and use encrypted connections. Signal strength says nothing about confidentiality.
Advanced persistent threat|APT|APTs
A sustained targeted intrusion can span many systems. Preserve related events over time and escalate to an incident response team.
Card skimming|skimming
Payment information is copied without consent. Avoid visibly altered terminals and report unfamiliar charges directly to the card issuer.
Man in the middle|MITM|on path attack
An intermediary may observe or alter a connection. Stop on unexpected identity warnings and verify the service through another trusted channel.
Pharming
You can be diverted to a false destination even after entering a familiar address. Avoid signing in if the destination looks wrong and seek a trusted network check.
Replay attack|replay attacks
A previously valid communication is reused without fresh permission. Check duplicate transaction alerts with the provider before approving a second request.
Unauthorized remote access|remote access abuse
Unexpected remote sessions can expose your screen and files. End the session and review approved support tools. A legitimate session requires informed permission.
Spoofing|spoofing attacks
A displayed sender or caller identity may be false. Confirm sensitive requests independently of the displayed identity.
# Software weaknesses
Buffer overflow|buffer overflows
Software exceeds a memory boundary. Report repeatable crashes privately to the vendor and install supported fixes.
Code injection
An application mistakenly treats input as instructions. Keep data separate from executable instructions and use maintained interfaces.
Cross site scripting|XSS
A site can display untrusted content as active browser code. Use framework output encoding and have the site owner investigate unexpected scripts.
Zero day|zero day exploit
A newly exposed weakness may lack a fix. Follow vendor mitigations and review update availability.
Browser hijacking
Search or home settings change without approval. Check managed policies and extensions before restoring preferences.
Time of check to time of use|TOCTOU|race condition
The object checked by a program may change before use. Developers should use atomic operations and bind authorization to the actual resource.
Privilege escalation
An account or program gains more authority than intended. Review unexpected role changes and restrict privileges to what the task needs.
Supply chain attack|supply chain attacks
A trusted dependency or update can introduce risk. Inventory affected versions and follow the supplier's verified recovery notice.
# Account security
Brute force|brute force attacks
Repeated login guesses may generate failure alerts. Use unique passwords and multi-factor authentication. Review successful sign-ins separately.
Dictionary attack|dictionary attacks
Predictable passwords are especially vulnerable to guessing. Use a password manager to generate independent random passwords.
OAuth abuse|OAuth exploits|consent phishing
An unexpected app consent prompt may ask for broad access. Decline it and review connected applications through account settings.
# Harmful content
Spam
Unsolicited bulk messages can obscure genuine alerts. Report junk and avoid interacting with unknown senders.
Cyberbullying|cyber bullying|hate speech
Targeted harassment can cause harm without a technical compromise. Use reporting and blocking tools and seek help for credible threats.
Harmful or illegal imagery|CSAM|child sexual abuse material|violent content
Do not download, save or forward abusive imagery. Report its location through the platform and the appropriate child protection or local reporting service.
# Threat actors
State sponsored activity|state sponsored hacks
Government-linked activity may serve strategic aims. Technical symptoms alone cannot identify a sponsor. Rely on corroborated reporting.
Hacktivism
Some incidents are motivated by political or social causes. Separate claims of responsibility from independently verified facts.
Cybercriminals|cybercrime
Financially motivated offenders may seek payments or marketable information. Report suspected fraud promptly to the affected provider and preserve transaction records.
""".strip()


def normalize(text):
    return re.sub(r"\s+", " ", text.casefold().replace("-", " ").replace("wi-fi", "wifi")).strip(" .?!")


def cards():
    lines = iter(NOTES.splitlines())
    group = None
    for line in lines:
        if line.startswith("# "):
            group = line[2:]
            continue
        names = line.split("|")
        yield group, names, next(lines)


def record():
    chunks = []
    for i, (group, names, description) in enumerate(cards(), 1):
        text = f"{names[0]} · {group}\n{description}"
        if names[0]=="Ransomware":
            text += "\nResponse guidance · " + CISA
        if names[0]=="Tech support scam":
            text += "\nResponse guidance · " + FTC
        chunks.append(dict(start=i, end=i, url=SOURCE, text=text, topics=[group]))
    return dict(title=TITLE, name=SOURCE, unit="topic", chunks=chunks,
                digest=hashlib.sha256((SOURCE + NOTES).encode()).hexdigest(),
                created=datetime.now(timezone.utc).isoformat(), model=library.MODEL,
                topics=list(dict.fromkeys(c["topics"][0] for c in chunks)), content_hash="",
                coverage="Defensive study notes based on Heimdal's May 2025 article. Examples and response advice are original summaries.")


def book_record():
    title = "Wil Allsopp · " + BOOK
    texts = [f"{title} (Wiley, 2017). {SCOPE}"]
    texts.extend(f"Wil Allsopp · Chapter {i}, pp. {pages} · {topic}\nDefensive study question · {prompt}"
                 for i, (pages, topic, prompt) in enumerate(READING, 1))
    return dict(title=title, name=WILEY, unit="note", content_hash="", coverage=SCOPE,
                created=datetime.now(timezone.utc).isoformat(), model=library.MODEL,
                digest=hashlib.sha256((WILEY+"\n".join(texts)).encode()).hexdigest(),
                topics=["Allsopp", "defensive review", "security exercises"],
                chunks=[dict(start=i,end=i,text=t,url=WILEY,topics=["Allsopp"]) for i,t in enumerate(texts,1)])


def install(stop, *, book=False):
    path = library.location()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY AUTOINCREMENT, record BLOB NOT NULL)")
        return library.save(db, book_record() if book else record(), stop)


INDEX = {normalize(name): i for i, (_, names, _) in enumerate(cards()) for name in names}


def question(command):
    text = normalize(command)
    if text in ("what did you learn from heimdal", "show heimdal topics", "list heimdal topics"):
        return []
    compare = re.fullmatch(r"(?:compare |(?:what is |what's )?the difference between )(.+?) (?:and|with|vs) (.+)", text)
    if compare:
        terms = compare.groups()
    else:
        match = re.fullmatch(r"(?:(?:what is|what are|what's|explain|define|tell me about|how (?:can|do) i (?:recognize|spot|avoid)|how to prevent|ask heimdal) (?:an? )?(.+)|(.+?) (?:na enna|enna))", text)
        if not match:
            return None
        terms = [match[1] or match[2]]
    if all(term in INDEX for term in terms):
        return list(dict.fromkeys(INDEX[t] for t in terms))


def recall(command, stop, ref="", previous=""):
    book = re.fullmatch(r"(?:(?:what did you learn from|show|explain|review|tell me about) )?"
                        r"(?:wil allsopp(?:'s book)?|allsopp|advanced penetration testing|hacking the world's most secure networks)"
                        r"(?: chapter ([1-9]))?", normalize(command).replace("’","'"))
    selection = ([int(book[1])] if book[1] else []) if book else question(command)
    context = re.fullmatch(r"(chapter|topic):(\d{1,2})",previous)
    continuing=False
    if selection is None and ref and context:
        text=normalize(command)
        old=int(context[2])
        if context[1]=="chapter":
            jump=re.fullmatch(r"(?:(?:what|how) about |show |go to )?(?:the )?(?:(next|previous|last) chapter|chapter ([1-9]))",text)
            if jump:
                number=int(jump[2]) if jump[2] else (len(READING) if jump[1]=="last" else old+(1 if jump[1]=="next" else -1))
                book=True
                selection=[number]
        else:
            other=re.fullmatch(r"(what about|how about|compare (?:it|that) (?:with|to)) (.+)",text)
            if other and other[2] in INDEX and 0<=old<len(INDEX):
                selection=([old] if other[1].startswith("compare") else [])+[INDEX[other[2]]]
            elif text in ("how do i prevent it","how can i avoid it","how can i recognize it","what should i do"):
                selection=[old]
        continuing=selection is not None
    if selection is None or not library.location().is_file():
        return None
    expected = book_record() if book else record()
    try:
        with closing(sqlite3.connect(library.location().as_uri()+"?mode=ro", uri=True)) as db:
            for key, doc in library.records(db):
                stop()
                if doc.get("digest") != expected["digest"] or doc.get("title") != expected["title"]:
                    continue
                reference=f"{key}.{doc['digest']}"
                if continuing and reference!=ref:
                    continue
                if book and selection and not 1<=selection[0]<=len(READING):
                    return dict(kind="system",input_kind="library",private=True,verified=False,
                                library_ref=ref,library_query=previous,reply="The Wiley listing covers chapters 1 through 9.")
                if selection and any(i>=len(expected["chunks"]) for i in selection):
                    return None
                if selection:
                    parts = [doc["chunks"][i]["text"] for i in selection]
                    if parts != [expected["chunks"][i]["text"] for i in selection]:
                        return None
                    if book:
                        parts.append(SCOPE)
                elif book:
                    parts = [expected["chunks"][0]["text"], "Ask “Allsopp chapter 1” through “Allsopp chapter 9” for page references and study questions."]
                else:
                    parts = [f"I saved {len(doc['chunks'])} defensive topics in {len(doc['topics'])} groups.",
                             " · ".join(doc["topics"]), "Try asking “Compare phishing and smishing”."]
                source = "Wiley · "+WILEY if book else "Heimdal · "+SOURCE
                reply = "\n\n".join([*parts, f"Library #{key} · {source}"])
                return dict(kind="system", input_kind="library", private=True, verified=True,
                            library_ref=reference,
                            library_query=("chapter:" if book else "topic:")+str(selection[-1] if selection else 0) if selection or book else "",
                            spoken_summary=" ".join(p.split("\nResponse guidance")[0] for p in parts[:2]), reply=reply)
    except (sqlite3.Error, library.ProtectionError, KeyError, ValueError, IndexError):
        return None
