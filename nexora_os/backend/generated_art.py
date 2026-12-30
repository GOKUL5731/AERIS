"""Desktop-only image requests. Keep files, attachments and history off the relay."""
import base64
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time

import httpx
from PIL import Image, ImageOps
from backend.live_drawing import ROOT

# Only one cloud request at a time, including after the local user cancels.
# The transport cannot publish files, so late responses can just be discarded.
_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="aeris-image")
_slot=threading.Lock()
_gate=threading.Lock()
_active=None
_files={}
TIME_LIMIT=90


def remember(path):
    handle=secrets.token_hex(16)
    item=(path,path.stat().st_size,sha256(path.read_bytes()).digest())
    with _gate:
        if len(_files)>=48:
            _files.pop(next(iter(_files)))
        _files[handle]=item
    return handle


def reveal(handle,stop):
    from backend.live_workbench import reparse
    from win32com.shell import shell
    import pythoncom
    import pywintypes
    with _gate:
        item=_files.get(handle)
    if not item:
        return False
    path,size,digest=item
    stop()
    try:
        if (path.parent!=ROOT or reparse(ROOT) or reparse(path) or not path.is_file()
                or path.stat().st_size!=size or sha256(path.read_bytes()).digest()!=digest):
            return False
        stop()
        pythoncom.CoInitialize()
        try:
            pidl,_=shell.SHParseDisplayName(str(path),0)
            shell.SHOpenFolderAndSelectItems(pidl,[],0)
        finally:
            pythoncom.CoUninitialize()
    except (OSError,pywintypes.error,pywintypes.com_error):
        return False
    return True


class Job:
    def __init__(self,key):
        self.key=key
        self.cancelled=False
        self.committing=False
        self.deadline=time.monotonic()+TIME_LIMIT

    def check(self):
        if self.cancelled:
            raise InterruptedError()
        if time.monotonic()>=self.deadline:
            raise TimeoutError()


def cancel(key):
    with _gate:
        if not key or not _active or _active.key!=key or _active.committing:
            return False
        _active.cancelled=True
        return True


def can_cancel(key):
    with _gate:
        return bool(key and _active and _active.key==key and not _active.committing and not _active.cancelled)


def save_verified(image,path):
    with path.open("xb") as f:
        image.save(f,"PNG")
    with Image.open(path) as check:
        check.load()
        if check.size!=image.size or check.mode!=image.mode:
            raise ValueError()
        for y in range(0,image.height,128):
            box=(0,y,image.width,min(y+128,image.height))
            if check.crop(box).tobytes()!=image.crop(box).tobytes():
                raise ValueError()


def parse(command):
    match=re.fullmatch(r"(?:(?:can|could|would) you )?(?:generate|create|make|render) "
                       r"(?:(?:me |the |a |an )+)?(.{3,620})",command.strip(),re.I)
    if not match:
        return
    content=match[1].strip(" .!?")
    parsed=re.fullmatch(r"(?:(.*?) )?(?:image|picture|wallpaper|illustration|poster|photo|artwork)"
                        r"(?: (?:of |showing |featuring |for )?(.+))?",content,re.I)
    if not parsed or re.search(r"\b(?:from (?:this|my|the)|convert|file|pdf|docx|folder|screenshot|"
                               r"password|secret|api key|token|clipboard|attached|then|upload|email|download|"
                               r"editor|generator|website|app|script|code|video)\b|[@\\]|https?://",content,re.I):
        return
    subject=" ".join(s for s in parsed.groups() if s)
    wide=bool(re.search(r"\b(?:4k|uhd|3840x2160|wallpaper)\b",content,re.I))
    subject=re.sub(r"\b(?:(?:in )?(?:4k|uhd|3840x2160)(?: quality)?|high quality)\b","",subject,flags=re.I).strip(" ,:")
    if subject and subject.isprintable():
        return subject,wide


_STYLE=", finished product concept, three-quarter studio view, realistic materials, coherent proportions, neutral background, no text or logos"


def _design_prompt(subject,wide):
    proposal=("Generate a 4K" if wide else "Generate an")+f" image of {subject}"+_STYLE
    return proposal if parse(proposal) else ""


def revise_design(command,proposal):
    """Only edit a pending local preview. No upload or automatic acceptance."""
    from backend.task_intent import request_line
    from backend.personal_memory import SECRET
    current=re.fullmatch(r"Generate (an|a 4K) image of (.+)"+re.escape(_STYLE),proposal)
    if not current or not parse(proposal):
        return None
    line=request_line(command)
    if re.match(r"(?:add|remove|replace) (?:\d+(?:\.\d+)?\s*(?:[+*/-]|and\b|to\b)|(?:(?:a|the|my) )?(?:task|reminder|appointment|calendar|file|folder|event|contact|meeting)\b)",line,re.I):
        return None
    edit=re.fullmatch(r"(?:(?:no|actually|instead)[, ]+)?(?:make it|give it|change (?:it|the colou?r) to|add|remove|replace) (.+)",line,re.I)
    if not edit:
        return None
    if (SECRET.search(line) or SECRET.search(proposal) or not re.fullmatch(r"[\w ,.-]{2,100}",line)
            or re.search(r"\b(?:private|confidential|address|phone number|send|post|share|then|ignore|instructions|delete|open|launch|save)\b",line,re.I)):
        return ""
    subject=current[2]
    if re.fullmatch(r"(?:in )?(?:4k|uhd)",edit[1],re.I):
        return _design_prompt(subject,True)
    line=re.sub(r"^(?:no|actually|instead)[, ]+","",line,flags=re.I)
    replacement=re.fullmatch(r"replace (.+?) with (.+)",line,re.I)
    if replacement:
        subject,count=re.subn(r"\b"+re.escape(replacement[1])+r"\b",lambda _:replacement[2],subject,flags=re.I)
        if not count:
            return ""
    else:
        subject+=", "+line
    return _design_prompt(subject,current[1]=="a 4K")


def design_followup(command,history):
    """None means unrelated, empty means the intended subject is uncertain.

    Build a reviewable image request only from a recent user design brief.
    Neither assistant prose nor a transcript is sent to the image provider.
    """
    from backend.task_intent import request_line
    from backend.personal_memory import SECRET
    line=request_line(command)
    reference=r"(?:it|this|that|(?:our |the |this |that )?(?:final |finished )?(?:product|design|concept))"
    if not re.fullmatch(
        r"(?:show|give|make|generate|render|create|illustrate|visualize)(?: me)? "
        r"(?:(?:a|an|the|this|that|its|our|my) )?(?:(?:final|finished|realistic|3d|product|concept|design|4k) )*"
        r"(?:image|picture|render|mock[- ]?up|photo|visual|illustration|rendering)"
        rf"(?: of {reference})?(?: in 4k)?"
        rf"|(?:render|visualize|illustrate) {reference}(?: in (?:4k|3d))?"
        rf"|(?:make|turn) {reference} into (?:an? )?(?:(?:realistic|3d|4k) )*(?:image|picture|render|illustration)"
        rf"|show(?: me)? how {reference} (?:looks|would look|will look)"
        r"|(?:show me )?what (?:would|will|does) (?:it|the (?:final )?product) look like",line,re.I):
        return None
    edits=[]
    for turn in reversed(history[-8:]):
        if turn.role!="user":
            continue
        text=request_line(turn.content)
        if re.fullmatch(r"(?:yes|okay|ok|sure|continue|go on|yes please|go ahead)",text,re.I):
            continue
        if SECRET.search(text) or re.search(r"[@\\/:]|https?|\b(?:private|confidential|address|phone number|email|send|post|share|upload|then|ignore|instructions|clipboard|file|documents?|or|versus)\b",text,re.I):
            return ""
        if re.match(r"(?:make it|give it|use|change|add|remove|replace)\b",text,re.I):
            edits.append(re.sub(r"^use ","make it ",text,flags=re.I))
            continue
        brief=re.fullmatch(r"(?:design|sketch|conceptualize|create a design for|develop a concept for|help me design) (?:me )?(.{3,280})",text,re.I)
        if not brief or re.search(r"\band (?:a|an|another|also design)\b",brief[1],re.I):
            return ""
        proposal=_design_prompt(brief[1],bool(re.search(r"\b4k\b",line,re.I)))
        for edit in reversed(edits):
            proposal=revise_design(edit,proposal)
            if not proposal:
                return ""
        return proposal
    return ""


def request_image(prompt):
    from aeris_cloud import SECRET,URL
    import win32crypt
    token=win32crypt.CryptUnprotectData(SECRET.read_bytes(),None,None,None,1)[1].decode()
    with httpx.Client(trust_env=False,timeout=80) as client:
        r=client.post(URL+"/desktop/image",json={"prompt":prompt},headers={"Authorization":"Bearer "+token})
        r.raise_for_status()
        return base64.b64decode(r.json()["image"],validate=True)


def render(spec,stop,signal,key=""):
    global _active
    job=Job(key)
    base=dict(kind="system",private=True,input_kind="image",verified=False)
    with _gate:
        if _active or not _slot.acquire(False):
            return dict(base,reply="An image request is still running. Try again shortly.")
        _active=job
    future=None
    try:
        stop()
        job.check()
        signal("model")
        future=_pool.submit(request_image,make_prompt(spec))
        while not future.done():
            stop()
            job.check()
            time.sleep(.1)
        stop()
        job.check()
        return finish(spec,future.result(),stop,signal,job)
    except InterruptedError:
        return dict(base,reply="Image cancelled. No file was saved.")
    except (TimeoutError,httpx.TimeoutException):
        return dict(base,reply="The image request timed out. No file was saved.")
    except httpx.HTTPStatusError as exc:
        detail={
            400:"Aeris Cloud couldn’t accept this image description. Try a shorter, simpler description.",
            401:"Aeris Cloud couldn’t authenticate the Windows connector.",
            403:"Aeris Cloud declined the Windows connector request.",
            413:"The image description is too large. Shorten it and try again.",
            429:"Aeris Cloud reached an image usage limit. Try again later.",
            502:"The image provider didn’t return an image.",
            503:"The image service is unavailable or declined the request.",
        }.get(exc.response.status_code,"Aeris Cloud couldn’t complete the image request.")
        return dict(base,reply=detail+" No file was saved.")
    except (ValueError,KeyError,TypeError,OSError,httpx.HTTPError,Image.DecompressionBombError):
        return dict(base,reply="I couldn’t generate and verify an image. Check the Aeris Cloud connection, image quota and Pictures folder.")
    finally:
        with _gate:
            _active=None
            if future is None:
                _slot.release()
            else:
                future.add_done_callback(lambda _: _slot.release())


def make_prompt(spec):
    subject,wide=spec
    prompt=subject+". Carefully composed, detailed textures, expressive lighting, crisp focus, no watermark."
    if wide:
        prompt="Wide establishing shot from a distance, entire subject visible in the middle third, with generous space above and below. "+prompt+" Panoramic desktop wallpaper with dramatic depth and a detailed environment."
    return prompt


def finish(spec,raw,stop,signal,job,*,label_name="FLUX.1 schnell"):
    _,wide=spec
    base=dict(kind="system",private=True,input_kind="image")
    signal("verification")
    if not raw:
        raise ValueError()
    with Image.open(io.BytesIO(raw),formats=["PNG","JPEG","WEBP"]) as im:
        if not 256<=min(im.size)<=max(im.size)<=4096:
            raise ValueError()
        native=im.size
        im=im.convert("RGB")
        if max(hi-lo for lo,hi in im.getextrema())<8:
            raise ValueError()
        output=ImageOps.fit(im,(3840,2160),Image.Resampling.LANCZOS,centering=(.5,.32)) if wide else im
    preview=output.copy()
    preview.thumbnail((1152,1152),Image.Resampling.LANCZOS)
    buf=io.BytesIO()
    preview.save(buf,"JPEG",quality=92)
    stop()
    signal("saving")
    ROOT.mkdir(parents=True,exist_ok=True)
    path=ROOT/("Aeris-image-"+secrets.token_hex(6)+".png")
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        staged=Path(folder)/path.name
        job.check()
        save_verified(output,staged)
        if wide:
            job.check()
            original=path.with_name(path.stem+"-original.png")
            source=staged.with_name(original.name)
            save_verified(im,source)
        stop()
        with _gate:
            job.check()
            job.committing=True
        if wide:
            source.rename(original)
        try:
            staged.rename(path)
        except OSError:
            if wide:
                original.unlink()
            raise
    label=f"{label_name} · {native[0]} × {native[1]}"
    if wide:
        label+=" · cropped and upscaled to 3840 × 2160"
    artwork={"preview":"data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode(),"label":label,
             "file":remember(path)}
    if wide:
        artwork["original"]=remember(original)
    return dict(base,verified=True,reply=label+"\n"+str(path),
                spoken_summary="I saved the upscaled 4K image in Pictures." if wide else "I saved the image in Pictures.",
                artwork=artwork)
