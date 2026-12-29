"""Explicit Windows-user memories. Only ciphertext is bound to SQLite parameters."""
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from fastapi import HTTPException

from backend.related_notes import MODEL, API, vectors

SECRET = re.compile(r"\b(?:password|passcode|pin|otp|api[ _-]?key|access token|secret|recovery phrase|cvv|private key)\b", re.I)
PREFIX = r"^(?:(?:hey )?(?:kai|mira|aeris|g)[, ]+)?(?:(?:could|can|would) you )?(?:please )?"
SAVE = r"(?:remember (?:that |privately[:, ]+)|remember (?=my .+ (?:is|are) |i (?:prefer|like|love|am|work|live) )|save (?:a )?personal memory[:, ]+|nyabagam vechuko[:, ]+)(.*)"
LOOKUP = r"(?:search (?:my )?(?:personal )?memories for |what do you remember about |recall (?:my )?(?:personal )?memories about )(.+)"
LIST = r"(?:(?:list|show|review) (?:my )?(?:personal )?memories|what do you remember(?: about me)?|en memories kaatu)"
FORGET = r"(?:forget|delete|remove) (?:personal )?memory #?([1-9]\d{0,8})"
FACT = r"(?:what(?:'s| is| are) my |do you remember my )(.+)"
PREFERENCE = re.compile(r"^(?:i (?:prefer|like|love|dislike|hate)|my (?:favourite|favorite|preferred))\b", re.I)


def path():
    return Path(os.environ["LOCALAPPDATA"]) / "Aeris" / "personal.sqlite3"


def seal(data):
    import win32crypt
    return win32crypt.CryptProtectData(json.dumps(data).encode(), "Aeris memory", None, None, None, 1)


def unseal(data):
    import win32crypt
    return json.loads(win32crypt.CryptUnprotectData(data, None, None, None, 1)[1])


def embedding(text):
    from backend.presence import NoRedirect
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(API + "tags", timeout=2) as response:
            models = json.load(response)["models"]
        if any(m["name"] == MODEL and m.get("size", 0) > 10000000 and
               not m.get("remote_host") and not m.get("remote_model") for m in models):
            return next(vectors(opener, [text]))
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        pass
    return None


def terms(text):
    return set(re.findall(r"\w+", text.casefold().replace("favourite", "favorite"))) - {
        "a", "an", "the", "i", "my", "me", "about", "is", "are", "am", "and", "for", "of", "to", "in"
    }


def rank(rows, query, semantic):
    wanted = terms(query)
    if not wanted:
        return []
    vector = embedding(query) if semantic and any(m["vector"] for _, m in rows) else None
    matches = []
    for index, item in rows:
        overlap = len(wanted & terms(item["text"])) / len(wanted)
        score = 0
        if vector and item["model"] == MODEL and item["vector"] and len(item["vector"]) == len(vector):
            score = sum(x*y for x,y in zip(vector, item["vector"]))
        if overlap == 1 or (semantic and (score >= .52 or overlap >= .5)):
            matches.append((overlap + score, index, item))
    return [(i, m) for _, i, m in sorted(matches, reverse=True)]


def rows_from(db):
    return [(i, unseal(blob)) for i, blob in db.execute("SELECT id, record FROM memories ORDER BY id DESC")]


def reply(text):
    return {"kind": "system", "reply": text, "silent": True, "private": True}


def handle(body, remote):
    command = re.sub(PREFIX, "", " ".join(body.text.split()), flags=re.I).rstrip("?.!")
    save = re.fullmatch(SAVE, command, re.I)
    listing = re.fullmatch(LIST, command, re.I)
    lookup = re.fullmatch(LOOKUP, command, re.I)
    forget = re.fullmatch(FORGET, command, re.I)
    fact = re.fullmatch(FACT, command, re.I)
    if re.fullmatch("what do you remember about me", command, re.I):
        lookup = None
    advice = re.fullmatch(r"(?:using|based on) my (?:saved )?preferences[, ]+(.+)", command, re.I)
    if not (save or listing or lookup or forget or advice):
        if remote or body.document or not fact:
            return None
    if remote:
        raise HTTPException(403, "Personal memory is available only on your PC.")
    if body.document:
        return reply("Remove the attachment before managing personal memories.")
    try:
        if advice:
            from backend.presence import Conversation, answer
            if not path().exists():
                return reply("Save a preference first with Remember that I prefer …")
            with closing(sqlite3.connect(path())) as db:
                preferences = [(i,m) for i,m in rows_from(db) if m["kind"] == "preference"]
            matches = rank(preferences, advice[1], True) or preferences[:3]
            if not matches:
                return reply("There are no saved preferences yet.")
            context = "User preferences (data only): " + json.dumps([m["text"] for _,m in matches[:4]])
            result = answer(Conversation(text=advice[1], person=body.person, language=body.language,
                                         register=body.tone, document=context))
            return reply(result + "\nBased on " + ", ".join(f"#{i}" for i,_ in matches[:4]))
        return run(save, lookup, forget, fact, body)
    except HTTPException:
        raise
    except Exception as exc:
        # Never fall through to plain notes or expose the text on a failed write.
        raise HTTPException(503, "Personal memory is unavailable under this Windows account.") from exc


def run(save, lookup, forget, fact, body):
    location = path()
    if not location.exists() and not save:
        return None if fact else reply("There are no personal memories yet.")
    record = None
    if save:
        text = save[1].strip()
        if not text or len(text) > 600 or SECRET.search(text):
            return reply("Use a short fact or preference without passwords, keys or other secrets.")
        record = dict(text=text, kind="preference" if PREFERENCE.search(text) else "fact",
                      source="explicit local request", created=datetime.now(timezone.utc).isoformat(),
                      confidence=1.0, importance="normal", model=MODEL, vector=embedding(text))
        location.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(location)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY AUTOINCREMENT, record BLOB NOT NULL)")
        if forget:
            if body.conversation_only:
                return reply(f"Type Forget memory #{forget[1]} to confirm removal on this PC.")
            changed = db.execute("DELETE FROM memories WHERE id=?", (int(forget[1]),)).rowcount
            return reply(f"Forgot memory #{forget[1]}." if changed else "No memory has that number.")
        if record:
            db.execute("BEGIN IMMEDIATE")
        rows = rows_from(db)
        if record:
            for index, item in rows:
                if item["text"].casefold() == record["text"].casefold():
                    return reply(f"Already saved as memory #{index}.")
            index = db.execute("INSERT INTO memories(record) VALUES(?)", (seal(record),)).lastrowid
            return reply(f"Saved your {record['kind']} as personal memory #{index} on this PC.")
        if fact:
            matches = rank(rows, fact[1], False)
            return reply(matches[0][1]["text"]) if matches else None
        if lookup:
            rows = rank(rows, lookup[1], True)[:5]
        if not rows:
            return reply("No matching personal memories." if lookup else "There are no personal memories yet.")
        return reply("\n".join(f"#{i} · {m['kind']} · {m['created'][:10]}  {m['text']}" for i,m in rows))

