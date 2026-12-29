"""Resolve a request for a tool by its purpose. Never run a model-supplied command."""
import json
import re

from fastapi import HTTPException
from backend import live_apps
from backend.live_skills import APPS, Step


# Preferred Windows names in order. Aliases are resolved by the normal launcher.
TOOLS = {
    "spreadsheet": ("excel", "libreoffice calc", "openoffice calc"),
    "presentations": ("powerpoint", "libreoffice impress", "openoffice impress"),
    "documents": ("word", "libreoffice writer", "openoffice writer"),
    "plain notes": ("notepad", "notepad++"),
    "programming": ("vs code", "visual studio code insiders", "notepad++"),
    "drawing": ("paint", "krita", "gimp"),
    "arithmetic": ("calculator",),
    "screenshots": ("snipping tool",),
    "media playback": ("vlc", "media player", "windows media player"),
    "photo viewing": ("photos", "microsoft photos"),
    "video editing": ("clipchamp", "microsoft clipchamp", "shotcut", "kdenlive"),
}
LABELS = {
    "spreadsheet": "spreadsheet", "spreadsheet editor": "spreadsheet",
    "presentation": "presentations", "slide editor": "presentations",
    "word processor": "documents", "document editor": "documents",
    "text editor": "plain notes", "notes": "plain notes", "note taking": "plain notes",
    "code editor": "programming", "programming": "programming",
    "drawing": "drawing", "sketching": "drawing", "math": "arithmetic",
    "screenshot": "screenshots", "screen capture": "screenshots",
    "video player": "media playback", "music player": "media playback",
    "photo viewer": "photo viewing", "video editor": "video editing",
}


def classify(text):
    from backend.presence import Conversation, answer
    # Strong clues avoid needless model calls and override common classification errors.
    clues = {
        "arithmetic": r"\b(?:sums?|arithmetic|percentages?|basic math|calculations?)\b",
        "spreadsheet": r"\b(?:spreadsheets?|budgets?|expenses?|spending|formulas?)\b",
        "presentations": r"\b(?:slides?|slideshow|presentations?|slide deck)\b",
        "programming": r"\b(?:coding|code|programming|python|javascript)\b",
        "screenshots": r"\b(?:screenshots?|screen capture)\b",
        "drawing": r"\b(?:draw|sketch|paint|sketching|drawing|painting)\b",
        "photo viewing": r"\b(?:look at|browse|view|see|viewing|browsing)\b.*\b(?:images?|pictures?|photos?)\b",
        "video editing": r"\b(?:edit|editing|trim|trimming|cut|cutting)\b.*\b(?:movies?|videos?|footage|clips?)\b",
        "media playback": r"\b(?:watch|watching|play|playing)\b.*\b(?:movies?|videos?|music|songs?)\b",
        "plain notes": r"\b(?:jot|jotting|quick notes|take notes|taking notes)\b",
    }
    matches = [purpose for purpose, pattern in clues.items() if re.search(pattern, text)]
    if matches:
        return matches[0] if len(matches) == 1 else None
    if re.fullmatch(r"(?:(?:my|some|the) )?(?:stuff|work|things|it|this|that|anything|everything)", text):
        return
    schema = {"type": "object", "properties": {"purpose": {"enum": ["none", *TOOLS]}},
              "required": ["purpose"], "additionalProperties": False}
    prompt = ("Choose the most suitable Windows application category for the stated use. "
              "Options: " + ", ".join(TOOLS) + ", none. "
              "Budget tracking, rows, columns and formulas use spreadsheet. Quick jottings use "
              "plain notes. Formatted letters use documents. Slides use presentations. "
              "Mathematical calculations use arithmetic. Movie cutting uses video editing. "
              "Choose none for unrelated, ambiguous, multiple or unsupported jobs.")
    try:
        result = json.loads(answer(Conversation(text="I need an app to "+text), control_plan=(prompt, schema)))
        if isinstance(result, dict) and list(result) == ["purpose"] and result["purpose"] in TOOLS:
            return result["purpose"]
    except HTTPException as exc:
        if exc.status_code not in (429, 503):
            raise
    except (TypeError, ValueError):
        pass


def resolve(text):
    phrase = " ".join(text.casefold().split()).rstrip(".!?")
    phrase = re.sub(r"^(?:(?:could|can|would) you )?(?:please )?", "", phrase)
    match = re.fullmatch(
        r"(?:open|launch|bring up|start|pull up) (?:up )?(?:for me )?(?:(?:a|an|the|my|some) )?"
        r"([\w -]{2,110}?)(?: please)?", phrase)
    tamil = re.fullmatch(r"([\w -]{2,80}) open pannu(?:nga)?", phrase)
    if not (match or tamil):
        return
    request = (match or tamil)[1]
    if re.search(r"\b(?:not|never|without|except|and|or|then|instead|unless|if|password|secret|"
                 r"token|send|upload|install|delete|run|download|execute|script|command|website|portal)\b", request):
        return
    label = re.sub(r" (?:app|tool|program|application|software)$", "", request)
    purpose = LABELS.get(label)
    if not purpose:
        job = re.fullmatch(r"(?:app|tool|program|application|software|something|somewhere|place)"
                           r" (?:to|for|where i can|that (?:lets|helps) me|so i can) ([\w -]{3,90})", request)
        if not job:
            return
        purpose = classify(job[1])
        if not purpose:
            return "What kind of app should I open for that job?"
    import pywintypes
    try:
        with live_apps.catalog() as items:
            for name in TOOLS[purpose]:
                exact = live_apps.select(items, name)
                if len(exact) == 1 and not live_apps.BLOCKED.search(exact[0][0]):
                    return Step("open" if name in APPS else "installed", name)
    except (OSError, pywintypes.com_error):
        return "Windows couldn't list installed apps. Which app should I try by name?"
    return f"I couldn't find an installed tool for {purpose}. Which app do you use?"
