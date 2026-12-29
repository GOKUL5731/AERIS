"""A short-lived, single-recipient view of a specific verified report."""
from dataclasses import dataclass
from datetime import datetime
import re
import sqlite3
import secrets
import threading
import time

from fastapi import HTTPException
from backend import report_chat

_lock=threading.RLock()
_pending=None
_grant=None
TTL=900


@dataclass(frozen=True)
class Grant:
    owner:str
    name:str
    digest:str
    until:float


def registered():
    import aeris_devices
    return aeris_devices.registered()


def response(text,ok=False,**extra):
    return dict(kind="system",input_kind="automation_report",private=True,silent=True,
                verified=ok,reply=text,**extra)


def current(grant):
    with _lock:
        return (grant is not None and _grant is grant and grant.until>time.monotonic()
                and grant.owner in registered())


def remaining():
    with _lock:
        if not current(_grant):
            return 0
        return max(0,int(_grant.until-time.monotonic()))


def retrieve(ref):
    rows=report_chat.lookup("",ref,0)
    if not rows:
        raise ValueError("Missing report")
    return rows[0],report_chat.read(rows[0])


def phone(body,registered_turn,query,stop):
    from backend.drawing_revision import current_phone
    with _lock:
        grant=_grant
    denied=response("No active report for this device. On Windows, open a report and select Share with phone.")
    if (not registered_turn or not grant or current_phone()!=grant.owner or not current(grant)
            or body.report_ref or body.document or body.choice or body.conversation_only):
        return denied
    row,text=retrieve(grant.name)
    if row[3]!=grant.digest:
        return denied

    def check():
        stop()
        if not current(grant):
            raise HTTPException(403,"Report sharing ended.")

    check()
    if query:
        ok,output=report_chat.question(text,query,check)
    else:
        ok,output=True,text[:5600]
        if len(text)>5600:
            output+="\nPreview shortened. Ask about a specific topic."
    check()
    if retrieve(grant.name)[0][3]!=grant.digest:
        return denied
    check()
    return response(report_chat.label(row)+"\n"+output,ok,shared_report=True,
                    report_seconds=max(0,int(grant.until-time.monotonic())))


def handle(command,body,remote,registered_turn,stop):
    global _pending,_grant
    text=" ".join(command.split()).rstrip(".!?")
    show=re.fullmatch(r"(?:show|read|open) (?:my |the )?shared report",text,re.I)
    ask=re.fullmatch(r"ask (?:my |the )?shared report[,: ]+(.+)",text,re.I)
    choose=re.fullmatch(r"share (?:this |the )?report with device ([1-9][0-9]?)",text,re.I)
    start=re.fullmatch(r"share (?:this |the )?report with (?:my )?phone",text,re.I)
    end=re.fullmatch(r"stop sharing (?:this |the )?report",text,re.I)
    if not any((show,ask,choose,start,end)):
        return None
    stop()
    if remote and not (show or ask):
        raise HTTPException(403,"Manage report access on Windows.")
    if body.conversation_only or body.choice or body.document:
        return response("Type this request without an attachment or open choice.")
    try:
        if remote:
            return phone(body,registered_turn,ask[1] if ask else None,stop)
        if end:
            with _lock:
                _pending=_grant=None
            return response("Report access stopped. Previously displayed copies may still be visible.",True,report_sharing=False)
        if show or ask:
            return response("Use that command on the selected phone.")
        if not body.report_ref:
            return response("Open a report first, for example “Show my latest PDF summary”.")
        row,_=retrieve(body.report_ref)
        devices=registered()
        stop()
        with _lock:
            if start:
                _pending=None
                if not devices:
                    return response("Pair a phone first.",report_ref=row[2])
                labels=[f"{v['name']} · {datetime.fromtimestamp(v['created']):%d %b %Y %H:%M} · {k[:6]}"
                        for k,v in devices.items()]
                token=secrets.token_hex(16)
                _pending=(token,row,tuple(devices),time.monotonic()+120)
                return response("Choose one registered device to read and question the entire "+report_chat.label(row)+
                    " through Cloudflare for 15 minutes. This replaces any previous recipient. The device can keep a copy.",
                    True,report_ref=row[2],report_devices=labels,report_choice=token)
            pending=_pending
            if not pending or body.report_choice!=pending[0] or pending[1]!=row or pending[3]<=time.monotonic():
                return response("The selection changed or expired. Choose Share with phone again.",report_ref=row[2])
            index=int(choose[1])-1
            if index>=len(pending[2]) or pending[2][index] not in devices:
                return response("This device is unavailable. Choose again.",report_ref=row[2])
            owner=pending[2][index]
            _pending=None
            _grant=Grant(owner,row[2],row[3],time.monotonic()+TTL)
            return response(f"Shared {report_chat.label(row)} with {devices[owner]['name']} for 15 minutes. "
                 "On that phone, type “Show shared report” or “Ask shared report” followed by your question.",
                 True,report_ref=row[2],report_sharing=True)
    except (OSError,ValueError,sqlite3.Error,OverflowError):
        return response("The report or registration could not be verified. No report returned.")
