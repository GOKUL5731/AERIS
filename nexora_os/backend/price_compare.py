"""Compare published single-product offers. Never treat search snippets as prices."""
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser
import json
import re
import time
from urllib.parse import parse_qs, urlsplit
import httpx

from backend.knowledge.public_fetch import product_page
from backend.personal_memory import SECRET
from backend.research_sources import ERRORS


class SearchLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag!="a" or "result__a" not in (attrs.get("class") or "").split():
            return
        url=attrs.get("href") or ""
        parsed=urlsplit(url)
        if parsed.hostname=="duckduckgo.com" and parsed.path=="/l/":
            url=parse_qs(parsed.query).get("uddg",[""])[0]
        self.links.append(url)


def alternative(topic,refine=False):
    # An independent public index supplies candidate URLs only.
    with httpx.stream("GET","https://html.duckduckgo.com/html/",
                      params={"q":f'"{topic}" buy price online' if refine else f'"{topic}" buy inurl:product'},
                      headers={"User-Agent":"AerisDesktop/1.0"},timeout=5,trust_env=False) as response:
        if response.status_code!=200:
            return []
        raw=bytearray()
        for chunk in response.iter_bytes(16384):
            raw.extend(chunk)
            if len(raw)>512*1024:
                return []
        parser=SearchLinks()
        parser.feed(raw.decode("utf8","replace"))
        return parser.links


def parse(text):
    m=re.fullmatch(r"(?:compare (?:the )?prices?(?: (?:for|of|on))?|find (?:me )?(?:the )?(?:lowest price|best price|cheapest deal) (?:for|on)) (.+)",text,re.I)
    if not m:
        return None
    topic,sep,links=m[1].partition(" https://")
    if topic.startswith("https://"):
        links,topic,sep=m[1][8:],"",True
    urls=re.split(r"(?:,\s*(?:and )?|\s+(?:and |vs |with )?)","https://"+links) if sep else []
    return "prices",(topic.strip(),tuple(dict.fromkeys(urls)))


class Products(HTMLParser):
    def __init__(self):
        super().__init__()
        self.collect=False
        self.items=[]

    def handle_starttag(self,tag,attrs):
        if tag=="script":
            self.collect=(dict(attrs).get("type") or "").lower().strip()=="application/ld+json"

    def handle_endtag(self,tag):
        if tag=="script":
            self.collect=False

    def handle_data(self,data):
        if self.collect and len(data)<=524288:
            try:
                root=json.loads(data,parse_float=Decimal)
            except (ValueError,RecursionError):
                return
            nodes=root if isinstance(root,list) else [root]
            for node in nodes:
                if isinstance(node,dict):
                    graph=node.get("@graph")
                    for obj in graph if isinstance(graph,list) else [node]:
                        if isinstance(obj,dict) and obj.get("@type")=="Product":
                            self.items.append(obj)


def words(name):
    return tuple(re.findall(r"\w+|[+]",name.casefold()))


@dataclass(frozen=True)
class Offer:
    url:str
    title:str
    currency:str
    price:Decimal
    stock:str
    gtin:str
    brand:str
    mpn:str

    @property
    def host(self):
        return urlsplit(self.url).hostname.removeprefix("www.")


def read(url):
    from backend.embedded_browser import public_address
    final,html=product_page(url)
    if not public_address(final):
        raise ValueError("invalid destination")
    p=Products()
    p.feed(html)
    p.close()
    product,=p.items
    title=" ".join(unescape(product["name"]).split())
    if not title.isprintable() or not 1<=len(title)<=140 or "://" in title:
        raise ValueError("invalid name")
    obj=product["offers"]
    if isinstance(obj,list):
        obj,=obj
    if obj["@type"]!="Offer" or obj.get("eligibleQuantity") or obj.get("priceSpecification"):
        raise ValueError("not a simple offer")
    condition=obj.get("itemCondition") or product.get("itemCondition")
    if condition and condition.split("/")[-1]!="NewCondition":
        raise ValueError("non-new item")
    if obj.get("priceValidUntil") and date.fromisoformat(obj["priceValidUntil"][:10])<date.today():
        raise ValueError("expired price")
    price=str(obj["price"])
    currency=obj["priceCurrency"]
    if not re.fullmatch(r"[A-Z]{3}",currency) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,4})?",price) or Decimal(price)<=0:
        raise ValueError("bad price")
    stock=(obj.get("availability") or "").split("/")[-1] or "Unknown"
    brand=product.get("brand","")
    if isinstance(brand,dict):
        brand=brand.get("name","")
    gtin=next((str(product[k]) for k in ("gtin","gtin13","gtin12","gtin14","gtin8") if product.get(k)),"")
    if gtin and not re.fullmatch(r"\d{8}|\d{12,14}",gtin):
        raise ValueError("bad identifier")
    return Offer(final,title,currency,Decimal(price),stock,gtin.zfill(14) if gtin else "",
                 brand.casefold(),str(product.get("mpn") or "").casefold())


def compare(rows):
    if len(rows)<2:
        return "I need two matching listings from different sites to compare prices."
    if len({r.currency for r in rows})>1:
        return "Different currencies. I haven't converted them or ranked the prices."
    for key in ("gtin","brand","mpn"):
        if len({getattr(r,key) for r in rows if getattr(r,key)})>1:
            return "The product identifiers or brands differ. Check the variants before choosing."
    exact=all(r.gtin for r in rows) or all(r.brand and r.mpn for r in rows)
    if not exact and len({r.title.casefold() for r in rows})>1:
        return "The names differ and I couldn't confirm the same model. Check the variants."
    ready=[r for r in rows if r.stock=="InStock"]
    if len(ready)<2:
        return "Fewer than two sites reported this item in stock. I can't recommend a seller."
    low,second=sorted(ready,key=lambda r:r.price)[:2]
    reason="Matching identifiers." if exact else "Matched by title only. Check the exact variant."
    if low.price==second.price:
        return f"Lowest in-stock listed price is tied at {low.currency} {low.price}. {reason}"
    return f"Lowest in-stock listing: {low.host} at {low.currency} {low.price}. That's {low.currency} {second.price-low.price} below the next in-stock listing. {reason}"


def execute(query,run,stop,signal):
    from backend.embedded_browser import public_address
    from backend.web_goals import Prompt
    topic,urls=query
    def allowed(u):
        return public_address(u) and len(u)<=500 and not re.search(r"[?#]|/(?:checkout|cart|login|logout|account|delete|confirm|order)(?:/|$)",u,re.I) and not SECRET.search(u)
    if topic and (not re.fullmatch(r"[\w +./'-]{2,110}",topic) or SECRET.search(topic) or
                  re.search(r"\b(?:my|private|account|contact|phone number|credit card|address)\b|[0-9]{10,}",topic,re.I)):
        return False,"Give only a public product name and model."
    if urls and (not 2<=len(urls)<=6 or not all(map(allowed,urls))):
        return False,"Give two to six different direct HTTPS product links without tracking parameters."
    if not urls:
        if not words(topic):
            return False,"Which product and model should I compare?"
        ok,results=run("discover",topic+" price in stock")
        hosts=set()
        candidates=[]
        def add(url):
            if allowed(url):
                host=urlsplit(url).hostname.removeprefix("www.")
                if host not in hosts:
                    hosts.add(host)
                    candidates.append(url)
        for _,url in results if ok else []:
            add(url)
        if not ok and results in ("Browser hidden.","The address changed during this step."):
            return False,"Stopped when the browser changed."
        urls=tuple(candidates[:6])
    signal("research","0")
    stop()
    pool=ThreadPoolExecutor(max_workers=4)
    rows=[]
    count=0
    deadline=time.monotonic()+22
    try:
        for attempt in range(3):
            stop()
            if attempt:
                if query[1] or sum(r.stock=="InStock" for r in rows)>=2 or count>=10 or time.monotonic()>=deadline-5:
                    break
                candidates.clear()
                try:
                    for url in alternative(topic,refine=attempt==2):
                        add(url)
                except ERRORS:
                    continue
                stop()
                urls=tuple(candidates[:min(5,10-count)])
            if not urls:
                continue
            jobs=[pool.submit(read,url) for url in urls]
            count+=len(jobs)
            until=min(deadline,time.monotonic()+10)
            while time.monotonic()<until and wait(jobs,timeout=.15).not_done:
                stop()
            for job in jobs:
                stop()
                if not job.done():
                    job.cancel()
                    continue
                try:
                    offer=job.result()
                except ERRORS:
                    continue
                if (allowed(offer.url) and set(words(topic))<=set(words(offer.title)) and
                        all(r.host!=offer.host for r in rows) and len(rows)<6):
                    rows.append(offer)
                    signal("research",str(len(rows)))
            if len(rows)>=6:
                break
    finally:
        pool.shutdown(wait=False,cancel_futures=True)
    if not count:
        return False,"I couldn't find direct product pages. Give two direct product links to compare."
    if not rows:
        return False,f"No comparable single-product prices found on {count} pages. Try direct links for the same model."
    summary=compare(rows)
    stamp=datetime.now().astimezone().strftime("Checked %d %b %Y, %H:%M %Z")+f" · {len(rows)} of {count} pages usable"
    lines=[summary,stamp]
    cards=[]
    for i,r in enumerate(rows,1):
        stock={"InStock":"in stock","OutOfStock":"out of stock","SoldOut":"sold out","PreOrder":"preorder"}.get(r.stock,"stock unconfirmed")
        lines.append(f"{i}. {r.title} · {r.currency} {r.price} · {stock}\n{r.url}")
        cards.append(dict(title=r.title,host=r.host,price=f"{r.currency} {r.price}",stock=stock,url=r.url))
    note="Seller data only. Shipping, taxes and checkout totals are unverified."
    if len(rows)<6:
        note+=" Paste another direct product link to include it."
    lines.append(note+" Say “open option 1” or “recheck prices”.")
    reply=Prompt("\n".join(lines),("prices",(query,tuple(r.url for r in rows))))
    reply.summary=summary
    reply.prices=dict(summary=summary,stamp=stamp,note=note,offers=cards)
    return len(rows)>=2,reply

