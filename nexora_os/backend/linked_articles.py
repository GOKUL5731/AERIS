"""Read a bounded set of public references from the page the user requested."""
import re
from urllib.parse import urlsplit
from backend import embedded_browser as browser, page_digest as digest
from backend.knowledge.public_fetch import linked_html
from backend.site_navigation import Directory
from backend.research_sources import ERRORS

EXCLUDE=re.compile(r"\b(?:action|buy|register|delete|remove|confirm|activate|order|cart|subscribe|"
                   r"password|logout|login|profile|admin|sign ?(?:up|in|out)|pay|payment|apply|"
                   r"cancel|submit|token|session|auth|edit|new|create|send|reset|private)\b",re.I)


class Article(Directory):
    restricted=False
    start=None
    end=None
    region=None

    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if self.start is None and (tag in ("article","main") or dict(attrs).get("role")=="main"):
            self.start=len(self.text)
            self.region=tag
            self.depth=1
        elif tag==self.region and self.end is None:
            self.depth+=1
        if tag=="input":
            info=dict(attrs)
            if ((info.get("type") or "").lower()=="password" or
                    (info.get("autocomplete") or "").lower() in ("one-time-code","current-password")):
                self.restricted=True
        if tag in {"p","li","h1","h2","h3","h4","tr","div","br","pre","section"}:
            self.text.append("\n")

    def handle_endtag(self,tag):
        super().handle_endtag(tag)
        if tag==self.region and self.end is None:
            self.depth-=1
            if self.depth==0:
                self.end=len(self.text)

    def content(self):
        text="".join(self.text[self.start:self.end]).replace("¶","")
        labels={label for label,_ in self.links}
        return "\n".join(line for line in text.splitlines() if line.strip().casefold() not in labels)


def candidates(url,links,wanted):
    ranked={}
    for label,href in links[:180]:
        target=href.partition("#")[0]
        if target==url or not digest.allowed(target):
            continue
        parsed=urlsplit(target)
        if (parsed.hostname!=urlsplit(url).hostname or not re.fullmatch(r"/[a-zA-Z0-9/_~.-]*",parsed.path)
                or EXCLUDE.search(label+" "+parsed.path.replace("_"," "))):
            continue
        score=3*len(wanted & digest.terms(label))+len(wanted & digest.terms(parsed.path.replace("_"," ")))
        if score:
            ranked[target]=max(ranked.get(target,0),score)
    return sorted(ranked,key=ranked.get,reverse=True)[:3]


def resolve(page,question,stop,signal):
    url,title,text,links=page
    if not question:
        return digest.summarize(page[:3])
    # A table of contents is useful for discovery but is not an answer.
    labels={" ".join(label.casefold().split()) for label,_ in links}
    body="\n".join(line for line in text.splitlines() if " ".join(line.casefold().split()) not in labels)
    report=digest.summarize((url,title,body),question)
    wanted=digest.focus_terms(question)
    def score(item):
        return len(digest.terms(item.summary)&wanted) if item else 0
    if not wanted or score(report)==len(wanted):
        return report
    for index,target in enumerate(candidates(url,links,wanted),1):
        stop()
        signal("research",str(index))
        try:
            article=Article()
            article.feed(linked_html(target))
            article.close()
        except ERRORS:
            continue
        stop()
        if article.restricted:
            continue
        content=article.content()[:browser.PAGE_LIMIT+1]
        found=digest.summarize((target,"".join(article.title),content),question,linked=True)
        if score(found)>score(report):
            report=found
            if score(report)==len(wanted):
                break
    return report
