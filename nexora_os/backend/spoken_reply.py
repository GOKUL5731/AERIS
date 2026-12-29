"""Transform display text into short spoken turns, independently of action execution."""

import re
from backend.live_language import TAMIL, style

DISTRESS = re.compile(
    r"\b(?:upset|tired|anxious|stress(?:ed)?|sad|afraid|worried|overwhelmed|frustrated|hard day|grief|exhausted|sogama|kavalai|kashtama|bayama|not happy)\b|கவலை|சோகம்",
    re.I,
)
JOY = re.compile(
    r"\b(?:great news|i won|i passed|i got the job|congratulations|congrats|wonderful|excellent|excited|thrilled|super|sema|happy|sandhosham|santhosam|jeyichiten)\b|சந்தோஷம்",
    re.I,
)
FAIL = re.compile(
    r"\b(?:declined|stopped|sorry|unavailable|unable|failed|couldn.?t|cancelled|unverified|not verified|mudiyala)\b",
    re.I,
)
TAMIL_SCRIPT = re.compile(r"[\u0b80-\u0bff]")


def clean(text):
    text = re.sub(r"(?s)" + chr(96) + r"{3}.*?(?:" + chr(96) + r"{3}|$)", " Code is on screen. ", text)
    text = re.sub(
        r"\x60([^\x60\n]+)\x60",
        lambda m: " the example on screen " if re.search(r"[=(){}<>\\/]", m[1]) else m[1],
        text,
    )
    text = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?:https?://|www\.)\S+", " the link on screen ", text, flags=re.I)
    text = re.sub(
        r"(?:\b[a-zA-Z]:[\\/]|\\\\|(?<!\w)/(?:[^/\s]+/)+)[^\r\n]*", " the location on screen. ", text
    )
    text = re.sub(r"\b(?:[a-z]+_)?[a-f0-9]{10,}\b", "", text, flags=re.I)
    text = re.sub(r"\b([0-9]+)\s*/\s*([0-9]+)\b", r"\1 out of \2", text)
    text = re.sub(r"(?<!\w)-(\d+)", r"minus \1", text)
    text = re.sub(r"(?<=\d)\s*%", " percent", text)
    text = re.sub(r"(?<=\d)\s*[–-]\s*(?=\d)", " to ", text)
    text = re.sub(r"\bWi-Fi\b", "WiFi", text, flags=re.I)
    text = re.sub(r"(?<=\w)[-‐‑](?=\w)", " ", text)
    text = re.sub(r"[\u2013\u2014|•·→]+", ", ", text)
    text = re.sub(r"[^a-zA-Z0-9\u0b80-\u0bff\s,.!?'’]+", " ", text)
    text = re.sub(r"\s+([,.?!])", r"\1", text)
    text = re.sub(r"[,.\s]+([.!?])", r"\1", text)
    text = re.sub(r"([!?,.])\1+", r"\1", text)
    return " ".join(text.split()).strip(", ")


def is_tamil(text):
    return bool(
        TAMIL_SCRIPT.search(text)
        or TAMIL.search(text)
        or re.search(
            r"\b(?:irukku|irukken|iruka|epdi|eppadi|ungalukku|kekkuren|pannalaam|vanakam|panniten|irukkeenga|kaattava|thanglish|neenga|pesalaam|nandri|mudichitten|mudiyala|sandhosham)\b",
            text,
            re.I,
        )
    )


def system_line(reply, tamil):
    first = reply.strip().splitlines()[0] if reply.strip() else ""
    if FAIL.search(reply):
        return (
            clean(first) + " " + ("Details screen la irukku." if tamil else "Check the details on screen.")
            if len(reply) > 220
            else clean(reply)
        )
    launch = re.fullmatch(r"Verified the (.+?) window after launch\.", first)
    if launch and "\n" not in reply:
        return f"{launch[1]} open pannitten." if tamil else f"I opened {launch[1]}."
    if "Verified report saved in" in reply or "Verified report file" in reply:
        return (
            "Report ready. File screen la irukku."
            if tamil
            else "Your report is ready. The file location is on screen."
        )
    if "Verified project" not in reply and re.search(
        r"(?im)^Verified (?:the (?:generated website|static starter)|file contents|\d+ checks)", first
    ):
        return (
            "Project ready. Details screen la irukku."
            if tamil
            else "Your project is ready. I've put the details on screen."
        )
    if "\n" in reply and len(reply) < 350 and reply.count("\n") < 4:
        return clean(". ".join(reply.splitlines()))
    if first.startswith("Saved task #"):
        return "Task save pannitten." if tamil else "I added that to your task list."
    if first.startswith("Saved note #"):
        return "Note save pannitten." if tamil else "I've saved your note."
    if len(reply) > 350 or reply.count("\n") >= 4:
        return (
            clean(first)[:145]
            + " "
            + ("Details screen la irukku." if tamil else "You can see the full details on screen.")
        )
    return clean(reply)


def delivery(body, result):
    if not isinstance(result, dict) or result.get("silent") or not result.get("reply"):
        return []
    lang, register = style(body)
    reply = result.get("spoken_summary") or result["reply"]
    tamil = lang == "tanglish" or is_tamil(reply)
    text = system_line(reply, tamil) if result.get("kind") == "system" else clean(reply)
    if not text:
        return []
    pieces = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        while len(sentence) > 195:
            point = sentence.rfind(" ", 0, 195)
            point = point if point > 60 else 195
            pieces.append(sentence[:point])
            sentence = sentence[point:].strip()
        if sentence and re.search(r"[\w\u0b80-\u0bff]", sentence):
            pieces.append(sentence)
    turns = []
    for index, line in enumerate(pieces[:7]):
        if (
            body._delivery_hint == "calm"
            or DISTRESS.search(body.text)
            or DISTRESS.search(line)
            or FAIL.search(line)
        ):
            mood = "calm"
        elif JOY.search(line) or (index == 0 and JOY.search(body.text)):
            mood = "bright"
        elif register == "professional" or result.get("kind") == "system":
            mood = "focused"
        elif body._delivery_hint and (index == 0 or not line.endswith("?")):
            mood = body._delivery_hint
        elif line.endswith("!"):
            mood = "bright"
        else:
            mood = "warm"
        language = (
            "tanglish"
            if is_tamil(line) or (tamil and is_tamil(text) and len(line.split()) <= 4)
            else "english"
        )
        turns.append({"text": line, "mood": mood, "language": language})
    # Both clients prefetch the next clip while playing the current one.
    # Prefer natural clause breaks and keep the original language and mood.
    # Never spend the clip budget on extra splits at the expense of later text.
    spare = 7 - len(turns)
    clips = []
    for part in turns:
        line = part["text"]
        if spare and len(line) > 76 and part["language"] == "english":
            boundaries = [m.start() for m in re.finditer(r"(?<=[,;:])\s+", line)
                          if 24 <= m.start() <= min(85, len(line)-22)]
            if boundaries:
                point = min(boundaries, key=lambda i:abs(i-len(line)*.45))
                clips.append(dict(part, text=line[:point]))
                part = dict(part, text=line[point:].lstrip())
                spare -= 1
        clips.append(part)
    return clips
