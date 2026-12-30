"""Opt-in, owner-priced SOUL generations. No phone, voice audio, attachments or history."""
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
import os
import re
import time
from uuid import UUID, uuid4

import httpx
from backend.knowledge.public_fetch import PinnedHTTPS,public_target

HOST="https://api.higgsfield.ai"
MODEL="higgsfield-ai/soul/v2/standard"
LABEL="Higgsfield SOUL V2 Standard"
BLOCKED="Higgsfield is disabled under the free-only model policy. No image prompt was sent."
SETUP="Higgsfield needs its API key ID and secret in the Windows environment. Set HF_API_KEY_ID and HF_API_KEY_SECRET and restart Aeris. Keep both out of chat."


def enabled():
    from backend.providers.cost_policy import CostPolicy
    return CostPolicy.from_environment().check("PAID").allowed


def credentials():
    parts=[os.getenv(name,"").strip() for name in ("HF_API_KEY_ID","HF_API_KEY_SECRET")]
    if all(re.fullmatch(r"[A-Za-z0-9_.~-]{4,256}",part) for part in parts):
        return "Key "+":".join(parts)


def parse(command):
    text=command.strip().rstrip(".?!")
    if re.fullmatch(r"(?:check |show )?hig{1,2}sfield (?:status|models?)",text,re.I):
        return "status"
    match=re.fullmatch(r"(?:use |using )?hig{1,2}sfield(?: to|,|:)? (.+)",text,re.I)
    if not match:
        match=re.fullmatch(r"(.+) (?:with|using|on|in) hig{1,2}sfield",text,re.I)
    if match:
        return match[1]
    if re.search(r"\bhig{1,2}sfield\b",text,re.I) and re.search(r"\b(?:image|picture|photo|artwork)\b",text,re.I):
        return "unsupported"
    return ""


def download(url):
    target,ip=public_target(url)
    conn=PinnedHTTPS(target.hostname,ip)
    try:
        path=(target.path or "/")+("?"+target.query if target.query else "")
        conn.request("GET",path,headers={"Accept":"image/png,image/jpeg,image/webp"})
        response=conn.getresponse()
        if response.status!=200 or response.headers.get_content_type() not in ("image/png","image/jpeg","image/webp"):
            raise ValueError()
        raw=response.read(24*1024**2+1)
        if len(raw)>24*1024**2:
            raise ValueError()
        return raw
    finally:
        conn.close()


def generate(prompt,key,confirm,job,stop,signal):
    if not enabled():
        raise PermissionError(BLOCKED)
    headers={"Authorization":key}
    body={"prompt":prompt}
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=12) as client:
        job.check()
        price=client.post(HOST+"/estimate/"+MODEL,headers=headers,json=body)
        price.raise_for_status()
        amount=Decimal(str(price.json()["usd"]))
        if not amount.is_finite() or amount<0 or not -12<=amount.as_tuple().exponent<=8 or amount>10000:
            raise ValueError()
        job.check()
        stop()
        if not confirm(LABEL,f"Estimated cost USD {amount:f} for one image. Stopping locally after submission may still incur charges.\n\nPrompt\n{prompt}\n\nApprove this generation"):
            return None
        stop()
        job.check()
        if not enabled():
            raise PermissionError(BLOCKED)
        signal("model")
        submitted=client.post(HOST+"/"+MODEL,headers={**headers,"Idempotency-Key":str(uuid4())},json=body)
        submitted.raise_for_status()
        request_id=str(UUID(submitted.json()["request_id"]))
        endpoint=HOST+"/requests/"+request_id
        while True:
            stop()
            job.check()
            result=client.get(endpoint+"/status",headers=headers)
            result.raise_for_status()
            data=result.json()
            if data.get("request_id")!=request_id:
                raise ValueError()
            if data["status"]=="completed":
                job.check()
                return download(data["images"][0]["url"])
            if data["status"] not in {"queued","in_progress","processing"}:
                raise ValueError()
            time.sleep(1)


def render(spec,stop,signal,activity,confirm):
    from backend import generated_art as art
    base=dict(kind="system",private=True,input_kind="image",verified=False)
    if not enabled():
        return dict(base,reply=BLOCKED)
    key=credentials()
    if not key:
        return dict(base,reply=SETUP)
    job=art.Job(activity)
    with art._gate:
        if art._active or not art._slot.acquire(False):
            return dict(base,reply="An image request is already active.")
        art._active=job
    try:
        stop()
        signal("model")
        raw=generate(art.make_prompt(spec),key,confirm,job,stop,signal)
        if raw is None:
            return dict(base,reply="Generation declined. Only a price estimate was requested.")
        stop()
        return art.finish(spec,raw,stop,signal,job,label_name=LABEL)
    except (InterruptedError,TimeoutError):
        return dict(base,reply="Stopped locally. A submitted Higgsfield job may still finish and be billed. Check your request history.")
    except (HTTPException,InvalidOperation,ValueError,KeyError,TypeError,AttributeError,IndexError,OSError,httpx.HTTPError,art.Image.DecompressionBombError):
        return dict(base,reply="I couldn't verify the Higgsfield image. Check the provider's request history and billing before retrying. No automatic retry was made.")
    finally:
        with art._gate:
            art._active=None
            art._slot.release()
