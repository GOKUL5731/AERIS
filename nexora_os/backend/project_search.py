"""Local, short-lived references from project discovery to inspection and linking."""
from dataclasses import dataclass
import re
import secrets
import time
from .project_memory import ProjectChoices, ProjectResult, identity, manage, signature


@dataclass
class Session:
    expires: float
    candidates: list
    suffixes: tuple
    reviewed: tuple | None = None


# Access only while the presence desktop action lock is held.
_sessions = {}


def remember(candidates, suffixes, reviewed=None):
    now = time.monotonic()
    for key in list(_sessions):
        if _sessions[key].expires <= now:
            del _sessions[key]
    if len(_sessions) >= 16:
        del _sessions[next(iter(_sessions))]
    token = secrets.token_hex(16)
    _sessions[token] = Session(now + 900, candidates, suffixes, reviewed)
    return {"ref":token, "labels":[label for _,_,label in candidates], "reviewed":reviewed is not None}


class SearchResults(ProjectResult):
    def __new__(cls, message, candidates, suffixes):
        result = super().__new__(cls, message)
        result.search = remember(candidates,suffixes)
        return result


def parse(text):
    command = text.casefold().strip().rstrip(".!?")
    if command in ("link this project","link it","save this project","use this project"):
        return "link"
    if command in ("cancel","cancel project search"):
        return "cancel"
    match = re.fullmatch(
        r"(?:(?:inspect|review|check|choose|select)(?: the)? )?(?:(?:result|project)(?: number)? )?"
        r"#?([0-9]{1,2}|first|second|third|fourth|fifth|one|two|three|four|five)(?: one| project)?",command)
    if match:
        word = match[1]
        if word.isdigit():
            return int(word)
        return ("first second third fourth fifth one two three four five".split().index(word)%5)+1
    named = re.fullmatch(r"(?:inspect|review|select|choose) (?:the )?(?:project )?([\w][\w .-]{0,90})",command)
    if named:
        return ("name",named[1])
    return None


def follow(token, action, stop):
    from .live_workbench import source_report
    session = _sessions.get(token)
    result = dict(kind="system", input_kind="project", silent=True, private=True, verified=False)
    if not session or time.monotonic() >= session.expires:
        _sessions.pop(token,None)
        return dict(result,reply="That search expired. Say Find my coding projects to search again.")
    def retry(message):
        # An unsuccessful choice must not leave an earlier selection linkable.
        session.reviewed = None
        return dict(result,reply=message,project_search={
            "ref":token,"labels":[item[2] for item in session.candidates],"reviewed":False})
    if isinstance(action,tuple):
        matches = [i for i,(path,_,_) in enumerate(session.candidates,1) if path.name.casefold()==action[1]]
        if not matches:
            return None
        if len(matches)>1:
            return retry("Several results have that name. Choose by number.")
        action = matches[0]
    if action=="cancel":
        del _sessions[token]
        return dict(result,reply="Project search closed.",verified=True)
    if action=="link":
        if session.reviewed is None:
            return retry("Inspect a project before linking it.")
        path,snapshot = session.reviewed
        del _sessions[token]
        reply = manage(path,"",stop,discovered=snapshot)
        if isinstance(reply,ProjectResult) and not isinstance(reply,ProjectChoices):
            result.update(verified=True,inspect_recent=True,test_recent=True)
        return dict(result,reply=str(reply))
    if not 1 <= action <= len(session.candidates):
        return retry(f"Choose a project from 1 to {len(session.candidates)}.")
    path,original,label = session.candidates[action-1]
    if identity(path)!=original:
        raise ValueError("Folder replaced")
    baseline = signature(path,stop)
    if not any(name.lower().endswith(session.suffixes) for name in baseline):
        raise ValueError("No matching sources")
    report = source_report(path,stop)
    if baseline!=signature(path,stop) or identity(path)!=original:
        raise ValueError("Project changed")
    stop()
    del _sessions[token]
    return dict(result,verified=True,
                reply=f"Inspected {label}\n{report}\nLink this project to resume it later. Existing checkpoints are preserved.",
                project_search=remember(session.candidates,session.suffixes,(path,(original,baseline))))
