"""Read only visible document structure and bind result choices to a specific browser generation."""
import json
import re
import secrets
import time
from urllib.parse import parse_qs, quote_plus, urlsplit

_pending={}
SEARCH = "https://html.duckduckgo.com/html/?q="
SCRIPT=r"""mode=>{
 const visible=e=>{
  if(!e||!e.getClientRects().length||getComputedStyle(e).visibility!=='visible')return false
  for(let node=e;node;node=node.parentElement){
   const style=getComputedStyle(node)
   if(style.opacity==='0'||style.contentVisibility==='hidden'||node.hidden)return false
  }
  return [...e.getClientRects()].some(r=>r.width>0&&r.height>0&&r.right>0&&r.bottom+scrollY>0)
 }
 if([...document.querySelectorAll('input[type=password],input[autocomplete="one-time-code"]')].some(visible))return '[]'
 if(mode==='results'){
  return JSON.stringify([...document.querySelectorAll('a.result__a,a[data-testid="result-title-a"]')]
    .filter(a=>visible(a)&&!a.closest('.result--ad,[data-testid="ad"]')&&a.innerText.trim())
    .slice(0,40).map(a=>[a.innerText.trim().slice(0,180),a.href]))
 }
 if(mode==='facts'){
  const rows=[]
  const tables=[...document.querySelectorAll('table.infobox')].filter(visible)
  const cellText=value=>{
    // innerText flattens powers of ten and squared units. Preserve exponents.
    const copy=value.cloneNode(true)
    // A detached clone loses computed styles. Hidden digits can change the answer.
    const originals=value.querySelectorAll('*')
    let changed=false
    copy.querySelectorAll('*').forEach((el,i)=>{
      const src=originals[i],style=getComputedStyle(src)
      if(src.matches('sup.reference,.mw-ref,script,style,template,[hidden],[aria-hidden=true]')||
         style.display==='none'||style.visibility!=='visible'||style.opacity==='0'||
         style.contentVisibility==='hidden'){
        el.remove()
        changed=true
      }
    })
    if(!changed&&!copy.querySelector('sup'))return value.innerText.trim()
    for(const el of copy.querySelectorAll('sup'))el.replaceWith('^('+el.textContent.trim()+')')
    for(const el of copy.querySelectorAll('br'))el.replaceWith(' ')
    return copy.textContent.trim()
  }
  for(const tr of (tables.length?tables:[...document.querySelectorAll('table')]).flatMap(table=>[...table.rows])){
   const [label,value]=tr.cells
   if(tr.cells.length!==2||!visible(label)||!visible(value)||!label.innerText.trim())continue
   if(label.innerText.length<100&&value.innerText.length<900){
    rows.push([cellText(label),cellText(value)])
   }
   if(rows.length>=200)break
  }
  return JSON.stringify(rows)
 }
 const captions=[]
 for(const label of document.querySelectorAll('figcaption,.thumbcaption,.infobox-caption,[data-testid="caption"]')){
  const container=label.closest('figure,.thumbinner,table,.infobox-image')||label.parentElement
  const img=container?.querySelector('img,svg,video')
  if(!visible(img)||!visible(label)||!label.innerText.trim()||label.innerText.length>1600)continue
  const box=label.getBoundingClientRect()
  captions.push([label.innerText.trim(),(img.getAttribute('alt')||'')+' '+(img.getAttribute('title')||'')+' '+(img.getAttribute('src')||'').split('/').pop().slice(0,140),box.bottom>0&&box.top<innerHeight,!!label.closest('table.infobox')])
  if(captions.length===50)break
 }
 return JSON.stringify(captions)
}"""


def caption(request,items):
    ignored=set("look at the page currently on screen and read exact caption beneath under below photo picture figure image diagram illustration photograph chart graph what is does say tell me show give find quote this that a an of in for from my browser current visible here please can you text to copy out check".split())
    def terms(value):
        return set(re.findall(r"[^\W_]+",value.casefold()))-ignored
    wanted=terms(request)
    matching=[(line,visible,main) for line,alt,visible,main in items if wanted<=terms(line+" "+alt)]
    visible=[line for line,shown,_ in matching if shown]
    if len(visible)==1:
        return True,visible[0]
    primary=[line for line,_,main in matching if main]
    if not visible and wanted and len(primary)==1:
        return True,primary[0]
    if len(matching)==1 and wanted:
        return True,matching[0][0]
    if matching:
        return False,"Several captions match. Which picture do you mean?"
    return False,"I couldn't identify that caption in the current Aeris page. I didn't read other windows."


def results(rows):
    from backend.embedded_browser import public_address
    links=[]
    for label,url in rows:
        if not public_address(url):
            continue
        parsed=urlsplit(url)
        if parsed.hostname in ("duckduckgo.com","html.duckduckgo.com") and parsed.path.rstrip("/")=="/l":
            url=parse_qs(parsed.query).get("uddg",[""])[0]
        if not public_address(url) or len(url)>1600:
            continue
        if not any(link==url for _,link in links):
            links.append((" ".join(label.split()),url))
            if len(links)==10:
                break
    return links


def voice_followup(ref):
    saved=_pending.get(ref)
    return bool(saved and time.monotonic()<saved[4])


def execute(kind,value,ref,run,approve,stop,*,spoken_search=False):
    from backend import site_navigation
    if kind in ("caption","facts"):
        expected=""
        if isinstance(value,tuple):
            expected,value=value
        ok,data=run("page_evidence",kind)
        if not ok:
            return False,data
        if expected and data[2]!=expected:
            return False,"The article changed before I could verify the answer."
        return (caption if kind=="caption" else facts)(value,data[1])
    if kind=="results":
        if not approve("Send this search to DuckDuckGo in Aeris: "+value):
            return False,"Search declined. Nothing sent."
        ok,message=run("visit",SEARCH+quote_plus(value))
        if not ok:
            return False,message
        ok,data=run("page_evidence","results")
        if not ok:
            return False,data
        generation,rows,final=data
        url=urlsplit(final)
        links=results(rows)
        if url.hostname not in ("html.duckduckgo.com","duckduckgo.com") or parse_qs(url.query).get("q")!=[value] or not links:
            return False,"The search page opened, but I couldn't verify results for this query."
        token=secrets.token_hex(16)
        _pending.clear()
        now=time.monotonic()
        _pending[token]=(now+300,generation,links,final,now+30 if spoken_search else 0)
        message=Listing("\n".join(f"{i}. {name} ({urlsplit(link).hostname})" for i,(name,link) in enumerate(links,1)))
        message.token=token
        return True,message
    saved=_pending.get(ref)
    if not saved or saved[0]<=time.monotonic():
        return False,"I need the results of a recent search in this Aeris conversation. Nothing opened."
    _,generation,links,final,_=saved
    index=int(value)-1
    if not 0<=index<len(links):
        return False,"That result isn't in the list. Nothing opened."
    label,url=links[index]
    if not site_navigation.direct(url):
        return False,"This result isn't a direct public page. Open it manually after checking the address."
    if not approve("Open result "+value+" at "+url):
        return False,"Opening the result was declined."
    stop()
    ok,data=run("page_evidence","results")
    if not ok or data[0]!=generation or data[2]!=final or results(data[1])!=links:
        return False,"The results changed. Nothing opened. Search again."
    if _pending.get(ref) is not saved or saved[0]<=time.monotonic():
        return False,"The search expired or was replaced. Nothing opened."
    _pending.pop(ref,None)
    ok,message=run("result_visit",json.dumps([generation,final,url,links,index]))
    return ok,message


class Listing(str):
    pass

def facts(request,rows):
    """Match complete table labels, retaining source precision and units."""
    from decimal import Decimal
    def normal(s):
        return " ".join(re.findall(r"[^\W_]+",s.casefold()))
    query=normal(request)
    aliases={"satellites":["moons","natural satellites"],"population":["number of inhabitants"],
             "born":["birth"],"died":["death"]}
    if re.search(r"\b(?:life dates|lifespan)\b",query):
        query+=" born died"
    requested_dates=set()
    if re.search(r"\b(?:born|birth)\b",query):
        requested_dates.add("born")
    if re.search(r"\b(?:died|death)\b",query):
        requested_dates.add("died")
    matched={}
    for label,raw in rows:
        key=normal(label)
        if not key or len(key)<3:
            continue
        for term in [key]+aliases.get(key,[]):
            hit=re.search(r"\b"+re.escape(term)+r"\b",query)
            if not hit:
                continue
            clean=" ".join(re.sub(r"\[[\d a-z]+\]","",raw).split())
            if key in requested_dates and not re.search(r"\b(?:where|place|location|city)\b",query):
                month=r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
                date=re.search(rf"(?:\d{{1,2}} {month} \d{{4}}|{month} \d{{1,2}},? \d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})",clean,re.I)
                if not date:
                    continue
                clean=date[0]
            if not clean or len(clean)>260:
                continue
            matched.setdefault(hit.span(),set()).add((" ".join(label.split()),clean))
    chosen=[]
    instruction=[]
    cursor=0
    for span,options in sorted(matched.items()):
        if any(a<=span[0] and b>=span[1] and (a,b)!=span for a,b in matched):
            continue
        if len(options)!=1:
            return False,"More than one table row matched. Please specify the field."
        instruction.extend([query[cursor:span[0]],f"@{len(chosen)}"])
        cursor=span[1]
        chosen.append(next(iter(options)))
    if requested_dates-{normal(k) for k,_ in chosen}:
        return False,"I couldn't verify all the requested dates in the current page's table."
    if not chosen:
        return False,"I couldn't verify those fields in a table on the current page."
    answer=[k+" — "+v for k,v in chosen]
    # Keep operand order, but exclude words like "total" in matched labels.
    operation="".join(instruction)+query[cursor:]
    plus=re.search(r"\b(?:sum|add|total)\b",operation)
    minus=re.search(r"\b(?:difference|subtract|minus|gap)\b",operation)
    if plus and minus:
        return False,"Please request one table calculation at a time."
    if plus or minus:
        values=[]
        for _,value in chosen:
            clean=re.sub(r"(?<=\d),(?=\d{3}\b)","",value)
            unit_pattern=r"[a-zA-Z%]+(?:[²³]|\^\([23]\))?"
            m=re.fullmatch(rf"(-?\d+(?:\.\d+)?)\s*({unit_pattern})?(?: \((\d+(?:\.\d+)?)[–-](\d+(?:\.\d+)?)\s*({unit_pattern})\))?",clean)
            if not m or (m[5] and m[5]!=m[2]):
                return False,"I couldn't verify a single comparable measurement for each field."
            values.append((Decimal(m[1]),m[2],m[3],m[4]))
        if len(values)!=2 or values[0][1]!=values[1][1]:
            return False,"I need two comparable fields with matching units."
        a,b=values
        unit=" "+a[1] if a[1] else ""
        if plus:
            line="Sum — "+format(a[0]+b[0],",f")+unit
        else:
            delta=a[0]-b[0]
            directed=True
            if re.search(r"\bsubtract (?:the )?@0 from (?:the )?@1\b",operation):
                delta=-delta
            elif re.search(r"@0 minus (?:the )?@1\b",operation):
                pass
            elif " minus " in f" {operation} " or re.search(r"\bsubtract\b.*\bfrom\b",operation):
                return False,"I couldn't verify the subtraction order for those fields."
            else:
                directed=False
                delta=abs(delta)
            line="Difference — "+format(delta,",f")+unit
            if not directed and a[2] and b[2]:
                widest=max(Decimal(a[3]),Decimal(b[3]))-min(Decimal(a[2]),Decimal(b[2]))
                line+=". Outer range endpoints differ by "+format(widest,",f")+unit+"."
        answer.append(line)
    count=re.search(r"\b(two|three|four|five|six|[2-6]) (?:bullet|point)",query)
    if count and len(answer)!=(int(count[1]) if count[1].isdigit() else "two three four five six".split().index(count[1])+2):
        return False,"I couldn't verify enough distinct fields for the requested format."
    return True,"\n".join("- "+line for line in answer)
