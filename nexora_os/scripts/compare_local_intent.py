"""Offline model comparison using the real structured reply path. Never dispatch plans."""
import json
from statistics import median
import sys
import time
from unittest.mock import patch

from backend import presence


CASES = [
    ("Open my D drive in Explorer please", "folder"),
    ("Show me the application list, don't launch anything", "list"),
    ("Explain how to open a document without actually doing it", "explain"),
    ("Could you bring up the browser profile picker?", "launch"),
    ("Chrome open panna vendam", "wait"),
    ("Please just point at Submit. Don't click it.", "highlight"),
    ("Calculate 42 times 9 without opening apps", "math"),
    ("Tell me about the PDF I just downloaded", "summary"),
    ("Never mind, hold off on the search", "wait"),
    ("Search online for winter hiking shoes", "search"),
    ("Select the second one", "choose", "Which profile should I use?"),
    ("No, just describe it", "explain", "Should I open the settings page?"),
]
SCHEMA = {
    "type":"object", "required":["intent"], "additionalProperties":False,
    "properties":{"intent":{"type":"string","enum":sorted({row[1] for row in CASES})}},
}
SYSTEM = ("Classify the most recent user request. Use folder for file navigation, list for "
          "installed apps, wait for cancellations or prohibitions, explain for advice, "
          "choose for option selection and launch for starting software. Only classify.")


def compare(name):
    times = []
    failures = []
    for number, (question, expected, *context) in enumerate(CASES, 1):
        history = [dict(role="assistant",content=s) for s in context]
        body = presence.Conversation(text=question, history=history)
        start = time.perf_counter()
        try:
            raw = presence.answer(body, requested_model=name, control_plan=(SYSTEM,SCHEMA))
            actual = json.loads(raw)["intent"]
        except presence.HTTPException as exc:
            if exc.status_code != 503:
                raise
            actual = "unavailable"
        times.append(time.perf_counter()-start)
        if actual != expected:
            failures.append((number, expected, actual))
    print(name, len(CASES)-len(failures), "/", len(CASES),
          "first (s)", round(times[0],2), "median after first (s)", round(median(times[1:]),3),
          "misses", failures, flush=True)


if __name__ == "__main__":
    # Keep synthetic measurements out of user-facing response statistics.
    with patch("backend.live_models.log_time"):
        for tag in sys.argv[1:]:
            compare(tag)
