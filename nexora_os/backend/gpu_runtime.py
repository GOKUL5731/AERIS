"""Observe actual local model placement and warm one installed chat model when VRAM allows."""
import json
import logging
import re
from urllib.request import Request
from backend import model_budget

HOST="http://127.0.0.1:11434"
LOG=logging.getLogger(__name__)


def placement(model):
    size=model.get("size")
    vram=model.get("size_vram")
    if type(size)!=int or type(vram)!=int or size<=0 or vram<0:
        return "unknown", "unknown"
    fraction="CPU" if not vram else "GPU" if vram>=size else f"GPU {min(99,round(100*vram/size))}% + CPU"
    return fraction,f"{vram/1048576:.0f} MiB"


def running(opener):
    with opener.open(HOST+"/api/ps",timeout=2) as response:
        rows=json.load(response)["models"]
    if not isinstance(rows,list):
        raise ValueError("Invalid model status")
    return [m for m in rows if isinstance(m,dict) and isinstance(m.get("name"),str)]


def local_opener():
    from backend.presence import build_opener, ProxyHandler, NoRedirect
    return build_opener(ProxyHandler({}),NoRedirect())


def release_speech():
    """Called off the UI thread. Worker locks let an active request finish first."""
    from backend import voice_acceleration, speech_cuda
    for worker in (voice_acceleration.worker,speech_cuda.worker):
        worker.close()


def warm(owns_voice=lambda: True):
    from backend import voice_acceleration as accel, presence
    try:
        if not owns_voice() or not model_budget.room(2304) or not accel.available():
            return
        accel.worker.prepare()
        opener=local_opener()
        if running(opener):
            return
        models=presence.local_models(opener,"fast")
        choices=presence.local_candidates(opener,"fast",ready=models)
        if not choices:
            return
        model=next(m for m in models if m["name"]==choices[0])
        # Leave space for CUDA work buffers, voice recognition and Windows.
        size=int(model["size"])/1048576
        if not owns_voice() or accel.free_mib()<size+1550 or not model_budget.room(2*size+3072,2048):
            return
        payload={"model":model["name"],"stream":False,"keep_alive":"5m","options":{"num_ctx":8192}}
        request=Request(HOST+"/api/generate",json.dumps(payload).encode(),{"Content-Type":"application/json"})
        if not presence.inference.acquire(False):
            return
        try:
            with opener.open(request,timeout=30) as response:
                json.load(response)
        finally:
            presence.inference.release()
        for row in running(opener):
            if row["name"]==model["name"]:
                LOG.info("Chat warmup on %s using %s",*placement(row))
    except Exception as exc:
        LOG.info("Optional GPU warmup unavailable (%s)",type(exc).__name__)
    finally:
        from backend.speech_cuda import worker
        if owns_voice() and model_budget.room(3584,1024):
            worker.warm_async()


def matches(text):
    return re.fullmatch(r"(?:show |check |tell me )?(?:my |the |your )?(?:gpu (?:usage|status|processing)|ai processing status)|(?:are you|is aeris) using (?:my |the )?gpu",text.casefold().strip().rstrip(".?!"))


def report():
    from backend import live_listen, voice_acceleration, frame_questions
    lines=[]
    budget=model_budget.remaining()
    if budget:
        lines.append(f"Available RAM · {budget.ram} MiB · Windows commit remaining · {budget.commit} MiB")
        if budget.commit<4096 or budget.ram<1536:
            lines.append("Memory is low. Chat and vision models will be kept idle for up to 30 seconds after a request.")
    try:
        models=running(local_opener())
        for row in models:
            device,memory=placement(row)
            lines.append(f"{row['name']} · {device} · {memory} VRAM")
        if not models:
            lines.append("No local language model is loaded right now.")
    except (OSError,ValueError,TypeError,KeyError):
        lines.append("Local model placement unavailable.")
    if frame_questions.last_placement:
        lines.append("Last visual question · "+frame_questions.last_placement)
    from backend import live_voice
    lines.append("Last speech synthesis · "+(live_voice.last_device or "no reply yet"))
    device=live_listen.last_device
    lines.append("Last speech recognition · "+(device or "no sample yet"))
    try:
        lines.append(f"Free NVIDIA memory · {voice_acceleration.free_mib()} MiB")
    except Exception:
        lines.append("NVIDIA memory reading unavailable.")
    return dict(kind="system",private=True,input_kind="performance",reply="\n".join(lines))
