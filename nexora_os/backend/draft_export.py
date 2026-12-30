"""Export the contents of a verified Aeris Notepad draft without reading unrelated windows."""
from io import BytesIO
import re
import uuid
from dataclasses import dataclass

from backend import notepad_file,office_export,live_files

FORMAT=r"(?:a |an )?(?:word(?: document| file)?|docx|pdf(?: file)?)"
REQUEST=re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:now )?(?:save|convert|export|turn) "
    r"(?:it|that|this|(?:this|that|the|my) (?:notepad )?(?:draft|note|document)) "
    r"(?:to|as|into) ("+FORMAT+r"(?: and "+FORMAT+r")?)( (?:to|on) (?:my |the )?desktop)?[.!?]*",re.I)


@dataclass(frozen=True)
class WritingRequest:
    brief: str
    formats: str
    desktop: bool
    notepad: bool


def writing_request(command):
    from backend.live_keyboard import composition
    if not re.search(r"\b(?:word|pdf|docx)\b",command,re.I):
        return
    if re.search(r'["“”]|://|\b(?:using|from) (?:this|my|the|these|that|those)\b',command,re.I):
        return
    text=re.sub(r"^i (?:need|want|would like) (?:a|an) ","create a ",command.rstrip(".!?"),flags=re.I)
    text=re.sub(r"^((?:(?:can|could|would) you )?(?:please )?)make\b",r"\1create",text,flags=re.I)
    location=re.search(r" (?:on|to) (?:my |the )?desktop$",text,re.I)
    if location:
        text=text[:location.start()]
    formats=r"("+FORMAT+r"(?: and "+FORMAT+r")?)"
    suffix=re.fullmatch(r"(.+?)(?:,? (?:and then|and|then) (?:save|export|convert)(?: it| this| the draft)? (?:as|to)| as| in) "+formats,text,re.I)
    if suffix:
        instruction,output=suffix.groups()
    else:
        prefix=re.fullmatch(r"((?:(?:can|could|would) you )?(?:please )?(?:write|draft|compose|prepare|create|make)(?: me)?) "+
                            formats+r" (.+)",text,re.I)
        if not prefix:
            return
        output=prefix[2]
        instruction=prefix[1]+" "+prefix[3]
    use_editor=bool(re.search(r"\bnotepad\b",instruction,re.I))
    brief=composition(instruction if use_editor else instruction+" in Notepad")
    if brief:
        brief=re.sub(r"^me ","",brief,flags=re.I)
    if not brief or re.search(r"\b(?:then|also|instead|without|except|not|don't|never|nor|or)\b",brief,re.I):
        return
    return WritingRequest(brief,output.lower(),bool(location),use_editor)


def word_data(text):
    from aeris_office import word
    from docx import Document
    output=BytesIO()
    word(text,output,literal=True)
    data=output.getvalue()
    actual="\n".join(p.text for p in Document(BytesIO(data)).paragraphs)
    if actual!=text:
        raise office_export.ExportError("The Word text didn't match the draft. Nothing saved.")
    return data


def export(key,match,stop,signal):
    result=dict(kind="system",input_kind="office",private=True,silent=True,verified=False)
    window,text=notepad_file.previous_text(key,stop)
    if not window:
        return dict(result,reply=text)
    return publish(text,match[1].lower(),bool(match[2]),stop,signal,window)


def write(request,body,stop,signal):
    from backend import live_keyboard,live_apps
    failed=dict(kind="system",input_kind="office",private=True,silent=True,verified=False)
    ok,text=live_keyboard.generate_draft(request.brief,body,stop)
    if not ok:
        return dict(failed,reply=text)
    window=None
    if request.notepad:
        ok,reply=live_keyboard.draft(text,stop,multiline=True)
        if not ok or not isinstance(reply,live_apps.WindowResult):
            return dict(failed,reply=reply if not ok else "I couldn't verify the new window. Nothing exported.")
        window=reply.window
    return publish(text,request.formats,request.desktop,stop,signal,window)


def publish(text,formats,desktop,stop,signal,window=None,*,title="Aeris draft",check_source=None):
    from backend import desktop_research,live_apps
    result=dict(kind="system",input_kind="office",private=True,silent=True,verified=False)
    stop()
    if check_source:
        check_source()
    signal("document")
    data=word_data(text)
    pdf_error=""
    if "pdf" in formats:
        try:
            pdf,details=office_export.render_pdf(data,"docx",stop,signal)
        except office_export.ExportError as exc:
            if "word" not in formats and "docx" not in formats:
                raise
            pdf_error=str(exc)
    target=desktop_research.target_dir() if desktop else office_export.exports_folder()
    live_files.folder(target)
    stop()
    if check_source:
        check_source()
    def current():
        return not window or (window.current() and notepad_file.editor_matches(window.target.hwnd,text) and window.current())
    if not current():
        return dict(result,reply="The draft changed during conversion. Nothing saved.")
    signal("saving")
    paths=[]
    word=None
    token=None
    try:
        if "word" in formats or "docx" in formats:
            word=target/f"{title}-{uuid.uuid4().hex[:10]}.docx"
            identity=office_export.save_copy(word,data,stop)
            paths.append(str(word))
        if "pdf" in formats and not pdf_error:
            path,token=office_export.publish_pdf(target,title,pdf,details,stop)
            paths.append(str(path))
        if word and token:
            office_export.verify_copy(word,data,identity)
        if check_source:
            check_source()
        if not current():
            raise office_export.ExportError("The draft changed during export.")
        if pdf_error:
            return dict(result,reply="Saved and verified "+paths[0]+"\nPDF export failed. "+pdf_error)
        if token:
            result.update(pdf_token=token,pdf_previews=details["previews"])
    except (OSError,office_export.ExportError,live_files.FileIssue) as exc:
        if token:
            office_export._exports.pop(token,None)
        message=str(exc) if isinstance(exc,office_export.ExportError) else "I couldn't verify every export. Check the folder before retrying."
        if paths:
            message+="\nFiles written before verification finished:\n"+"\n".join(paths)
        return dict(result,reply=message)
    signal("verification","verified")
    message="Saved and verified "+str(len(paths))+" "+("copy" if len(paths)==1 else "copies")+"."
    if window:
        message+=" The Notepad draft is unchanged."
    message+="\n"+"\n".join(paths)
    return dict(result,verified=True,reply=live_apps.WindowResult(message,"notepad",window) if window else message)
