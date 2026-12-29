"""Resolve a direct local request into familiar low-risk actions before asking for a draft."""

import re
from backend.live_skills import APPS, Step, parse

REPORTS = {
    "health": r"(?:system |pc |laptop )?(?:health|status|battery|storage|disk space|ram usage|cpu usage)",
    "diagnose": r"(?:(?:pc|system|laptop) )?performance",
    "windows": r"(?:running apps|open windows|running applications)",
    "firewall": r"firewall(?: status)?",
    "list tasks": r"(?:open |pending )?tasks",
    "list reminders": r"(?:upcoming )?reminders",
    "list notes": r"(?:saved )?notes",
}
READ = set(REPORTS) | {"briefing", "services", "radio_status", "models", "watch_list", "learn_status"}


def dispatch(text):
    phrase = " ".join(text.casefold().split()).rstrip(" .?!")
    phrase = re.sub(r"^(?:(?:could|can|would) you )?(?:please )?", "", phrase)
    if re.search(r"\b(no|not|never|don't|except|without|skip|avoid)\b", phrase):
        return []
    if re.fullmatch(r"how much (?:free |available )?(?:storage|disk space|space|battery|ram|memory)"
                    r"(?: is| do i have| have i got)?(?: free| left| remaining| available| remains)?"
                    r"(?: on (?:this|my|the) (?:machine|pc|computer|laptop|system))?",phrase):
        return [Step("health")]
    if re.fullmatch(
        r"(?:manage|plan|organize|prepare|start|set up) (?:my |the )?day|what(?:'s| is) on my plate|what do i have today|how does my day look",
        phrase,
    ):
        return [Step("briefing")]
    if re.fullmatch(
        r"(?:manage|check over|review|diagnose) (?:my |the )?(?:computer|pc|laptop|system)", phrase
    ):
        return [Step("diagnose"), Step("windows"), Step("firewall")]
    if not re.match(r"^(?:check|review|list|show|open|launch|start|bring up|give me|tell me)\b", phrase):
        return []
    parts = re.split(r"(?:,\s*(?:and )?|\s+(?:and then|then|and|plus|also)\s+)", phrase)
    if len(parts) > 5:
        return []
    steps = []
    mode = None
    for part in parts:
        m = re.fullmatch(r"(check|review|list|show|open|launch|start|bring up|give me|tell me) (.+)", part)
        if m:
            verb, part = m.groups()
            mode = "app" if verb in ("open", "launch", "start", "bring up") else "read"
        item = re.sub(r"^(?:me )?(?:(?:my|the) )?", "", part)
        if mode == "app" and item in APPS:
            if item=="vs code":
                from backend.tool_bridge import selected
                if selected("vscode")!="default":
                    return []  # The profile-aware request handler owns this launch.
            step = Step("open", item)
        elif mode == "read":
            kind = next((key for key, pattern in REPORTS.items() if re.fullmatch(pattern, item)), None)
            step = Step(kind) if kind else parse(item)
            if not step or step.kind not in READ:
                return []
        else:
            return []
        if step not in steps:
            steps.append(step)
    return steps
