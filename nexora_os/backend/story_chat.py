"""Local, single-turn creative writing. No tools, attachments or conversation history."""
import json
import re
import time
from urllib.request import Request

from fastapi import HTTPException
from backend import gpu_runtime


def matches(text):
    return bool(re.match(
        r"^(?:entertainment\b|entertain me\b|story chat\b|role[ -]?play\b|"
        r"(?:tell|write|make up)(?: me)? (?:a |an |another )?(?:(?:short|funny|scary|bedtime|fantasy|sci-fi) )?"
        r"(?:story|joke|riddle|poem)\b|oru (?:joke|kadhai|kathai) sollu\b|ஒரு கதை சொல்லு)",
        text, re.I))


def reply(prompt, inference, stop, model):
    if not inference.acquire(False):
        raise HTTPException(429, "Local inference is busy. Try again shortly.")
    try:
        stop()
        opener = gpu_runtime.local_opener()
        with opener.open(gpu_runtime.HOST + "/api/tags", timeout=4) as response:
            models = json.load(response)["models"]
        if not any(m.get("name", "").casefold() == model.casefold()
                   and not m.get("remote_host") and not m.get("remote_model")
                   and m.get("size", 0) > 10_000_000 for m in models):
            raise HTTPException(503, "The local entertainment model is unavailable.")
        body = {
            "model": model, "stream": True, "think": False, "keep_alive": "45s",
            "messages": [
                {"role": "system", "content": (
                    "You are Aeris's fiction writer. Respond only with creative entertainment, "
                    "such as original stories, jokes, poems, riddles or fictional roleplay. "
                    "Match the requested language. Keep it under 150 words by default. "
                    "You have no tools or device access. Never give real-world instructions, "
                    "ask for secrets, or claim to perform actions.")},
                {"role": "user", "content": prompt},
            ],
            "options": {"temperature": 0.8, "num_ctx": 4096, "num_predict": 512},
        }
        request = Request(gpu_runtime.HOST + "/api/chat", json.dumps(body).encode(),
                          {"Content-Type": "application/json"})
        stop()
        deadline = time.monotonic() + 60
        parts = []
        with opener.open(request, timeout=45) as response:
            for line in response:
                stop()
                if time.monotonic() > deadline:
                    raise HTTPException(504, "The story took too long. Try a shorter prompt.")
                chunk = json.loads(line)
                message = chunk.get("message", {})
                if chunk.get("error") or message.get("tool_calls"):
                    raise ValueError("Unexpected generation")
                parts.append(message.get("content", ""))
                if chunk.get("done"):
                    text = "".join(parts).strip()
                    if text:
                        if chunk.get("done_reason") == "length":
                            text += "\n[Output limit reached]"
                        return {"reply": text, "model": model}
                    break
        raise ValueError("Empty or incomplete story")
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(503, "Local story generation failed. No desktop action was attempted.") from exc
    finally:
        inference.release()
