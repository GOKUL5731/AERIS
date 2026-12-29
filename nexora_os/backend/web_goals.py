"""Read visible choices, compare routes, and prepare event forms in the isolated browser."""
import json
import re
import secrets
import time
from threading import Timer
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

_pending = {}
DAY = r"(?:today|tomorrow|\d{4}-\d\d-\d\d)"


def travel_date(value):
    if value.lower() in ("today","tomorrow"):
        return date.today()+timedelta(days=int(value.lower()=="tomorrow"))
    return date.fromisoformat(value)


class Prompt(str):
    def __new__(cls, text, payload, selection=None):
        obj = super().__new__(cls, text)
        obj.selection=selection
        obj.stage=payload[0]
        obj.ref = secrets.token_hex(16)
        _pending.clear()
        _pending[obj.ref] = (time.monotonic()+600, payload)
        if obj.stage=="form":
            timer=Timer(600,_pending.pop,args=(obj.ref,None))
            timer.daemon=True
            timer.start()
        return obj


class Timetable(str):
    def __new__(cls,text,day,row):
        obj=super().__new__(cls,text)
        obj.selection=(day,row)
        return obj


def speak_train(reply,ok,language):
    tamil=language=="tanglish"
    if not ok:
        return ("Train details verify panna mudiyala. Screen la paarunga." if tamil else
                "I couldn't verify the full search. Check the details on screen.")
    if getattr(reply,"stage","")=="route":
        return ("Enga irundhu enga poganum? Endha naal?" if tamil else
                "Where are you travelling from and to, and on which day?")
    if not getattr(reply,"selection",None):
        return ("Seat availability confirm panna mudiyala." if tamil else
                "I couldn't verify an available seat. The timetable is on screen.")
    day,row=reply.selection
    if row[7]!=3:
        status="R A C" if row[7]==2 else "waitlist"
        return (f"Confirmed seat kidaikkala. {status} options screen la irukku." if tamil else
                f"I only found {status} options, with no confirmed seat. I've shown them on screen.")
    number=" ".join(row[0][:5])
    hour,minute=map(int,row[2].split(":"))
    clock=f"{hour%12 or 12}"+(f" {minute:02}" if minute else "")+(" AM" if hour<12 else " PM")
    when=f"{day:%B} {day.day}"
    fare=row[6][0]
    if tamil:
        month="ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split()[day.month-1]
        from backend.tamil_voice import quantity
        period="நள்ளிரவு" if hour==0 else "காலை" if hour<12 else "மதியம்" if hour<16 else "மாலை" if hour<19 else "இரவு"
        clock=f"{period} {hour%12 or 12} மணி {minute} நிமிடத்துக்கு" if minute else f"{period} {hour%12 or 12} மணிக்கு"
        return f"{month} {quantity(day.day)} அன்று ரயில் நம்பர் {number}, {clock} கிளம்பும். Ticket {fare} rupees. Innum book pannala."
    return f"On {when}, train {number} leaves at {clock}. The listed fare is {fare} rupees. Nothing is booked."


def spoken_followup(text,ref):
    """A follow-up without a wake name can only refine the current train query."""
    item=_pending.get(ref)
    if not item or item[0]<=time.monotonic():
        return None
    kind=item[1][0]
    if kind=="route":
        if not re.fullmatch(r"(?:from )?[a-z]+(?: [a-z]+){0,3} to [a-z]+(?: [a-z]+){0,3}(?: (?:on )?\d{4}-\d\d-\d\d)?[.!?]*",text,re.I):
            return None
        if re.search(r"\b(?:open|register|send|apply|book|find|search|compare|password|email|login|then|please)\b",text,re.I):
            return None
    elif kind!="journey" or re.search(r"\bfrom\b",text,re.I):
        return None
    result=parse(text,ref)
    if result and result[0]=="train" and result[1][1]:
        return result


def parse(text, ref=""):
    text = text.strip().rstrip(".!?")
    from backend import price_compare
    prices=price_compare.parse(text)
    if prices:
        return prices
    mixed=re.fullmatch(r"(?:(naalaiku|nalaiku|naalaikku|innaiku|inniku|tomorrow|today) )?"
                       r"([a-z]+(?: [a-z]+){0,2}?) (?:la irundhu|irundhu|to) ([a-z]+(?: [a-z]+){0,2}?)"
                       r"(?: ku| kku)? (?:(cheapest|fastest|earliest|best|cheap) )?trains? "
                       r"(?:paaru|parunga|sollu|sollunga|kaatu|kaattunga|(?:find|search|check) pannu(?:nga)?)",text,re.I)
    if mixed:
        when,start,end,pref=mixed.groups()
        pref="cheapest" if pref and pref.lower()=="cheap" else (pref or "best")
        text=f"find {pref} trains from {start} to {end}"+(" "+when if when else "")
    text=re.sub(r"^(?:can|could|would) you (?:please )?(?=(?:find|compare|show|search for) )","",text,flags=re.I)
    context=_pending.get(ref)
    if (context and context[1][0] in ("route","journey")) or (not context and re.search(r"\btrains?\b",text,re.I)):
        text=re.sub(r"\b(?:naalaiku|nalaiku|naalaikku|நாளைக்கு|நாளை)$","tomorrow",text,flags=re.I)
        text=re.sub(r"\b(?:innaiku|inniku|இன்று|இன்னைக்கு)$","today",text,flags=re.I)
    spoken=re.fullmatch(r"(?:find |show )?(?:me )?(?:the )?(?:(cheapest|fastest|earliest|best) )?trains? (?:from )?([a-z ]{1,40}) to ([a-z ]{1,40})",text,re.I)
    if spoken and " from " not in text.lower():
        text="find "+((spoken[1]+" ") if spoken[1] else "")+"trains from "+spoken[2]+" to "+spoken[3]
    multi = re.fullmatch(r"(.+?) (?:on |for )?("+DAY+r"(?:,? (?:or |and )?"+DAY+r"){1,2})",text,re.I)
    if multi and re.match(r"^(?:find|compare|show|book|search for) ",text,re.I):
        base=parse(multi[1])
        if base and base[0]=="train" and base[1][1] and not base[1][-1]:
            return "train", (*base[1][:3],tuple(re.findall(DAY,multi[2],re.I)))
    contact = re.match(r"^(?:full name|first name|last name|name|email|phone|city|organization|company|attendance|role|session)\s*[:=]", text, re.I)
    if context:
        expires, payload = context
        if time.monotonic() < expires:
            kind, value = payload
            if kind=="prices":
                query,links=value
                extra=re.fullmatch(r"(?:(?:also compare|add|compare with) )?(https://\S+)",text,re.I)
                if extra:
                    return "prices",(query[0],tuple(dict.fromkeys((*links,extra[1]))))
                if text.casefold() in ("recheck prices","refresh prices","check prices again"):
                    return "prices",query
                option=re.fullmatch(r"open (?:option|listing) ([1-6])",text,re.I)
                if option:
                    index=int(option[1])-1
                    return "listing",links[index] if index<len(links) else ""
            if kind == "journey":
                pref,start,end,when = value
                change = re.fullmatch(r"(?:(?:what|how) about |(?:show|find) (?:me )?)?(?:the )?(?:(cheapest|fastest|earliest|best)(?: one| train)?(?: )?)?(?:(?:on |for )?(today|tomorrow|\d{4}-\d\d-\d\d))?",text,re.I)
                if change and any(change.groups()):
                    return "train", (change[1] or pref,start,end,change[2] or when)
            if kind == "form":
                if text.casefold() in ("cancel","cancel registration","cancel form","stop filling"):
                    return "cancel_form",None
                if contact or text.casefold()=="fill these fields":
                    return "details", (value, text)
                if len(value)==5:
                    _,_,fields,meta,values=value
                    missing=[k for k in meta.get("required",[]) if k not in values]
                    if len(missing)==1 and (any(text.casefold()==v.casefold() for v in meta.get("choices",{}).get(missing[0],[])) or
                            missing[0]=="email" and "@" in text or
                            missing[0]=="phone" and re.fullmatch(r"[\d +()-]+",text)):
                        return "details",(value,missing[0]+": "+text)
            if kind == "choices" and re.fullmatch(r"(?:option )?[1-5]", text, re.I):
                index = int(text[-1])-1
                if index < len(value):
                    return "event", value[index]
            if kind == "route" and re.fullmatch(r"(?:from )?[a-zA-Z ]+ to [a-zA-Z ]+(?: on \d{4}-\d\d-\d\d)?",text,re.I):
                text = "find "+(value+" " if value else "")+"trains from " + re.sub("^from ","",text,flags=re.I)
            if kind == "event" and text.startswith("https://"):
                text = "register me for " + text
    if ref and contact:
        return "expired", None
    train = re.fullmatch(r"(?:find|compare|show|book|search for)(?: me)? (?:the |a |all )?(?:(best|fastest|cheapest|earliest) )?trains?(?: tickets?)?(?: from ([a-z][a-z ]{0,40}?) to ([a-z][a-z ]{0,40}?)(?: (?:on |for )?(today|tomorrow|\d{4}-\d\d-\d\d))?)?", text, re.I)
    if train:
        return "train", train.groups()
    event = re.fullmatch(r"(?:apply for|register(?: me)? for|sign me up for|book (?:a )?tickets? for) (.{1,350})",text,re.I)
    if event:
        return "event", event[1]


def route(text, origin, destination):
    heading = re.search(r"(\d+) Trains? found between (.+?) \(([A-Z]{2,5})\) to (.+?) \(([A-Z]{2,5})\) on (\w+, \d+ \w+ \d{4})", text, re.I)
    if heading and [s.lower() for s in heading.group(2,4)] == [origin.lower(), destination.lower()]:
        return heading


def compare(text, origin, destination, preference, requested):
    heading = route(text,origin,destination)
    if not heading:
        return False, "I couldn't verify the route on the timetable. No booking was made."
    try:
        day = datetime.strptime(heading[6], "%a, %d %b %Y").date()
    except ValueError:
        return False, "I couldn't verify the travel date."
    if requested and day != requested:
        return False, f"The timetable shows {day}, not {requested}. I can't recommend a train for your date from those results."
    return rank(text,origin,destination,preference,day,heading[1])


def dated(run, heading, origin, destination, preference, day, picks=None):
    start,end = heading.group(3,5)
    url = f"https://www.ixigo.com/trains/search-pwa/from/{start}/to/{end}/{day:%d-%m-%Y}"
    ok,msg = run("visit",url)
    if not ok:
        return False,msg,url
    ok,page = run("dated_trains",json.dumps([url]))
    if not ok:
        return False,page,url
    labels = [line.strip() for line in page.splitlines() if line.strip()][:3]
    if (len(labels)!=3 or not labels[0].startswith(start+" - ") or not labels[1].startswith(end+" - ")
            or labels[2].lstrip("0") != f"{day.day} {day:%b, %a}"):
        return False,"I couldn't verify the displayed stations and travel date.",url
    text = re.sub(r"(?m)^(\d{5})(?=[A-Za-z])",r"\1 ",page)
    return (*rank(text,origin,destination,preference,day,None,picks),url)


def rank(text,origin,destination,preference,day,total,picks=None):
    rows = []
    for block in re.split(r"(?m)(?=^\d{5} [^\n]+\n)",text)[1:]:
        name = block.splitlines()[0].strip()
        trip = re.search(r"(\d\d:\d\d)\s+([A-Z]{2,5})\s+(\d+)h (\d+)m\s+(\d\d:\d\d)\s+([A-Z]{2,5})", block)
        if not trip or any(r[0][:5]==name[:5] for r in rows):
            continue
        if (any(int(clock[:2])>23 or int(clock[3:])>59 for clock in (trip[1],trip[5]))
                or len(trip[3])>3 or len(trip[4])>2 or int(trip[4])>59
                or not (int(trip[3]) or int(trip[4]))):
            continue
        # A flattened table can put several classes on one line. Keep each
        # availability label attached to its own price, including empty labels.
        detail = block.split("Frequently Asked")[0]
        fares = list(re.finditer(r"\b([A-Z0-9]{1,3})\s*₹\s*([\d,]+)",detail))
        offers = []
        for i,match in enumerate(fares):
            code,amount = match.groups()
            if not re.fullmatch(r"[1-9]\d{0,6}|[1-9]\d?(?:,\d\d)?,\d{3}|[1-9]\d\d,\d{3}",amount):
                continue
            end = fares[i+1].start() if i+1<len(fares) else len(detail)
            label = detail[match.end():end].strip().partition("\n")[0].strip(" |")
            offers.append((int(amount.replace(",","")),code,label))
        def status(offer):
            label=offer[2].upper()
            if re.fullmatch(r"(?:AVAILABLE|AVL)(?:\s*[1-9]\d*)?",label):
                return 3
            if re.match(r"^RAC\b",label):
                return 2
            if re.match(r"^(?:[A-Z]*WL)\b",label):
                return 1
            return 0
        fare = min(offers,key=lambda o:(-status(o),o[0]),default=None)
        rows.append((name, int(trip[3])*60+int(trip[4]), trip[1], trip[2], trip[5], trip[6], fare, status(fare) if fare else 0))
    if not rows:
        return False, "No readable train times on this page. I couldn't verify a choice."
    priority=max(r[7] for r in rows)
    pool = [r for r in rows if r[7]==priority]
    price = lambda r: r[6][0] if r[6] else float("inf")
    fastest = min(pool,key=lambda r:(r[1],price(r)))
    cheapest = min(pool,key=lambda r:(price(r),r[1]))
    best = {"earliest":min(pool,key=lambda r:(r[2],price(r),r[1])),"cheapest":cheapest}.get(preference,fastest)
    criterion = {"earliest":"earliest departure","cheapest":"lowest observed fare"}.get(preference,"shortest trip")
    if preference=="cheapest" and not best[6]:
        criterion = "shortest trip because no fares were readable"
    def line(r):
        fare = f"₹{r[6][0]} {r[6][1]} {r[6][2][:32]}" if r[6] else "fare unknown"
        return f"{r[0]} · {r[3]} {r[2]} → {r[5]} {r[4]} · {r[1]//60}h {r[1]%60:02}m · {fare}"
    coverage=f"{len(rows)} of {total} listed" if total else f"{len(rows)} visible"
    summary=f"{origin} → {destination} · {day} · checked {coverage} trains on ixigo."
    if priority==0:
        return True,"\n".join([summary,"No verified bookable option. Timetable only.",*[line(r) for r in rows],"Nothing booked."])
    reason = {3:"among options marked available",2:"among RAC options, no confirmed seat verified",
              1:"among waitlisted options"}[priority]
    if picks is not None and priority==3:
        score = {"earliest":(best[2],price(best)), "cheapest":(price(best),best[1])}.get(preference,(best[1],price(best)))
        picks.append((score,day,criterion,line(best),best))
    if any(not row[6] for row in rows):
        summary+=" Some prices were missing. The comparison covers readable fares only."
    lead = "My pick for the " if priority>=2 else "No available seats verified. The "
    lines = [summary,lead+criterion+" "+reason,line(best)]
    if best != fastest:
        lines.append("Fastest · "+line(fastest))
    if cheapest != best and cheapest[6]:
        lines.append("Lowest fare · "+line(cheapest))
    if fastest[1]<cheapest[1] and fastest[6] and cheapest[6] and price(fastest)>price(cheapest):
        lines.append(f"The fastest saves {cheapest[1]-fastest[1]} minutes for ₹{price(fastest)-price(cheapest):,} more than the lowest fare.")
    lines.extend(["Other departures", *[line(r) for r in sorted(rows,key=lambda r:r[2]) if r not in (best,fastest) and (r!=cheapest or not r[6])]])
    if lines[-1]=="Other departures":
        lines.pop()
    return True,Timetable("\n".join(lines)+"\nCheck the date, class and availability before purchasing. Nothing booked.",day,best)


def several_days(run, heading, a, b, pref, dates):
    picks, reports, checked = [], [], 0
    for day in dates:
        ok,msg,url=dated(run,heading,a,b,(pref or "").lower(),day,picks)
        if not ok and (msg=="Browser hidden." or "changed" in msg.lower()):
            return False,msg
        checked+=int(ok)
        reports.append((msg if ok else f"{day} · {msg}")+"\n"+url)
    summary=f"Compared {checked} of {len(dates)} requested dates for {a} → {b}."
    if picks:
        _,day,reason,selection,best=min(picks)
        summary+=f"\nBest available result for the {reason} · {day}\n{selection}"
    else:
        summary+="\nNo option marked available was verified."
    body="\n\n".join([summary,*reports])
    return checked==len(dates),Prompt(body,("journey",(pref,a,b,tuple(d.isoformat() for d in dates))),
                                      (day,best) if picks else None)


def form_prompt(host,token,fields,meta,values,notice=""):
    pending=[k for k in fields if k not in values]
    required=meta.get("required",[])
    lines=[notice] if notice else []
    if values:
        lines.append("Ready to fill on "+host+" · "+", ".join(values)+". Nothing entered yet.")
    else:
        lines.append("On "+host+" I found these empty fields. Reply with labels and values separated by commas.")
    for k in pending:
        choices=meta.get("choices",{}).get(k,[])
        lines.append(k+": "+(" / ".join(choices) if choices else "…")+(" (required)" if k in required else ""))
    lines.append("You can say “fill these fields” to use partial details or “cancel” to discard them. I’ll leave submission for review.")
    prompt=Prompt("\n".join(lines),("form",(host,token,fields,meta,values)))
    prompt.registration=dict(host=host,notice=notice,ready=list(values),
        fields=[dict(label=k,required=k in required,choices=meta.get("choices",{}).get(k,[])) for k in pending])
    return prompt


def execute(task, run, approve, stop=lambda:None, signal=lambda *_:None):
    from backend.embedded_browser import public_address
    from backend.personal_memory import SECRET
    kind, data = task
    _pending.clear()
    if kind=="prices":
        from backend import price_compare
        return price_compare.execute(data,run,stop,signal)
    if kind=="listing":
        if not data:
            return False,"That listing wasn't in the results. Compare prices again."
        return run("visit",data)
    if kind=="cancel_form":
        return True,"Discarded the pending details. No fields filled."
    if kind=="expired":
        return False,"That form request expired. Reopen the event before sharing details."
    if kind == "train":
        pref, start, end, when = data
        if not start:
            return True, Prompt("Where are you travelling from and to? Include a date if needed, e.g. Chennai to Bengaluru tomorrow.", ("route",pref))
        try:
            dates = tuple(dict.fromkeys(travel_date(d) for d in (when if isinstance(when,tuple) else (when,)) if d))
            day = dates[0] if dates else None
        except ValueError:
            return False, "Please use a valid travel date."
        if any(d < date.today() for d in dates):
            return False,"That date has already passed. Choose today or a future date."
        def city(s):
            return {"bangalore":"Bengaluru","madras":"Chennai","bombay":"Mumbai"}.get(s.strip().lower(),s.strip().title())
        a,b = city(start),city(end)
        url = "https://www.ixigo.com/by-train-rail/"+(a+"-to-"+b+"-by-train").replace(" ","-")
        ok,msg = run("visit",url)
        if ok:
            ok,msg = run("timetable")
            if ok:
                heading=route(msg,a,b)
                if len(dates)>1 and heading:
                    return several_days(run,heading,a,b,pref,dates)
                if day and heading:
                    ok,msg,url=dated(run,heading,a,b,(pref or "").lower(),day)
                else:
                    ok,msg = compare(msg,a,b,(pref or "").lower(),day)
        if not ok:
            if msg in ("Browser hidden.","The address changed during this step.") or "changed during" in msg:
                return False,msg
            query = f"{a} to {b} trains timetable "+(str(day) if day else "")
            opened,_ = run("search",query)
            return False,msg+(" I opened a second search for review." if opened else "")
        return ok,Prompt(msg+"\n"+url,("journey",(pref,a,b,day.isoformat() if day else None)),getattr(msg,"selection",None))
    if kind == "details":
        (host,token,fields,meta,previous), text = data
        values = previous.copy()
        entered=set()
        partial=text.casefold()=="fill these fields"
        def retry(message):
            return False,form_prompt(host,token,fields,meta,previous,message)
        for entry in ([] if partial else re.split(r"[,;\n]", text)):
            k, sep, v = entry.replace("=",":",1).partition(":")
            k = k.strip().lower().removeprefix("full ")
            if k=="company":
                k="organization"
            v=v.strip()
            if not sep or k not in fields or k in entered or not 1<=len(v)<=120 or SECRET.search(v) or not v.isprintable():
                return retry("Use only the requested labels and ordinary contact details.")
            if k=="email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",v):
                return retry("Check the email address.")
            if k=="phone" and not re.fullmatch(r"\+?[\d ()-]{5,30}",v):
                return retry("Check the phone number.")
            choices=meta.get("choices",{}).get(k)
            if choices:
                choice=next((option for option in choices if option.casefold()==v.casefold()),None)
                if not choice:
                    return retry("Choose one of the listed options for "+k+".")
                v=choice
            values[k]=v
            entered.add(k)
        if not values:
            return retry("I need at least one value.")
        if not partial and any(k not in values for k in meta.get("required",[])):
            return True,form_prompt(host,token,fields,meta,values)
        if not approve("Fill these details on "+host+"?\n"+"\n".join(k+": "+v for k,v in values.items())+
                       "\nThe site may receive these details immediately. Submission stays with you."):
            return False,"Cancelled. No fields filled."
        return run("populate",json.dumps([token,values]))
    if data.lower() in ("this event","the event","this","an event"):
        kind = "current"
    elif not public_address(data):
        if SECRET.search(data) or not re.fullmatch(r"[\w &'-]{2,100}",data):
            return False,"Please give the public HTTPS registration link."
        ok,results = run("discover",data+" official registration tickets")
        options = [(label,url) for label,url in results if public_address(url)] if ok else []
        options = list(dict.fromkeys(options))[:5]
        if not options:
            return True,Prompt("I couldn't verify a registration link. Paste the event's HTTPS address.",("event",None))
        return True,Prompt("Which event page should I use?\n"+"\n".join(f"{i}. {label} · {urlsplit(url).hostname}" for i,(label,url) in enumerate(options,1)),("choices",[u for _,u in options]))
    else:
        ok,msg = run("visit",data)
        if not ok:
            return ok,msg
    for hop in range(3):
        ok,page = run("survey")
        if not ok:
            return ok,page
        host,token,fields,links,*extra = page
        meta=extra[0] if extra else {}
        if meta.get("ambiguous"):
            return False,"More than one possible registration form is visible. Open the specific registration page and say “apply for this event”."
        if fields:
            return True,form_prompt(host,token,fields,meta,{})
        if len(links)!=1 or hop==2 or not public_address(links[0]):
            if links:
                return True,Prompt("Choose a registration link.\n"+"\n".join(f"{i}. {u}" for i,u in enumerate(links,1)),("choices",links))
            return True,Prompt("I couldn't find a supported form here. Send the registration page's HTTPS link.",("event",None))
        ok,msg = run("visit",links[0])
        if not ok:
            return ok,msg
