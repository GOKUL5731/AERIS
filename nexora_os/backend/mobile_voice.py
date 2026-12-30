"""In-memory voice transport for registered browsers. No host microphone access."""
import base64
import binascii
import io
import json
import re
import wave

from fastapi import HTTPException
from backend.live_voice import Speech, synthesize

MAX_SAMPLES = 12 * 16000


def routine_transcript(first,english):
    """Recover a Latin routine name only when both readings agree on the request."""
    match=re.fullmatch(r"(?:ஹே )?(மீரா|காய்|ஏரிஸ்)[, .]+(.{5,120})",first.strip())
    if not match or "ரூட்டின்" not in match[2]:
        return first
    words=match[2].strip(" .!")
    if re.search(r"வேண்|வேணா|வேண்டா|கூடா|இல்ல|நிறுத்த|பண்ணாத|செய்யாத|மாட்ட|இல்லை|[?]|[a-z]",words,re.I):
        return first
    leading=re.fullmatch(r"(?:ரன்|ரண்|ரண்மை|ரன்மை) .+ரூட்டின்",words)
    trailing=re.fullmatch(r".+ரூட்டின் (?:ரன்|ரண்|ரண்ட்) ?(?:பண்ணு(?:ங்க)?|பண்டு)",words)
    if not (leading or trailing):
        return first
    name={"மீரா":"Mira","காய்":"Kai","ஏரிஸ்":"Aeris"}[match[1]]
    second=english().strip().rstrip(".!")
    command=re.fullmatch(r"(?:hey )?"+name+r"[, ]+(.+)",second,re.I)
    if not command or re.search(r"\b(?:not|never|stop|dont|cancel|avoid|if|instead|without|unless|skip)\b",second,re.I):
        return first
    request=command[1]
    run=re.fullmatch(r"run (?:my |the )?([a-z][a-z0-9 -]{1,39}) routine",request,re.I)
    if not run and trailing:
        run=re.fullmatch(r"([a-z][a-z0-9 -]{1,39}) routine,? run(?: pannu(?:nga)?)?",request,re.I)
    return name+", run routine "+run[1].strip() if run else first


def compress(wav):
    import av
    import numpy as np

    output = io.BytesIO()
    with wave.open(io.BytesIO(wav)) as source, av.open(output, "w", format="mp3") as dest:
        rate = source.getframerate()
        if source.getnchannels() != 1 or source.getsampwidth() != 2 or source.getnframes() > rate * 45:
            raise ValueError("Expected short mono speech")
        stream = dest.add_stream("libmp3lame", rate=24000)
        stream.layout = "mono"
        stream.bit_rate = 64000
        while raw := source.readframes(4096):
            frame = av.AudioFrame.from_ndarray(np.frombuffer(raw, dtype="<i2")[None,:], format="s16p", layout="mono")
            frame.sample_rate = rate
            for packet in stream.encode(frame):
                dest.mux(packet)
        for packet in stream.encode(None):
            dest.mux(packet)
    return base64.b64encode(output.getvalue()).decode("ascii")


def recognize(data):
    import numpy as np
    from backend.live_listen import transcribe
    encoded = data.get("pcm")
    language = data.get("language", "auto")
    if (not isinstance(encoded, str) or len(encoded) > 512000 or
            language not in ("auto", "english", "tanglish")):
        raise ValueError("Invalid audio")
    raw = base64.b64decode(encoded, validate=True)
    if not 6400 <= len(raw) <= 2 * MAX_SAMPLES or len(raw) % 2:
        raise ValueError("Invalid sample count")
    audio = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768
    if np.max(np.abs(audio)) < .005:
        return ""
    from backend.live_voice import prepare_for_listening
    prepare_for_listening(language)
    first=transcribe(audio, language)
    if len(first)>2000:
        raise HTTPException(422,"Voice message too long. No command sent. Try a shorter request.")
    if language!="english" and "ரூட்டின்" in first:
        return routine_transcript(first,lambda:transcribe(audio,"english"))
    return first


def handle(op, raw):
    from backend.presence import check_stop
    try:
        check_stop()
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        if op == "dictate":
            result = {"text": recognize(data)}
        elif op == "speak":
            line = Speech.model_validate(data)
            if len(line.text) > 200:
                raise ValueError("Speech line too long")
            result = {"mp3": compress(synthesize(line, remote=True).body)}
        else:
            return 404, {"detail":"Unsupported voice operation."}
        check_stop()
        return 200, result
    except HTTPException as exc:
        return exc.status_code, {"detail": str(exc.detail)}
    except (ValueError, TypeError, binascii.Error):
        return 422, {"detail":"Use a short voice clip or sentence."}
    except Exception:
        return 503, {"detail":"Voice is unavailable. Check the local models on your PC."}

