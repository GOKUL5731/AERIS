"""Conversation suggestions are plain text until the owner reviews them."""
import re
from functools import lru_cache
from threading import Lock

CAMERA_LOCK = Lock()


@lru_cache(maxsize=1)
def detector():
    import cv2
    from pathlib import Path
    return cv2.FaceDetectorYN.create(str(Path(__file__).with_name("yunet.onnx")), "", (256,192), .78, .3, 24)


def locate_face(frame):
    """One 256 x 192 luminance frame. No image decoding, retention or identification."""
    import numpy as np
    import cv2
    pixels = np.frombuffer(frame, dtype=np.uint8).reshape(192, 256)
    with CAMERA_LOCK:
        _, boxes = detector().detect(cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGR))
    if boxes is None or not len(boxes):
        return {"face": None}
    x, y, w, h = max(boxes, key=lambda b: b[2]*b[3])[:4]
    return {"face": {"x": 1-float(x+w/2)/128, "y": 1-float(y+h/2)/96}}


def offer(reply, command=None):
    return {"kind": "chat", "reply": reply, "suggestion": command}


def conversation(body, remote):
    text = " ".join(body.text.casefold().split()).rstrip(".!?")
    name = "Mira" if body.person == "woman" else "Kai"
    if text in {"who are you", "what is your name", "what's your name"}:
        return offer(f"I'm {name}, your Aeris assistant. What would you like to talk about?")
    if text=="what can you see" or re.fullmatch(
        r"(?:(?:kai|mira|aeris|g)[, ]+)?(?:(?:can|could|do|are) (?:you|u) (?:see|seeing) (?:me|my face)|"
        r"am i (?:visible|in (?:the )?frame)|(?:naan|naa|en face|enna) (?:unakku )?(?:theriyutha|theriyudha|teriyudha)|நான் தெரியுதா)(?: (?:right )?now)?",text):
        if remote or body.camera == "off":
            return offer("I don't have a camera view right now. We can still talk.")
        if body.camera == "present":
            return offer("I can see a face in the camera view. I can follow its position, but I can't tell who it is.")
        return offer("The camera is on, but I can't see a face clearly. Can you move closer to the center?")
    if re.fullmatch(r"(hey|hi|hello|good morning|good evening) (aeris|kai|mira)", text):
        return offer(f"Hi, I'm {name}. How's your day going?")
    if re.search(r"\b(don't|do not|not now|no thanks|just listen|stop suggesting)\b", text):
        return None
    choices = [
        (r"\b(overwhelmed|too much to do|so much to do|busy day|where (?:do i|to) start)\b",
         "Let's take it one thing at a time. Would you like me to bring up your open tasks?", "List tasks"),
        (r"\b(i'm tired|i am tired|need a break|exhausted|need to rest)\b",
         "A short break might help. Shall I remind you to check back in ten minutes?", "Remind me in 10 minutes to check back in"),
        (r"\b(my (?:computer|pc|laptop) (?:feels|is|seems) slow|running slowly|low on battery)\b",
         "Would you like me to check the CPU, memory, disk and battery readings?", "System health"),
        (r"\b(plan my day|what's on my plate|what do i have today|how does my day look)\b",
         "Shall I bring up your tasks and reminders in a daily briefing?", "Daily briefing"),
        (r"\b(need to (?:write|jot)|want to (?:write|jot)|take some notes|need a text editor)\b",
         "Would you like me to open Notepad so you can write that down?", "Open Notepad"),
        (r"\b(need to focus|need to concentrate|want to focus)\b",
         "Would a 25-minute focus session help? I can remind you when it's time for a break.", "Remind me in 25 minutes to take a break"),
    ]
    for pattern, reply, command in choices:
        if re.search(pattern, text):
            return offer(reply, command)
    return None
