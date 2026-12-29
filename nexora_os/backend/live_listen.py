"""One-shot multilingual recognition. No audio files or network requests."""

import asyncio
import re
import threading
import time
from pathlib import Path

MODEL = Path(__file__).resolve().parents[1] / "models/speech/whisper-small"


FAST_MODEL = MODEL.with_name("whisper-tiny")
BASE_MODEL = MODEL.with_name("whisper-base")
_standby_ready = threading.Event()
closing = threading.Event()

# Vocabulary hints only. Never supply a complete command to the decoder.
EN_HINT = "Mira, Kai, Aeris, Chrome, Calculator, Notepad, project, tests, repair."
SHORT_HINT = "Mira, Kai, Aeris, Notepad, Chrome, Calculator. Pause, stop, speaking, listening."
TA_HINT = "மீரா, காய், ஏரிஸ், குரோம், கால்குலேட்டர், ஓபன், பண்ணு, லாஸ்ட் ப்ராஜெக்ட், டெஸ்ட், திருத்தம். தமிழ் English."


def _load_cpu(model):
    from faster_whisper import WhisperModel

    return WhisperModel(str(model), device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)


class CpuModels:
    """Drop idle cache references. In-flight recognition retains its own model."""

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}
        self.timer = None

    def _schedule(self):
        if self.entries and self.timer is None:
            self.timer = threading.Timer(10, self.expire)
            self.timer.daemon = True
            self.timer.start()

    def expire(self):
        from backend.model_budget import room
        with self.lock:
            self.timer = None
            cutoff = time.monotonic() - (180 if room(4096, 1536) else 20)
            for path in list(self.entries):
                if self.entries[path][1] <= cutoff:
                    del self.entries[path]
            self._schedule()

    def get(self, path):
        from backend.model_budget import room
        with self.lock:
            if path in self.entries:
                model = self.entries[path][0]
            else:
                if not room(4096, 1536):
                    self.entries.clear()
                elif len(self.entries) >= 2:
                    del self.entries[min(self.entries, key=lambda key: self.entries[key][1])]
                model = _load_cpu(path)
            self.entries[path] = (model, time.monotonic())
            self._schedule()
            return model

    def can_try_base(self):
        """Avoid replacing a warm Small model just to try a short control."""
        from backend.model_budget import room
        if room(4096,1536):
            return True
        with self.lock:
            return BASE_MODEL in self.entries or (MODEL not in self.entries and room(768,512))


_cpu = CpuModels()


def recognizer(model=MODEL):
    return _cpu.get(model)


def addressed_words(text):
    words = re.sub(r"[,!.?…\s]+", " ", text.casefold()).strip()
    match = re.fullmatch(
        r"(?:hey |ஹே )?(?:aeris|aris|mira|meera|kai|gee|g|மீரா|காய்|ஜி|ஏரிஸ்) (.+)", words
    )
    return match[1] if match else ""


def task_interruption(text):
    """During execution, accept only addressed stop requests and microphone opt-outs."""
    if interruption(text) == "end_talk":
        return "end_talk"
    if re.fullmatch(
        r"(?:please )?(?:(?:stop|cancel)(?: (?:this|that|the current|the|my) task| task| it)?"
        r"|stop working|niruthu|niruthunga|நிறுத்து|ஸ்டாப்)(?: please)?",
        addressed_words(text),
    ):
        return "stop_task"
    return ""


def interruption(text):
    command = addressed_words(text)
    if command in ("stop listening", "end conversation", "goodbye", "கேட்பதை நிறுத்து"):
        return "end_talk"
    if command in ("wait", "pause", "please pause", "pause speaking", "hold on",
                    "pause pannu", "pause pannunga", "konjam wait", "கொஞ்சம் இரு", "கொஞ்சம் பொறு"):
        return "pause_speech"
    if command in (
        "stop", "stop talking", "stop speaking", "please stop",
        "podhum", "pothum", "niruthu", "niruthunga", "நிறுத்து", "போதும்", "ஸ்டாப்",
    ):
        return "stop_speech"
    return ""


def routine_interruption(words):
    """Allow only a single, complete routine action to interrupt desktop speech."""
    from backend.live_language import normalize_command, action_request
    from backend.live_skills import APPS
    from backend import calculator_action
    request=action_request(words)
    plain=normalize_command(request).lower().rstrip(".!?")
    if plain in {"check my laptop storage","check storage","check disk space","pc health",
                 "system health","system status","check battery"}:
        return True
    if (app:=re.fullmatch(r"(?:open|launch|start) (.+)",plain)) and app[1] in APPS:
        return True
    arithmetic=calculator_action.parse(request)
    if arithmetic and arithmetic[0]=="calculate":
        try:
            calculator_action.plan(arithmetic[1])
        except (ValueError, ArithmeticError):
            return False
        return True
    return False


def interruption_result(text, profile=False, commands=False, field=False):
    """Only explicit interruptions and addressed questions can displace playback."""
    action = interruption(text)
    if action:
        return {"action":action}
    if profile:
        from backend.browser_choice import spoken_number
        words=re.sub(r"[,!.?…\s]+", " ", text.casefold()).strip()
        addressed=re.fullmatch(r"(?:hey |ஹே )?(?:aeris|aris|mira|meera|kai|gee|g|மீரா|காய்|ஜி|ஏரிஸ்) (.+)",words)
        if addressed:
            reply=addressed[1]
            if reply in {"cancel","never mind","nevermind"}:
                return {"action":"profile","text":"cancel"}
            match=re.fullmatch(r"(?:(?:please )?(?:open|choose|select|use|pick|go with) )?(?:the )?(?:chrome )?(?:profile )?(?:number )?(\S+)(?: profile| one)?(?: open pannu(?:nga)?| ஓபன் பண்ணு(?:ங்க)?)?",reply)
            if match and (not reply.endswith(" one") or match[1] in {"one","first","second","third"}):
                number=spoken_number(match[1])
                if number and number<=99:
                    return {"action":"profile","text":str(number)}
    match = re.fullmatch(
        r"(?:(?:(?:hey|ஹே)[,!.?…\s]+)?(?:aeris|aris|mira|meera|kai|gee|மீரா|காய்|ஜி|ஏரிஸ்)"
        r"|(?:hey|ஹே)[,!.?…\s]+g|g(?=[,!.?…]))[,!.?…\s]+(.{3,320})",
        text.strip(), re.I)
    if match:
        question = match[1].strip()
        if field:
            from backend.control_context import answer
            reply=answer(question,spoken=True)
            if reply and (reply[0]=="cancel" or reply[1]):
                return {"action":"field_answer","text":question}
            return {"action":""}
        if commands and not profile and routine_interruption(question):
            return {"action":"command","text":question}
        if (re.match(r"^(?:what|why|where|when|which|who|whose|how|can you explain|tell me about|explain|enna|yen|ethana|ethanai|ep+adi|epdi|என்ன|ஏன்|எப்படி|எங்கே)(?:\s|[?'’])",question,re.I)
                or re.search(r"\s(?:enna|epdi|eppadi|என்ன|எப்படி|ஏன்)[.?!]*$",question,re.I)):
            return {"action":"question","text":question}
    return {"action":""}


last_device = ""


def transcribe(audio, language="auto", short=False):
    global last_device
    from backend.voice_acceleration import worker
    text = worker.decode(audio, language, short)
    if text is not None:
        last_device="NVIDIA GPU"
        return text
    text=recognize(audio, language, short, recognizer)
    last_device="CPU"
    return text


def isolated_wake(audio, load_model):
    """Decode a single short name without the second VAD trimming its syllables."""
    import numpy as np
    if not 3200 <= len(audio) <= 40000 or not (BASE_MODEL / "model.bin").is_file():
        return ""
    frames = audio[:len(audio)//320*320].reshape(-1,320)
    levels = np.sqrt(np.mean(frames**2,axis=1))
    peak = float(levels.max())
    voiced = np.flatnonzero(levels > max(.001, peak*.10))
    if len(voiced)<6 or voiced[-1]-voiced[0]>43 or peak<.003:
        return ""
    audio = audio * min(8.0, max(1.0, .4 / float(np.max(np.abs(audio)))))
    try:
        segments, _ = load_model(BASE_MODEL).transcribe(
            audio, beam_size=1, language="en", condition_on_previous_text=False,
            initial_prompt="Mira, Kai, Aeris.", vad_filter=False, temperature=0)
        parts = list(segments)
        if len(parts)!=1 or not (parts[0].no_speech_prob<.25 and parts[0].avg_logprob>-.82):
            return ""
        label = re.sub(r"^hey[, ]+", "", parts[0].text.casefold().strip(" .,!?" + "…"))
        return {"mira":"Mira","meera":"Mira","kai":"Kai","aeris":"Aeris","airis":"Aeris"}.get(label,"")
    except (RuntimeError,OSError,ValueError):
        return ""


def recognize(audio, language, short, load_model, *, gpu=False):
    """Use Base for addressed playback controls only. Recheck other speech with Small."""
    from backend.model_budget import room
    if not short and language in ("auto","english") and (gpu or _cpu.can_try_base() or room(768,512)):
        wake = isolated_wake(audio,load_model)
        if wake:
            return wake
    if short and (BASE_MODEL / "model.bin").is_file():
        # Longer questions and multi-step commands should pay for only one decode.
        if len(audio) > 2.2 * 16000 or (not gpu and not _cpu.can_try_base()):
            return decode(audio, language, False, load_model)
        try:
            base = load_model(BASE_MODEL)
            words = decode(audio, language, False, lambda: base, controls=True)
            del base
            if interruption(words):
                return words
        except (RuntimeError, OSError, ValueError):
            pass
        return decode(audio, language, False, load_model)
    return decode(audio, language, short and not gpu, load_model)


def decode(audio, language, short, load_model, *, controls=False):
    fast = short and language != "tanglish" and (FAST_MODEL / "model.bin").is_file()
    brief = not (short or controls) and language == "auto" and 0 < len(audio) <= 4 * 16000
    try:
        decoder = load_model(FAST_MODEL) if fast else load_model()
    except (RuntimeError, OSError, ValueError):
        decoder = load_model()
    if controls:
        prompt="Mira, Kai, Aeris, G. Pause, speaking, talking, listening. "+TA_HINT
    elif brief:
        prompt = SHORT_HINT + " " + TA_HINT
    elif short:
        prompt = ("பேச்சு தமிழிலும் English வார்த்தைகள் கலந்தும் இருக்கும்."
                  if language=="tanglish" else "Mira, Kai, Aeris, G.")
    else:
        prompt = {"english":EN_HINT, "tanglish":TA_HINT}.get(language, EN_HINT + " " + TA_HINT)
    segments, info = decoder.transcribe(
        audio,
        beam_size=1 if controls else 2 if brief else 3,
        condition_on_previous_text=False,
        vad_filter=True,
        temperature=0,
        language={"tanglish": "ta", "english": "en"}.get(language),
        initial_prompt=prompt,
    )
    if info.language not in ("ta", "en"):
        return ""
    # Skipping one uncertain segment can reverse a command by losing a negation.
    parts = []
    for segment in segments:
        if not segment.text.strip():
            continue
        if not (segment.no_speech_prob < 0.45 and segment.avg_logprob > (-0.95 if short else -0.85)):
            return ""
        parts.append(segment.text.strip())
    words = " ".join(parts)
    # Recheck ambiguous tense before treating a description as an interruption.
    if fast and re.fullmatch(r"(?:mira|meera|kai|aeris)[, ]+stop(?:s|ped) (?:talking|speaking)[.!?]*", words, re.I):
        return decode(audio, "english", False, load_model)
    # Reject decoder echoes of vocabulary lists rather than submitting them as wake requests.
    if brief and (re.search(r"(.)\1{12,}", words) or
                  (words.count(",") >= 2 and words.strip(". ") in prompt)):
        return ""
    if not short and words and words.count(",")>=3 and words.strip(". ") in prompt:
        return ""
    return words


async def read_block(stream,size):
    # Loop shutdown cancels every Task, including a shielded to_thread task.
    # Keep the executor Future itself so shutdown can't mark the read finished
    # while PortAudio is still using the stream on its worker thread.
    read=asyncio.get_running_loop().run_in_executor(None,stream.read,size)
    try:
        return await asyncio.shield(read)
    except asyncio.CancelledError:
        while not read.done():
            try:
                await asyncio.shield(read)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if read.done() and not read.cancelled():
            read.exception()
        raise


async def capture(request, check_stop, short=False, *, standby=False):
    if closing.is_set():
        return ""
    import sounddevice as sd
    from backend.speech_gate import BLOCK, RATE, SpeechGate

    check_stop()
    if await request.is_disconnected():
        return ""
    if short or not standby:
        # Start loading at manual listen / interrupt entry. Idle standby waits
        # for an actual speech onset so it can release memory between requests.
        from backend.voice_acceleration import worker
        asyncio.get_running_loop().run_in_executor(None, worker.prepare)
    gate = await asyncio.to_thread(SpeechGate, short)
    check_stop()
    if await request.is_disconnected():
        return ""
    # Keep the device open across the old ten-second cutoff. Until speech
    # starts, SpeechGate retains only its short rolling pre-roll.
    remaining = 36 if short else 600 if standby else 104
    grace = True
    from backend import mic_input
    route = await asyncio.to_thread(mic_input.endpoints)
    check_stop()
    if closing.is_set() or await request.is_disconnected():
        return ""
    next_poll = time.monotonic() + 3
    ready = getattr(getattr(request, "state", None), "mic_ready", None)
    yield_idle = getattr(getattr(request,"state",None),"yield_idle",None)
    first_voice = None
    with mic_input.microphone(sd, route, RATE, BLOCK) as stream:
        while remaining:
            check_stop()
            if closing.is_set() or await request.is_disconnected():
                return ""
            # Manual, interrupt and standby capture share the device lock.
            # Wait for a full block before entering PortAudio's blocking read.
            deadline = time.monotonic() + 2
            while getattr(stream, "read_available", BLOCK) < BLOCK:
                if closing.is_set() or await request.is_disconnected():
                    return ""
                check_stop()
                if time.monotonic() >= deadline:
                    raise TimeoutError("The microphone stopped delivering audio.")
                await asyncio.sleep(.02)
            data, overflow = await read_block(stream,BLOCK)
            if closing.is_set() or overflow or await request.is_disconnected():
                return ""
            if ready:
                ready()
                ready=None
            if standby and not _standby_ready.is_set():
                _standby_ready.set()
                print("Aeris background microphone ready", flush=True)
            check_stop()
            active = gate.started
            if gate.feed(data[:, 0]):
                return gate.result()
            if gate.started and first_voice is None:
                first_voice=time.monotonic()
                if getattr(request,"state",None) is not None:
                    request.state.onset=first_voice
            if standby and not gate.started and not gate.pending and yield_idle and yield_idle():
                return ""
            if standby and not gate.started and not gate.pending and time.monotonic() >= next_poll:
                current = await asyncio.to_thread(mic_input.endpoints)
                if current and (current != route or mic_input.retry_due(current)):
                    # End this idle read so the next listen opens the new device.
                    return ""
                next_poll = time.monotonic() + 3
            remaining -= 1
            if not remaining and grace and gate.pending:
                grace = False
                remaining = 4
            if gate.started and not active:
                from backend.voice_acceleration import worker
                asyncio.get_running_loop().run_in_executor(None, worker.prepare)
                # A late start gets its own speaking window, even near standby timeout.
                remaining = 82 if short else 125
    return ""


async def listen(request, check_stop, language="auto", standby=False, release=None):
    from backend.live_voice import prepare_for_listening
    prepare_for_listening(language)
    samples = await capture(request, check_stop, standby=standby)
    if release:
        release()  # Recognition uses only the captured buffer.
    if not len(samples):
        return ""
    if await request.is_disconnected():
        return ""
    text = await asyncio.to_thread(transcribe, samples, language)
    check_stop()
    return "" if await request.is_disconnected() else text
