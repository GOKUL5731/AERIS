"""Resume Windows and browser steps without replaying prior actions."""
from dataclasses import dataclass, replace
import re
import secrets
import threading
import time

from fastapi import HTTPException
from backend import live_apps, site_navigation, browser_choice, workflow_progress
from backend.live_skills import plan

SUPPORTED={"health","briefing","note","task","reminder","list tasks","list notes","list reminders",
           "open","installed","apps","windows","firewall"}
_lock=threading.Lock()
_pending={}


@dataclass(frozen=True)
class Sequence:
    steps: tuple
    done: tuple=()
    pending: str=""
    opened: bool=False
    report_ref: str=""
    spoken: str=""
    library_choices: tuple=()
    recipe: str=""
    planner: str=""
    output_folder: str=""
    pdf_token: str=""
    pdf_previews: tuple=()
    workbook_ref: str=""
    table_ready: bool=False
    missing_cell: str=""
    partial_row: tuple=()

    def progress(self,state):
        total=len(self.steps)
        info=dict(total=total,verified=len(self.done),app=min(total,len(self.done)+1),
                  apps=total,state=state,checking=False)
        item=workflow_progress.turn.get()
        if item is not None:
            item["workflow"]=info
        return info

    def result(self,message="",question=None):
        state="waiting" if question else "completed" if len(self.done)==len(self.steps) else "stopped"
        info=self.progress(state)
        record=dict(kind="system",private=True,input_kind="browser",workflow=info,browser_open=self.opened)
        if self.workbook_ref:
            from backend.workbook_register import has_rows
            record.update(workbook_ref=self.workbook_ref,workbook_has_rows=has_rows(self.workbook_ref))
        if self.table_ready:
            from backend.table_questions import controls
            record["table"]=controls()
        if question:
            token="chain-"+secrets.token_hex(16)
            now=time.monotonic()
            with _lock:
                for key,(deadline,_) in list(_pending.items()):
                    if deadline<=now or len(_pending)>=16:
                        del _pending[key]
                _pending[token]=(now+180,self)
            title=f"Step {info['app']} of {info['total']} · "+question["reply"].splitlines()[0]
            return dict(record,reply=title,choice=token,choices=question.get("choices",[]),
                        spoken_summary=question.get("spoken_summary",title))
        lines=[f"{i}. {s}" for i,s in enumerate(self.done,1)]
        if self.report_ref:
            record["browser_ref"]=self.report_ref
        if self.pdf_token:
            record.update(pdf_token=self.pdf_token,pdf_previews=list(self.pdf_previews))
        if message:
            lines.append(f"Stopped at step {info['app']}. "+message)
        return dict(record,verified=state=="completed",reply="\n".join(lines),
                    spoken_summary=f"I completed {len(self.done)} of {len(self.steps)} steps. "+message)


_NAV_START=re.compile(r"^(?:(?:can|could|would) you )?(?:please )?(?:"+site_navigation.NAV+r"|get me to|i (?:need|want|would like)|i'm looking for|i am looking for)\s",re.I)
_NEXT_ACTION=re.compile(
    r",?\s+and\s+(?=(?:add (?:a )?(?:task|note)|remind me|list (?:my )?(?:tasks|notes|reminders)|"
    r"show my (?:tasks|notes|reminders)|open|launch|visit|take me to|go to|check (?:the )?system health)\b)",re.I)


def clauses(text,office=False):
    # Only split "and" after navigation, never within a note, reminder or task.
    separator=r"(?:,?\s+(?:and )?then|[,.;]\s+(?:after that|next up)),?\s+"
    if office:
        for part in re.split(separator,text,flags=re.I):
            if re.match(r"^(?:please )?(?:add|save|make|create|write|set) (?:a )?(?:task|note|reminder)\b",part,re.I):
                yield part
                continue
            split_at=r",\s+(?=(?:calculate (?:the )?(?:grand )?total|(?:create|generate|prepare|make) (?:a )?(?:word report|powerpoint|slides))\b)"
            for chunk in re.split(split_at,part,flags=re.I):
                yield from clauses(chunk)
        return
    for clause in re.split(separator,text,flags=re.I):
        while _NAV_START.match(clause) and (boundary:=_NEXT_ACTION.search(clause)):
            first=clause[:boundary.start()]
            if not (site_navigation.resolve(first) or re.search(r"\b(?:where|log in|sign in)\b",first,re.I)):
                break
            yield first
            clause=clause[boundary.end():]
        yield clause


def parse(text,*,workbook_ref="",office=False):
    from backend import page_digest,embedded_browser,app_purpose
    text=" ".join(text.split())
    parts=list(clauses(text,office))
    # Expand paired outputs only in research and export clauses, never in a task title.
    dual=r"\b(?P<first>"+page_digest.OUTPUT+r") and (?:a )?(?P<other>"+page_digest.DOCUMENT+r"|notes?)[.!?]*$"
    expanded=[]
    for part in parts:
        if (not office and re.match(r"^(?:please )?(?:open|visit|go to|read|summari[sz]e|give me|show me|tell me|check|answer|find out|save|write|export|put) ",part,re.I)
                and (pair:=re.search(dual,part,re.I))):
            expanded.extend((part[:pair.end("first")],"save the summary as "+pair["other"]))
        else:
            expanded.append(part)
    parts=expanded
    if len(parts)==1:
        if digest:=page_digest.parse(text):
            return Sequence(digest)
        return
    if len(parts)>10:
        return
    steps=[]
    mixed=False
    have_book=bool(workbook_ref)
    uses_book=False
    has_report=can_save=False
    while parts:
        part=parts.pop(0)
        if office:
            from backend import workbook_register,expense_workbook
            action=workbook_register.parse(part,have_book)
            if action:
                if action[0] in {"history","forget","versions","open"}:
                    return
                if action[0]=="create" and expense_workbook.parse(part):
                    return
                if action[0] in {"create","resume"}:
                    have_book=True
                if action[0]=="brief" and not action[1]:
                    have_book=False
                steps.append(("workbook",action))
                mixed=uses_book=True
                can_save=False
                continue
        tool=app_purpose.resolve(part)
        if tool:
            steps.append(("choose_app",tool) if isinstance(tool,str) else tool)
            mixed=True
            can_save=False
            continue
        # Group the read and its question before interpreting individual app actions.
        digest=page_digest.parse(part)
        if not digest and parts and (re.match(page_digest.SUMMARY+"|"+page_digest.ASK,parts[0],re.I)
                                     or re.fullmatch(page_digest.OUTPUT,parts[0].rstrip(".!?"),re.I)):
            digest=page_digest.parse(part+" then "+parts[0])
            if digest:
                parts.pop(0)
        if digest:
            steps.extend(digest)
            mixed=has_report=can_save=True
            continue
        if can_save and (save:=re.fullmatch(page_digest.OUTPUT,part.rstrip(".!?"),re.I)):
            fmt=page_digest.output_format(save[1])
            steps.append(("save_digest",fmt))
            continue
        if _NAV_START.match(part):
            site=site_navigation.resolve(part)
            if not site and embedded_browser.available.is_set():
                site=site_navigation.interpret(part)
            if site:
                steps.append(site)
                mixed=True
                can_save=False
                continue
        try:
            single=plan(part)
        except ValueError:
            return
        if len(single)!=1 or single[0].kind not in SUPPORTED:
            return
        step=single[0]
        if step.kind=="installed":
            if not site_navigation.public_name(step.value):
                return
            mixed=True
            can_save=False
        steps.append(step)
    if office and not uses_book:
        return
    if mixed and len(steps)<=(10 if has_report or uses_book else 5):
        return Sequence(tuple(steps),workbook_ref=workbook_ref)


def office_request(command,ref):
    """Reserve whole workbook sequences before a row parser can consume subsequent commands."""
    if not re.search(r"\bthen\b|[,.;]\s+(?:after that|next up|calculate|generate|prepare|make|create)\b",command,re.I):
        return False
    from backend import workbook_register
    parts=list(clauses(command,True))
    return len(parts)>1 and any(workbook_register.parse(part,ref) for part in parts)


def resolve_answer(text):
    from backend import app_purpose
    from backend.live_skills import APPS,Step
    name=re.sub(r"^(?:open|use|launch|choose) (?:the )?","",text)
    if name in APPS:
        return Step("open",name)
    if not re.fullmatch(r"[\w +()-]{1,60}",name) or live_apps.BLOCKED.search(name):
        return
    chosen=app_purpose.resolve("open "+name)
    if chosen and not isinstance(chosen,str):
        return chosen
    if live_apps.installed_identity(name):
        return Step("installed",name)


def resume(token):
    with _lock:
        entry=_pending.pop(token,None)
    if entry and entry[0]>time.monotonic():
        return entry[1]


def run(seq,body,source,destination):
    from backend import presence as pc
    if not seq:
        return dict(kind="system",private=True,verified=False,reply="That sequence expired. No further steps ran.")
    answer=body.text.casefold().strip(" .!?")
    if not seq.output_folder:
        seq=replace(seq,output_folder="desktop" if re.search(r"\bdesktop\b",answer) else "auto")
    if seq.pending and answer in {"cancel","stop","never mind","nevermind","no","vendam","வேண்டாம்"}:
        return seq.result("Cancelled. No further steps ran.")
    from backend import page_digest,embedded_browser
    pages=[]
    report=None
    interpretation=""
    while len(seq.done)<len(seq.steps):
        pc.check_stop()
        seq.progress("running")
        step=seq.steps[len(seq.done)]
        waiting=seq.pending
        task=step if isinstance(step,tuple) else None
        try:
            if task and task[0]=="choose_app":
                picked=resolve_answer(answer) if waiting=="app" else None
                if not picked:
                    return replace(seq,pending="app").result(question=dict(reply=task[1],choices=[]))
                index=len(seq.done)
                seq=replace(seq,steps=seq.steps[:index]+(picked,)+seq.steps[index+1:],pending="")
                continue
            if waiting=="website":
                if answer not in {"1","one","yes","yes please","website","the website","open website","open the website",
                                  "no, the website","use the website","go ahead","ok","okay","aama","seri"}:
                    return seq.result(question=dict(reply=f"Use the website for {step.value}?",choices=["Open website"]))
                task=("site",step.value)
            if task and task[0]=="workbook":
                from backend import workbook_register,table_questions
                action=("select",waiting,body.text) if waiting.startswith("book-") else task[1]
                if waiting=="row":
                    corrected=re.sub(r"^add row:?\s+","",body.text.strip(),flags=re.I)
                    if seq.missing_cell and "," not in corrected:
                        value=re.sub(r"^(?:the )?"+re.escape(seq.missing_cell)+r"(?: is|:)?\s+","",corrected,flags=re.I)
                        if re.fullmatch(r"-?\d{1,12}(?:\.\d\d?)?",value):
                            corrected=task[1][1]+", "+value
                    if re.search(r"\bthen\b",corrected,re.I) or "," not in corrected:
                        return seq.result(question=dict(reply="Say just the corrected comma-separated row, or cancel."))
                    action=("row",corrected)
                if not pc.desktop.acquire(False):
                    return seq.result("The desktop is busy. No further steps ran.")
                try:
                    try:
                        if action[0]=="named":
                            from backend import workbook_fields
                            layout=workbook_register.current(seq.workbook_ref).layout
                            if not layout:
                                return seq.result("Enter spending items directly in the Expenses sheet.")
                            values=seq.partial_row or workbook_fields.assign(layout,action)
                            if waiting=="field":
                                try:
                                    values=workbook_fields.complete(layout.columns,values,body.text)
                                except ValueError as err:
                                    return seq.result(question=dict(reply=str(err)+" Or say cancel."))
                            if "" in values:
                                field=layout.columns[values.index("")]
                                return replace(seq,pending="field",partial_row=values).result(
                                    question=dict(reply=f"What is the {field} for {action[1] or 'this entry'}?"))
                            action=("row",", ".join(values))
                        output=workbook_register.run(action,seq.workbook_ref,pc.check_stop,pc.signal)
                    except ValueError as err:
                        if action[0]=="row" and str(err).startswith("Enter one comma"):
                            layout=workbook_register.current(seq.workbook_ref).layout
                            cells=task[1][1].split(",")
                            if layout and len(cells)==len(layout.columns)-1 and all(c.strip() for c in cells):
                                field=layout.columns[-1]
                                return replace(seq,pending="row",missing_cell=field).result(question=dict(
                                    reply=f"What is the {field}? Give the number or enter the full corrected row."))
                        if action[0]=="row" and str(err).startswith(("Enter one comma","Both inputs","Each entry","Use a valid calendar")):
                            return replace(seq,pending="row").result(question=dict(reply=str(err)+" Enter the corrected row or cancel."))
                        return seq.result(str(err))
                    except OSError:
                        return seq.result("The workbook operation could not be verified. Check Exports before retrying.")
                    if output.get("choice"):
                        return replace(seq,pending=output["choice"]).result(question=output)
                    if not output.get("verified"):
                        return seq.result(output["reply"])
                    if action[0]!="brief":
                        table_questions.forget()
                    seq=replace(seq,workbook_ref=output["workbook_ref"],table_ready=action[0]=="brief")
                    reply=output["reply"]
                    pc.audit(source,"workbook_register","verified")
                finally:
                    pc.desktop.release()
            elif task and task[0]=="library_research":
                from backend.learned_documents import for_export
                selector,expected=task[1],None
                if seq.library_choices:
                    value=re.sub(r"^(?:the |option |number )+","",answer)
                    number=browser_choice.spoken_number(value)
                    if value.startswith("#"):
                        number=next((i for i,row in enumerate(seq.library_choices,1) if value=="#"+str(row[0])),None)
                    if not number or number>len(seq.library_choices):
                        return seq.result(question=dict(reply="Choose a listed option or cancel.",
                                                       choices=[row[2] for row in seq.library_choices]))
                    key,expected,_=seq.library_choices[number-1]
                    selector=f"research #{key}"
                try:
                    saved=for_export(selector,pc.check_stop,expected)
                except ValueError as error:
                    return seq.result(str(error))
                if isinstance(saved,tuple):
                    return replace(seq,pending="library",library_choices=saved).result(question=dict(
                        reply="Which saved research should I use?",choices=[row[2] for row in saved],
                        spoken_summary=f"I found {len(saved)} matches. Choose an option number or cancel."))
                seq=replace(seq,report_ref=saved["browser_ref"],library_choices=())
                reply=saved["reply"].splitlines()[0]+" · Saved excerpts, not checked against live pages."
            elif task and task[0]=="digest":
                pc.signal("research","1")
                from backend import linked_articles
                report=linked_articles.resolve(pages.pop(),task[1],pc.check_stop,pc.signal) if len(pages)==1 else None
                if report is None:
                    if task[1]:
                        return seq.result("I couldn't find a matching passage in the pages I could read. Nothing saved.")
                    return seq.result("I couldn't find enough readable article text. Nothing saved.")
                reply=str(report)
                interpretation=""
                if task[1] and seq.planner!="offline":
                    pc.check_stop()
                    try:
                        interpretation=embedded_browser.grounded_answer(
                            ["[1] "+report.items[0].title+"\n"+report.summary],task[1],body,pc.answer)
                    except HTTPException as exc:
                        if exc.status_code not in (409,429,503):
                            raise
                        interpretation=""
                    pc.check_stop()
                    if interpretation:
                        reply="Local interpretation · unverified\n"+interpretation+"\n\n"+reply
                spoken=("The page suggests "+interpretation.split(" [1]")[0] if interpretation else report.summary[:600])
                seq=replace(seq,report_ref=embedded_browser.remember(report),spoken=spoken)
            elif task and task[0]=="source_extract":
                from backend import page_outcome
                try:
                    original=embedded_browser.saved_report(seq.report_ref)
                    report=page_outcome.extract(original,*task[1],pc.check_stop)
                except ValueError as exc:
                    return seq.result(str(exc))
                ref=embedded_browser.remember(report,derived_from=seq.report_ref)
                if not ref:
                    return seq.result("The earlier capture expired. Nothing saved.")
                seq=replace(seq,report_ref=ref)
                reply=f"Selected {len(report.items)} "+("source" if len(report.items)==1 else "sources")+" from the earlier capture."
            elif task and task[0]=="save_digest":
                try:
                    report=embedded_browser.saved_report(seq.report_ref)
                except ValueError:
                    return replace(seq,report_ref="").result("That source expired. I didn't save a different report.")
                from backend.research_office import DestinationUnavailable,RecoveredExport
                options=["Retry Desktop","Save in Aeris Exports"]
                if waiting=="export_folder":
                    if answer in {"1","one","first","retry","retry desktop","desktop","try again"}:
                        seq=replace(seq,output_folder="desktop")
                    elif answer in {"2","two","second","exports","aeris exports","save in aeris exports","use exports"}:
                        seq=replace(seq,output_folder="exports")
                    else:
                        return seq.result(question=dict(reply="Choose a save location or cancel.",choices=options))
                kwargs={} if task[1]=="note" else {"destination":seq.output_folder}
                ok,reply=page_digest.save(report,task[1],pc.check_stop,pc.signal,**kwargs)
                if isinstance(reply,DestinationUnavailable):
                    pc.audit(source,"page_digest","unavailable")
                    title={"docx":"Word","pptx":"PowerPoint","pdf":"PDF"}[task[1]]
                    return replace(seq,pending="export_folder").result(question=dict(
                        reply=f"{reply} Where should I save {title} and any remaining Office files?",choices=options))
                pc.audit(source,"page_digest","verified" if ok else "unverified")
                if not ok:
                    return seq.result(reply)
                if isinstance(reply,RecoveredExport):
                    seq=replace(seq,output_folder="exports",spoken=seq.spoken+" The Desktop was unavailable. I used Aeris Exports.")
                if task[1]=="pdf":
                    seq=replace(seq,pdf_token=reply.pdf_token,pdf_previews=tuple(reply.pdf_previews))
                seq=replace(seq,spoken=(seq.spoken+" I saved the source text as "+{"note":"a note","docx":"a Word document","pptx":"a presentation","pdf":"a PDF"}[task[1]]+".").strip())
            elif task or waiting.startswith("portal-"):
                following=seq.steps[len(seq.done)+1:][:1]
                capture=bool(following and isinstance(following[0],tuple) and following[0][0]=="digest")
                result=destination(body.model_copy(update={"choice":waiting}),None if waiting.startswith("portal-") else task,
                                   capture_into=pages if capture else None)
                if result.get("choice"):
                    return replace(seq,pending=result["choice"]).result(question=result)
                if not result.get("verified"):
                    return seq.result(result["reply"])
                reply=result["reply"]
                seq=replace(seq,opened=True)
                if result.get("verified_site") and isinstance(step,tuple) and step[0]=="site_name":
                    index=len(seq.done)
                    seq=replace(seq,steps=seq.steps[:index]+(("site",result["verified_site"]),)+seq.steps[index+1:])
            elif step.kind=="installed" and live_apps.absent(step.value):
                if not pc.desktop.acquire(False):
                    return seq.result("The desktop is busy.")
                try:
                    result=pc.missing_app(step,source,reuse=True)
                finally:
                    pc.desktop.release()
                if not result or not result.get("verified"):
                    prompt=result["reply"] if result else f"Use the website for {step.value}?"
                    return replace(seq,pending="website").result(question=dict(reply=prompt,choices=["Open website"]))
                reply=result["reply"]
                seq=replace(seq,opened=True)
            else:
                profile=None
                if step.kind=="open" and step.value=="chrome":
                    if waiting and "forget" in answer:
                        return seq.result("I didn’t change your Chrome preferences.")
                    profile=browser_choice.dialog(body.text if waiting else "open chrome",waiting,False,origin=(source,None))
                    if waiting and not profile:
                        return seq.result("I couldn’t identify that Chrome profile. I left Chrome alone.")
                    if profile and "choice" in profile:
                        return replace(seq,pending=profile["choice"]).result(question=profile)
                    if profile and "reply" in profile:
                        return seq.result(profile["reply"])
                completed=[]
                reply=pc.perform([step],source,chrome=profile,completed=completed)
                if not completed:
                    return seq.result(reply.get("reply","No further steps ran.") if isinstance(reply,dict) else str(reply))
            seq=replace(seq,done=seq.done+(str(reply),),pending="",missing_cell="",partial_row=())
        except HTTPException as exc:
            if exc.status_code!=409:
                raise
            return seq.result(str(exc.detail))
    result=seq.result()
    if result.get("verified") and seq.planner!="routine":
        from backend.live_routines import browser_draft
        if draft:=browser_draft(seq.steps):
            result["routine_draft"]=draft
    if seq.recipe and result.get("verified"):
        from backend import live_learning,live_skills
        live_learning.record(live_skills.Step("page_recipe",seq.recipe),True,source)
        if seq.planner=="learned":
            result["reply"]+="\nReused a verified procedure with the current source."
        elif seq.planner=="offline":
            result["reply"]+="\nThe model was unavailable. I used the source passages directly."
    if seq.spoken:
        result["spoken_summary"]=seq.spoken+(" "+result["spoken_summary"] if any(not isinstance(s,tuple) for s in seq.steps) else "")
    return result
