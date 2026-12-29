"""A local research team with a single reviewed public query and a new desktop file."""
from contextlib import closing
from dataclasses import asdict,dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
from uuid import uuid4

from backend.agents.registry import AgentRegistry, AgentSpec
from backend.core.event_bus import EventBus
from backend.learning.research_store import ResearchStore
from backend import live_skills, research_sources as sources

REQUEST = re.compile(
    r"(?:research|investigate|look up|compare) (.+?)(?:,? (?:and |then )?compare (?:them|the results|the sources))?"
    r",? (?:and then |then |and )?(?:(?:create|write|prepare|make|generate) (?:me )?(?:a |an |the )?"
    r"(?:comparison |technical |research )?(?:(word|docx|powerpoint|pptx|pdf) )?(?:report|presentation|deck),? (?:and then |then |and )?)?"
    r"(?:save|export|write|put) (?:(?:it|the results) as (?:a )?(word|docx|powerpoint|pptx|pdf)(?: report)?|it|(?:the |a )?(?:comparison |research |technical )?(?:(word|docx|powerpoint|pptx|pdf)(?: report| presentation| deck)?|report|presentation|deck)|the results)"
    r" (?:to|on|onto) (?:my |the )?desktop", re.I)
FRAMEWORKS = {
    "PyTorch":"pytorch/pytorch", "TensorFlow":"tensorflow/tensorflow",
    "Keras":"keras-team/keras", "JAX":"jax-ml/jax", "Transformers":"huggingface/transformers",
}


def parse_request(text):
    match = REQUEST.fullmatch(text.strip().rstrip(" .!?"))
    if not match:
        return None
    topic = match[1].strip()
    selection=framework_set(topic)
    if selection and "," in topic:
        topic=" and ".join(selection)
    if re.search(r"\b(?:never|don't|avoid|without|do not|then)\b", topic, re.I):
        raise ValueError("Give the public topic and the desktop report request separately from other actions.")
    validate_topic(topic)
    fmt=(match[3] or match[4] or match[2] or "").lower()
    if not fmt and re.search(r"\b(?:deck|presentation)\b",text[match.end(1):],re.I):
        fmt="pptx"
    return topic,("pdf" if fmt=="pdf" else "docx" if fmt in ("word","docx") else "pptx" if fmt else "txt")


def validate_topic(topic):
    if "/" in topic:
        if len(topic)>150 or sources.SECRET.search(topic) or not framework_set(topic):
            raise ValueError("Specify two to five public GitHub projects as owner/repo, without URLs or credentials.")
    else:
        sources.requests_for("research",topic)


def pdf_evidence(data,items):
    """Confirm that the conversion retained each cited source address."""
    from io import BytesIO
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        pages=PdfReader(BytesIO(data)).pages
        text="".join("".join(page.extract_text().split()) for page in pages)
        return bool(items) and all(item.url in text for item in items)
    except (PdfReadError,ValueError,KeyError,TypeError,OSError):
        return False


def parse(text):
    request=parse_request(text)
    return request[0] if request else None


def target_dir():
    from win32com.shell import shell, shellcon
    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))


def framework_set(topic):
    plain = re.sub(r"^(?:the )?(?:latest |current |newest |recent )?", "", topic, flags=re.I)
    if re.fullmatch(r"(?:AI|ML|machine learning|deep learning) frameworks?",plain,re.I):
        return FRAMEWORKS
    plain=re.sub(r"^(?:github (?:repos|repositories|projects) |releases (?:for|of) )","",plain,flags=re.I)
    parts=re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|vs\.?|versus|with)\s+",plain,flags=re.I)
    selected=[name.lower() for name in parts]
    if (2<=len(parts)<=5 and len(set(selected))==len(parts)
            and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}",name) for name in parts)):
        return {part:part for part in parts}
    names = {name.lower():name for name in FRAMEWORKS}
    if len(set(selected))>=2 and all(name in names for name in selected):
        return {names[n]:FRAMEWORKS[names[n]] for n in selected}
    return {}


@dataclass(frozen=True)
class Release(sources.Source):
    stars: int | None
    license_id: str
    description: str


def release(name, repo):
    row = sources.get_json(f"https://api.github.com/repos/{repo}/releases/latest")
    tag = row["tag_name"]
    url = row["html_url"]
    if (row.get("draft") or row.get("prerelease") or not re.fullmatch(r"[\w.+-]{1,64}",tag)
            or url != f"https://github.com/{repo}/releases/tag/{tag}"):
        raise ValueError("Release metadata did not match the project.")
    stamp = datetime.strptime(row["published_at"],"%Y-%m-%dT%H:%M:%SZ").date()
    note = sources.clean(row.get("body"),320)
    note = re.sub(r"https?://\S+", "", note).strip("# *-")
    stars,license_id,description=None,"Unknown",""
    api=f"https://api.github.com/repos/{repo}"
    try:
        info=sources.get_json(api)
        count=info["stargazers_count"]
        if (info["full_name"].casefold()!=repo.casefold() or info.get("private") is not False
                or type(count) is not int or count<0):
            raise ValueError
        spdx=(info.get("license") or {}).get("spdx_id")
        if isinstance(spdx,str) and re.fullmatch(r"[A-Za-z0-9.+-]{1,40}",spdx) and spdx!="NOASSERTION":
            license_id=spdx
        description=sources.clean(info.get("description"),145)
        stars=count
    except sources.ERRORS:
        pass
    excerpt=f"{tag} published {stamp.isoformat()}. {note}".strip()
    if stars is not None:
        excerpt+=f"\nRepository snapshot · {stars:,} stars · SPDX {license_id}\n{description}\n{api}"
    return Release(name,url,excerpt,"GitHub latest stable release",stars,license_id,description)


def collect(topic,stop,progress):
    selected = framework_set(topic)
    found, issues = [], []
    if selected:
        for name,repo in selected.items():
            stop()
            try:
                item=release(name,repo)
                found.append(item)
                if isinstance(item,Release) and item.stars is None:
                    issues.append(name+" repository details unavailable")
            except sources.ERRORS:
                issues.append(name+" release unavailable")
            progress(len(found))
    else:
        for job in sources.requests_for("research",topic):
            rows, missed = sources.gather([job],stop)
            issues.extend(missed)
            for item in rows:
                if not any(item.url==prev.url or item.excerpt.casefold()==prev.excerpt.casefold()
                           or item.title.casefold()==prev.title.casefold() for prev in found):
                    found.append(item)
            progress(len(found))
    return {"ok":len(found)>=2,"sources":found,"issues":issues,"releases":bool(selected)}


def previous_releases(store,topic):
    wanted=framework_set(topic)
    if not wanted:
        return None
    for row in store.list():
        question=row["question"]
        if (row["state"]!="READY" or not row["owner_approved"] or not question.startswith("Research report ")
                or framework_set(question.removeprefix("Research report "))!=wanted):
            continue
        tags={}
        for item in row["sources"]:
            name=item.get("title")
            match=re.match(r"([\w.+-]{1,64}) published \d{4}-\d{2}-\d{2}\.",item.get("excerpt",""))
            if name in wanted and match and item["url"]==f"https://github.com/{wanted[name]}/releases/tag/{match[1]}":
                tags[name]=(match[1],item["url"])
        if tags:
            return datetime.fromtimestamp(row["updated_at"],timezone.utc),tags


def compare(topic,data,stop):
    items=data["sources"]
    if not data["releases"]:
        text=sources.comparison(items,topic,stop)
        from backend.source_agreement import compare as check_sources
        matched,checks=check_sources(items,data.get("pages",()),stop=stop)
        if len(set(re.findall(r"\[(\d+)\]",text)))<2:
            return {"ok":True,"text":checks} if matched else {"ok":False}
        return {"ok":True,"text":text+"\n\n"+checks}
    dates=[]
    for i,item in enumerate(items,1):
        tag,_,date,*_=item.excerpt.split()
        dates.append((datetime.fromisoformat(date.rstrip(".")),item.title,tag,i))
    dates.sort(reverse=True)
    span=(dates[0][0]-dates[-1][0]).days
    lines=["Stable releases from the selected projects, newest publication first",
           "Published (UTC)    Project            Release"]
    for day,name,tag,index in dates:
        lines.append(f"{day:%Y-%m-%d}         {name:18} {tag} [{index}]")
    lines.extend(["",f"Publication dates span {span} days across {len(items)} projects.",
                  "Each project uses its own version scheme. Release dates do not measure speed or quality.",
                  "Scope is the latest stable release reported by GitHub for each project, excluding previews."])
    profiles=[(i,item) for i,item in enumerate(items,1) if getattr(item,"stars",None) is not None]
    if profiles:
        lines.extend(["","Repository comparison · stars measure GitHub interest, not technical fit"])
        for i,item in sorted(profiles,key=lambda pair:-pair[1].stars):
            lines.append(f"{item.title} [{i}] · {item.stars:,} stars · {item.license_id} · {item.description or 'No project description'}")
    if data.get("previous"):
        when,tags=data["previous"]
        lines.extend(["",f"Changes since the saved report of {when:%Y-%m-%d %H:%M} UTC"])
        for _,name,tag,i in dates:
            before=tags.get(name)
            change=("No earlier observation" if not before else "Same release tag" if before[0]==tag
                    else f"{before[0]} → {tag} · earlier release {before[1]}")
            lines.append(f"{name} [{i}] · {change}")
        for name in tags.keys()-{item.title for item in items}:
            lines.append(f"{name} · no current observation, change unknown")
    return {"ok":True,"text":"\n".join(lines)}


def compose(topic,data,comparison):
    items=data["sources"]
    blocks=[topic, "Retrieved "+datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),comparison]
    if data["issues"]:
        blocks.append("Coverage limits\n"+"\n".join(data["issues"]))
    blocks.append("Evidence and links")
    for i,item in enumerate(items,1):
        blocks.append(f"[{i}] {item.title} · {item.origin}\n{item.url}\n{item.excerpt}")
    return {"ok":True,"report":"\n\n".join(blocks)+"\n"}


def run(topic,stop,fmt="txt"):
    from backend.presence import signal
    validate_topic(topic)
    stop()
    folder=target_dir()
    if not folder.is_dir():
        raise OSError("Windows Desktop unavailable")
    live_skills.DB.parent.mkdir(parents=True,exist_ok=True)
    agents=AgentRegistry(EventBus(history_limit=0))
    with closing(ResearchStore(live_skills.DB.with_name("live_research.db"))) as store:
        ref=store.create("Research report "+topic,owner_approved=True)["id"]
        path=None
        def stage(name,n):
            signal(name,str(n))
        def assign(name,worker,payload):
            stop()
            spec=AgentSpec(name,name.replace("_"," "),[name],
                           ["public_sources"] if name=="research" else [],[],permissions=["read"],
                           model="aeris-local-report")
            agent=agents.create_agent(spec,worker=lambda msg:worker(msg["payload"]))
            return agents.run_agent(agent["agent_id"],dict(task_id=ref,sender="planner",
                receiver=agent["agent_id"],message_type="task_assignment",payload=payload,status="pending"))
        def blocked(message):
            store.complete(ref,message,state="BLOCKED")
            signal("failure","unverified")
            return message
        try:
            previous=previous_releases(store,topic)
            stage("research",0)
            data=assign("research",lambda p:collect(p["topic"],stop,lambda count:stage("research",count)),{"topic":topic})
            for item in data["sources"]:
                if not store.add_source(ref,asdict(item))["ok"]:
                    raise ValueError("Source storage failed")
            if not data["ok"]:
                return blocked("I couldn't retrieve two distinct sources to compare. No report saved.")
            n=len(data["sources"])
            data["previous"]=previous
            stage("comparison",n)
            result=assign("comparison",lambda p:compare(topic,p,stop),data)
            if not result["ok"]:
                return blocked("The comparison lacked usable citations. No report saved.")
            stage("document",n)
            report=assign("document",lambda p:compose(topic,data,p["text"]),result)["report"]
            if any(item.url not in report or item.excerpt not in report for item in data["sources"]):
                raise ValueError("Missing evidence")
            stop()
            stage("saving",n)
            if fmt not in ("txt","docx","pptx","pdf"):
                return blocked("Unsupported report format.")
            dest=folder/f"Aeris research {datetime.now():%Y-%m-%d} {uuid4().hex[:8]}.{fmt}"
            content=report.encode("utf-8")
            if fmt!="txt":
                from backend import research_office
                from backend.embedded_browser import BrowserReport
                limits=data["issues"] or ["The comparison covers only the cited sources available at retrieval time."]
                document=BrowserReport(report,topic,data["sources"],result["text"],limits,report.splitlines()[2])
                source_fmt="docx" if fmt=="pdf" else fmt
                content=(research_office.word if source_fmt=="docx" else research_office.deck)(document)
                if not research_office.verified(content,source_fmt,document):
                    return blocked("The exported report lacked source evidence. No report saved.")
                if fmt=="pdf":
                    from backend import office_export
                    try:
                        content,details=office_export.render_pdf(content,"docx",stop,signal)
                        if not pdf_evidence(content,data["sources"]):
                            return blocked("I couldn't verify every source link in the PDF. No report saved.")
                    except office_export.ExportError as exc:
                        return blocked(f"PDF conversion failed. {exc}")
            stop()
            with dest.open("xb") as stream:
                path=dest
                stream.write(content)
            stage("verification",n)
            stop()
            if path.read_bytes()!=content:
                return blocked(f"The file did not match the report. Check {path} before using it.")
            summary=f"I compared {n} sources and verified the saved report on your Desktop."
            saved=store.complete(ref,report,state="READY")
            if not saved["ok"] or store.get(ref)["result"]!=report:
                return blocked(f"The file was verified at {path}, but I couldn't confirm the research history.")
            signal("verification","verified")
            response=sources.ResearchResult(summary+f"\n{path}\n\n"+report,save=ref)
            if fmt=="pdf":
                response.pdf_token=office_export.register_pdf(path,content,details)
                response.pdf_previews=details["previews"]
            return response
        except Exception:
            message="Research interrupted."
            if path:
                message+=f" Check the new file at {path} before using it."
            store.complete(ref,message,state="BLOCKED")
            raise
