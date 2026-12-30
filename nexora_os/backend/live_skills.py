"""Finite command grammar. Only direct user text reaches the parser."""

import ctypes
import re
import shutil
import sqlite3
import time
import webbrowser
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

import psutil
from backend import live_workbench, live_files
from backend import service_watch

DB = Path(__file__).resolve().parents[1] / "databases/aeris_live.db"
APPS = {
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "vs code": "Code.exe",
    "calculator": "calc.exe",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "task manager": "Taskmgr.exe",
    "file explorer": "../explorer.exe",
}
MEDIA = {
    "volume up": 175,
    "volume down": 174,
    "toggle mute": 173,
    "play or pause": 179,
    "next track": 176,
    "previous track": 177,
}
PROJECTS = {"python_program", "auto_project_test", "auto_project_repair", "js_project_test", "js_project_repair", "python_project_test", "python_project_repair", "python_repair", "python_function", "site", "directory_extend", "directory_app", "directory_open", "app_session", "website", "marks", "document"}
EXTENSIONS = {
    *service_watch.ACTIONS,
    "desktop_research",
    "compare_topics", "search_github", "search_papers", "compare_pages",
    "research_index",
    "project_note",
    "project_resume", "project_repair", "react_preview", "recent_test", "recent_repair",
    "simulate",
    "watch_retry", "build_watch",
    "learn_status",
    "learn_enable",
    "learn_disable",
    "train_models",
    "models",
    "model_selection",
    "watch",
    "unwatch",
    "watch_list",
    "routine_save",
    "routines",
    "routine_remove",
    "agent", "agent_team",
    "research",
    "learn",
    "plugin",
}
WINDOW_ACTIONS = {"apps", "windows", "installed", "named_window", "close_window"}
COMPOSABLE = WINDOW_ACTIONS | {"radio_status", "radio_settings", "diagnose", "services"}
LOCAL_ACTIONS = (
    set(live_workbench.LABELS)
    | {"related", "app_control", "app_goal", "app_work", "builder", "tools_status", "editor_project"}
    | set(live_files.LABELS)
    | PROJECTS
    | EXTENSIONS
    | COMPOSABLE
    | {"radio_status", "radio_settings", "radio_change", "video", "strokes", "draw", "insert", "clip", "pick"}
)
LABELS = {
    **service_watch.ACTIONS,
    "desktop_research": "Look up public sources via GitHub or Wikipedia and academic indexes, compare and save a new text report on your Desktop for",
    "compare_topics": "Send article titles to English Wikipedia and create a local comparison",
    "research_index": "List research references",
    "project_note": "Save project note with source file hashes",
    "project_resume": "Check project files and load project notes",
    "project_repair": "Review or change a verified project repair",
    "react_preview": "Build and check the last linked React app offline",
    "recent_test": "Test the last linked project",
    "recent_repair": "Test and repair a separate copy of the last linked project",
    "site": "Generate a responsive single-page website with local AI and verify a local preview",
    "simulate": "Simulate an educational quantum circuit",
    "build_watch": "Observe Aeris project build status",
    "watch_retry": "Retry failed automation events",
    "learn_status": "Read training readiness",
    "learn_enable": "Save future supported local action categories and verification results for learning",
    "learn_disable": "Stop recording desktop outcomes",
    "models": "Inspect or benchmark local models",
    "model_selection": "Change local model selection",
    "train_models": "Train local candidate models on verified experience without activating them",
    "app_session": "Manage a verified local records app",
    "directory_open": "Create, test and open a local records app",
    "directory_extend": "Build a separate local app with added fields and an unencrypted copy of its records",
    "directory_app": "Create and run isolated local tests for this record management app",
    "watch": "Enable recurring automation",
    "unwatch": "Disable automation",
    "watch_list": "Show automation rules",
    "routine_save": "Save local routine",
    "routines": "List routines",
    "routine_remove": "Remove saved routine",
    "app_work": "Open and operate an application",
    "tools_status": "Check available local and web tools",
    "builder": "Use an external tool with the selected account",
    "app_goal": "Plan visible Windows settings with local AI",
    "app_control": "Inspect or operate a visible Windows control",
    "apps": "Find installed apps",
    "windows": "List running apps",
    "installed": "Launch the exact installed app",
    "named_window": "Change the named application window",
    "close_window": "Ask this window to close",
    "radio_status": "Check local radio status",
    "radio_settings": "Open Windows settings",
    "radio_change": "Change wireless radio (could disconnect devices or the network)",
    "video": "Analyze a selected video locally and save requested edits separately",
    "strokes": "Use mouse to draw lines in a new Paint document",
    "draw": "Draw in a new Paint document",
    "agent": "Read-only report agent",
    "agent_team": "Coordinate read-only report agents",
    "research": "Search Wikipedia, OpenAlex and Crossref for this public topic",
    "search_github": "Search public GitHub repositories",
    "search_papers": "Search OpenAlex and Crossref for published papers",
    "compare_pages": "Read and compare these two public HTTPS pages",
    "learn": "Open local source for review",
    "plugin": "Local MCP diagnostics plugin",
    "website": "Create and HTTP-test a static starter site",
    "editor_project": "Build and test locally, then open the new project in your selected editor profile",
    "auto_project_test": "Discover and test Python and JS/TS packages in isolation. Save a local report",
    "auto_project_repair": "Discover and test Python and JS/TS packages. Use local AI on failures and save a verified source copy",
    "js_project_test": "Test local JavaScript and TypeScript modules in QuickJS without running package scripts",
    "js_project_repair": "Test JS and TS modules and use local AI to repair a separate source copy",
    "python_project_test": "Copy the selected Python sources into isolated Python, run the project tests and save a local report",
    "python_project_repair": "Run selected Python sources and tests in isolation, use local AI on failures and save verified repairs separately",
    "python_repair": "Read solution.py and cases.json in the chosen folder, test locally and save any verified repair separately",
    "python_program": "Create and test a local Python command-line program for",
    "python_function": "Generate and test a Python function in isolation",
    "marks": "Create and test a fixed Python marks calculator",
    "document": "Create a new text file",
    "insert": "Insert text into a verified Notepad editor",
    "clip": "Export MP4 copy (start seconds, duration seconds, audio)",
    "pick": "Open a document or media file you select",
    "firewall": "Read firewall profile status",
    "health": "Read PC health and disk usage",
    "portfolio_visits": "Read private portfolio visitor totals",
    "briefing": "Read PC health, open tasks and reminders",
    "note": "Save note",
    "task": "Add task",
    "reminder": "Set reminder",
    "list notes": "Show saved notes",
    "list tasks": "Show open tasks",
    "list reminders": "Show reminders",
    "complete": "Mark item complete",
    "search": "Send search to DuckDuckGo in browser",
    "find": "Find filenames in Desktop, Documents and Downloads",
    "recall": "Search notes",
    "related": "Find related local notes",
    "open": "Open application",
    "media": "Send media key",
    **live_workbench.LABELS,
    **live_files.LABELS,
}
ALIASES = {
    "firewall status": "firewall",
    "check firewall": "firewall",
    "check firewall status": "firewall",
    "check my laptop storage": "health",
    "check storage": "health",
    "check disk space": "health",
    "system status": "health",
    "pc health": "health",
    "check battery": "health",
    "system health": "health",
    "daily briefing": "briefing",
    "brief me": "briefing",
    "show my notes": "list notes",
    "show my tasks": "list tasks",
    "my reminders": "list reminders",
}


@dataclass(frozen=True)
class Step:
    kind: str
    value: str = ""
    delay: int = 0
    multipage: bool = False
    pages: tuple[str,...] = ()
    page_count: int = 0
    report_format: str = "txt"

    def describe(self):
        if self.kind in service_watch.ACTIONS and self.value:
            return f"{LABELS[self.kind]} · http://127.0.0.1:{self.value}"
        if self.kind in ("backup_verify","backup_restore") and self.value:
            return LABELS[self.kind].replace("latest",self.value if self.value=="previous" else "selected") + (
                "" if self.value=="previous" else " · "+self.value)
        if self.kind=="desktop_research" and self.report_format!="txt":
            return LABELS[self.kind].replace("text report",self.report_format.upper()+" report")+" "+self.value
        if self.kind=="site" and self.multipage:
            return "Create and test a local website for "+self.value+" · "+(", ".join(self.pages) or str(self.page_count or 3)+" pages")
        if self.kind == "directory_extend":
            subject, _, fields = self.value.partition("|")
            return f"Add {fields} to {subject or 'your latest records app'} in a new folder? Saved records will be copied unencrypted. The original stays separate."
        if self.kind == "plugin":
            from backend.mcp import SERVERS
            args = self.value.split()
            if len(args) > 1 and args[1] in SERVERS:
                return self.value + "\n" + SERVERS[args[1]]["permission"]
            return "List local plugins"
        if self.kind == "watch":
            from backend.live_watch import RULES

            return (
                RULES[self.value]
                + ". While Auto runs, process future events without further prompts. Reports go to Aeris Projects/Reports."
            )
        when = f" in {self.delay} seconds" if self.delay else ""
        return f"{LABELS[self.kind]}{when}  {self.value}".strip()


def parse(text, *, allow_editor=True):
    text = re.sub(
        r"^(?:(?:hey )?aeris[, ]+)?(?:(?:could|can|would) you )?(?:please )?", "", text.strip(), flags=re.I
    )
    name = re.sub(r",? please$", "", text.lower().rstrip(" .?!"))
    from backend import portfolio_visits
    if filters := portfolio_visits.scope(name):
        return Step("portfolio_visits", name if filters != ("", "today") else "")
    if monitor:=service_watch.parse(name):
        return Step(*monitor)
    if re.search(r"desktop[.?!]*$",text,re.I):
        from backend.desktop_research import parse_request
        request=parse_request(text)
        if request:
            return Step("desktop_research",request[0],report_format=request[1])
    from backend.report_team import parse as team_request
    team = team_request(name)
    if team:
        return team
    if re.match(r"^(?:use (?:my |the )?agents|(?:give me )?(?:a )?team briefing)\b", name):
        raise ValueError("Report agents can check tasks, reminders, notes, PC health, performance, services and windows. No actions ran.")
    from backend.build_watch import parse as build_request
    monitoring = build_request(name)
    if monitoring:
        return Step("build_watch", monitoring)
    from backend.mcp import parse as plugin_command
    plugin = plugin_command(text.rstrip("?!"))
    if plugin:
        return Step("plugin",plugin)
    replay = re.fullmatch(r"(rerun|re-run|retry|repeat|forget|remove) (?:my |the )?(?:last |saved )?react (?:test|interaction|form test)(?: #([a-f0-9]{32}))?",name)
    if replay:
        action = "forget" if replay[1] in ("forget","remove") else "rerun"
        return Step("react_preview",action+":"+(replay[2] or ""))
    preview = re.fullmatch(
        r"(?:preview|render|check|test|run) (?:my |the )?(?:last |linked |previous )?react (?:app|application|project|website)"
        r"(?: in (?:edge|the browser|a browser))?(?: by (.+))?",
        text.rstrip(".!?"),re.I)
    if preview:
        from backend.ide.react_scenario import parse_scenario
        return Step("react_preview",parse_scenario(preview[1]))
    change=re.fullmatch(r"(review|apply|undo) (?:my |the )?(?:last |latest |reviewed )?repair",name)
    if change:
        return Step("project_repair",change[1])
    recent=re.fullmatch(r"(test|run tests (?:on|in|for)|debug|repair|fix|test and fix|run and fix|run) "
                        r"(?:my |the )?(?:last|previous|latest|most recent) project"
                        r"( tests?| test suite| and fix (?:the |any )?(?:errors|bugs|failures))?",name)
    if recent and (recent[1]!="run" or recent[2]):
        return Step("recent_repair" if "fix" in name or recent[1] in ("debug","repair") else "recent_test")
    if allow_editor:
        from backend.ide.editor_project import request
        if request(text):
            return Step("editor_project", text)
    generic = re.fullmatch(
        r"(test|debug|fix|repair|test and fix|run and fix|run tests (?:on|in|for)|run) "
        r"(?:my |this |the )?(?:project|repository|repo|application|codebase)"
        r"( tests?| test suite| and fix (?:the |any )?(?:errors|bugs|failures))?", name)
    if generic and (generic[1] != "run" or generic[2]):
        repair = "fix" in name or generic[1] in {"debug","repair"}
        return Step("auto_project_repair" if repair else "auto_project_test")
    js_request = re.fullmatch(
        r"(test|check|run tests (?:on|in|for)|debug|repair|fix|run) (?:my |this |the )?"
        r"(?:javascript|typescript|js|ts|java script|type script) (?:project|repository|repo|app|application)"
        r"( and fix (?:the )?(?:errors|bugs|failures))?", name)
    if js_request and (js_request[1] != "run" or js_request[2]):
        repair = js_request[2] or js_request[1] in ("debug", "repair", "fix")
        return Step("js_project_repair" if repair else "js_project_test")
    if re.fullmatch(r"(?:(?:test|check|run tests (?:on|in|for)) (?:my |this |the )?python (?:project|repository|repo)|run (?:my |this |the )?python (?:project|repository|repo) (?:tests|test suite))",name):
        return Step("python_project_test")
    if re.fullmatch(r"(?:(?:debug|fix|repair|test and fix|run and fix) (?:my |this |the )?python (?:project|repository|repo|application|app)|run (?:my |this |the )?python (?:project|repository|repo|application) and fix (?:the )?(?:errors|failures|bugs))",name):
        return Step("python_project_repair")
    repair = re.fullmatch(r"(?:debug|fix|repair) (?:my |this |the |a )?python function(?: (?:to|that|for) (.+))?",text.rstrip(" .?!"),re.I)
    if repair:
        return Step("python_repair", repair[1] or "Repair the selected solve function according to its tests.")
    function = re.fullmatch(
        r"(?:create|write|build|generate|make)(?: me)? (?:a )?python function (.+)", text, re.I
    )
    if function:
        return Step("python_function", function[1])
    program=re.fullmatch(
        r"(?:create|write|build|generate|make|develop)(?: me)? (?:a )?(?:simple |small )?"
        r"python (?:command[- ]line )?(?:program|script|utility) (?:to|that|which|for) (.+)",
        text.rstrip(" .?!"),re.I)
    if program and not re.fullmatch(r"(?:create|write|build) (?:a )?python program (?:that calculates|to calculate) student marks",name):
        goal=program[1]
        if not re.search(r"\b(?:web|website|server|api|files?|folders?|directories|database|urls?|download|upload|"
                         r"install|delete|emails?|passwords?|launch|network|shell|subprocess|terminal|gui|windows|"
                         r"open|os|requests|csv|pdf|excel|browser|scrape|send|desktop|camera)\b",goal,re.I):
            return Step("python_program",goal)
    booking_session = re.fullmatch(
        r"(open|launch|start|reopen|run|stop|close) (?:my |the )?((?:[a-z0-9 -]+ )?booking) (?:app|application|system|website)", name)
    if booking_session:
        verb = "stop" if booking_session[1] in ("stop", "close") else "open"
        return Step("app_session", verb + " " + booking_session[2])
    extension = re.fullmatch(
        r"add (?:an? )?([a-z][a-z0-9 ,\-]{0,140}?) (?:fields?|columns?) to (?:my |the )?"
        r"(?:(?:last|latest) (?:app|application|tracker)|"
        r"([a-z][a-z0-9 -]{0,40}?) (?:tracker|directory|registry|management (?:system|app|application)))", name)
    if extension:
        subject = re.sub("[^a-z0-9]+", "-", extension[2] or "").strip("-")
        return Step("directory_extend",subject+"|"+extension[1])
    session = re.fullmatch(
        r"(open|launch|start|reopen|run|stop|close) (?:my |the )?"
        r"(?:(?:last|latest|previous) (?:app|application|tracker)|"
        r"([a-z][a-z0-9 -]{0,40}?) (?:tracker|directory|registry|management (?:system|app|application)))", name)
    if session:
        verb = "stop" if session[1] in ("stop", "close") else "open"
        return Step("app_session", (verb + " " + (session[2] or "")).strip())
    from backend.app_controls import parse_control

    from backend.control_goals import is_control_goal

    from backend import app_work
    from backend.tool_bridge import parse_request, selected

    if name in ("list build tools","show coding tools","check developer tools","show tool accounts"):
        return Step("tools_status")
    if app_work.workflow(text) and (app_work.is_chain(text) or not text.lower().startswith(("in ","inside ")) or not is_control_goal(text)):
        return Step("app_work",text)
    if parse_request(text) and (name not in ("open vs code","start vs code","launch vs code") or selected("vscode")!="default"):
        return Step("builder",text)
    if is_control_goal(text):
        return Step("app_goal", text)
    if parse_control(text):
        return Step("app_control", text)
    project_note = re.fullmatch(r"remember (?:this )?for (?:my|this) project[:, ]+(.+)", text, re.I)
    if project_note:
        return Step("project_note", project_note[1])
    if re.fullmatch(r"(?:continue|resume|inspect|review|check) (?:my |the )?(?:last|previous|latest|most recent) project", name):
        return Step("project_resume", "review" if name.startswith(("inspect ","review ","check ")) else "previous")
    if name in ("forget last project shortcut","forget my last project shortcut","unlink my last project"):
        return Step("project_resume","unlink")
    if name in {
        "resume my project",
        "show project memory",
        "what changed in my project",
        "continue my project",
        "where did i leave off in my project",
    }:
        return Step("project_resume")
    if name in ("show saved projects","list saved projects","show my saved projects","list my saved projects"):
        return Step("project_resume","catalog")
    search = re.fullmatch(r"(?:find|locate|search for) (?:my |a |the )?"
                          r"(python|javascript|java script|js|node(?:\.?js)?|typescript|type script|ts|coding|software|code) projects?", name)
    if search:
        language = search[1].replace(" ","")
        if language in ("typescript","ts"):
            return Step("project_resume","discover_ts")
        if language in ("javascript","js","node","nodejs","node.js"):
            return Step("project_resume","discover_js")
        return Step("project_resume","discover" if language=="python" else "discover_all")
    numbered = re.fullmatch(r"(?:resume|continue) (?:my |the )?saved project (?:number |#)?([1-9]\d{0,18})",name)
    if numbered:
        return Step("project_resume","select:#"+numbered[1])
    named = re.fullmatch(r"(?:continue|resume) (?:my |the )?(?:saved )?project (?:called |named )?([\w][\w .-]{0,90})",name)
    if not named:
        named = re.fullmatch(r"(?:continue|resume) (?:my |the )?([\w][\w .-]{0,90}) project",name)
    if named:
        return Step("project_resume","select:"+named[1].casefold())
    from backend.live_lab import PRESETS

    if name in PRESETS or name.startswith("simulate circuit "):
        return Step("simulate", name)
    file_action = live_files.parse(text)
    if file_action:
        return file_action
    snapshot = re.fullmatch(r"(restore|recover|check|verify|test) (?:my |the )?(?:previous project backup|(?:(?:project )?backup )?(source-[a-f0-9]{12}\.zip))",name)
    if snapshot:
        return Step("backup_restore" if snapshot[1] in {"restore","recover"} else "backup_verify",snapshot[2] or "previous")
    tool = live_workbench.parse(name)
    if tool:
        return Step(tool)
    from backend.live_learning import COMMANDS as learning

    if name in learning:
        cmd = learning[name]
        return Step("train_models" if cmd == "train" else "learn_" + cmd, cmd)
    from backend.live_models import COMMANDS

    if name in COMMANDS:
        action = COMMANDS[name]
        return Step("model_selection" if action in ("apply", "rollback") else "models", action)
    from backend.live_watch import parse_watch

    watch = parse_watch(name)
    if watch:
        return watch
    from backend.live_devices import parse_device

    device = parse_device(name)
    if device:
        return device
    if re.match(
        r"(?:auto[- ]?edit|edit|enhance|analyze|analyse|describe|summarize|explain|understand|add effects to|make|create|turn|what.s in|what is in)\b",
        name,
    ) and re.search(r"\b(?:video|footage|mp4|reel|highlights?)\b", name):
        return Step("video", name)
    mode = re.search(
        r"\b(line[- ]by[- ]line|stroke[- ]by[- ]stroke|with (?:the |your )?(?:mouse|hand)|using (?:the |your )?(?:mouse|hand)|by hand)\b",
        name,
    )
    draw_request = " ".join((name[: mode.start()] + name[mode.end() :]).strip(" ,").split()) if mode else name
    paint = re.fullmatch(
        r"(?:open (?:ms )?paint (?:and |then )?)?(?:draw|sketch|paint) (?:me )?(?:(?:a|an|the) )?(.+?)(?: (?:in|on|using) (?:ms |microsoft )?paint)?",
        draw_request,
    )
    if paint:
        return Step("strokes" if mode else "draw", paint[1].strip(" ,"))
    match = re.fullmatch(
        r"(create|update) agent ([a-z][a-z0-9_-]{1,24}) for ((?:health|tasks|reminders|notes|performance|services|windows)(?: (?:and )?(?:health|tasks|reminders|notes|performance|services|windows)){0,2})",
        name,
    )
    if match:
        return Step("agent", match[1] + " " + match[2] + " " + match[3].replace(" and ", " "))
    if name in ("list agents", "show my agents"):
        return Step("agent", "list all")
    restore = re.fullmatch(r"(?:restore|rollback|roll back) agent ([a-z][a-z0-9_-]{1,24}) (?:to )?(?:version |v)([1-9]\d{0,8})", name)
    if restore:
        return Step("agent",f"restore {restore[1]} {restore[2]}")
    if re.fullmatch(r"(run|rollback|inspect|benchmark|test) agent [a-z][a-z0-9_-]{1,24}", name):
        return Step("agent", name.replace(" agent ", " "))
    if re.fullmatch(r"learn research_[0-9a-f]{16}", name):
        return Step("learn", name.split()[1])
    if re.fullmatch(r"(?:show|read|reopen) research_[0-9a-f]{16}", name):
        return Step("research_index", name.split()[1])
    for pattern, kind in (
        (r"compare (?:sources|pages|articles) (https://.+)", "compare_pages"),
        (r"(?:search github for|find github (?:repos|repositories) (?:for|about)) (.+)", "search_github"),
        (r"(?:find|search for|research)(?: research| academic)? papers (?:on|about|for) (.+)", "search_papers"),
    ):
        found = re.fullmatch(pattern, text, re.I)
        if found:
            return Step(kind, found[1])
    if name in {"list research", "show research history"}:
        return Step("research_index")
    if name.startswith("compare ") and re.search(r",|\s+(?:vs\.?|and|with|versus)\s+", name):
        return Step("compare_topics", text[8:].strip())
    if name.startswith("research "):
        return Step("research", text[9:])
    booking = re.fullmatch(
        r"(?:build|create|make|develop)(?: and (open|launch|run))?(?: me)? (?:an? )?(?:complete |local )?"
        r"(?:([a-z][a-z0-9 -]{0,31}?) )?(?:booking|appointments?(?: scheduling)?) "
        r"(?:management )?(?:system|app|application|website|site|tracker)"
        r"(?: for (?:my |the |an? )?([a-z][a-z0-9 -]{0,31}?))?(?: with fields? ([a-z0-9, -]+))?", name)
    if booking:
        subject = ((booking[3] or booking[2] or "") + " booking").strip()
        return Step("directory_open" if booking[1] else "directory_app",
                    subject + (" with " + booking[4] if booking[4] else ""))
    record_app = re.fullmatch(
        r"(?:build|create|make|develop)(?: and (?:open|launch|run))?(?: me)? (?:an? )?(?:complete |local )?"
        r"([a-z][a-z0-9 -]{0,40}?) (?:management (?:system|app|application|website)|tracker|directory|registry)"
        r"(?: with (?:fields? )?([a-z0-9, -]+))?",
        name,
    )
    if record_app:
        return Step(
            "directory_open" if re.match(r"\w+ and (open|launch|run) ", name) else "directory_app", record_app[1].strip() + (" with " + record_app[2] if record_app[2] else "")
        )
    from backend.ide.site_plan import plan as site_plan
    named_site=site_plan(text)
    if named_site:
        return named_site
    multi = re.fullmatch(
        r"(?:build|make|create|generate)(?: me)? (?:a |an )?(?:responsive )?(?:three|3|multi)[ -]?page (?:website|site)(?: (?:for|about|called|named) (.+))?",
        text.rstrip(".!?"), re.I)
    if multi:
        return Step("site", multi[1] or "", multipage=True)
    site = re.fullmatch(
        r"(?:build|make|create|generate)(?: me)? (?:a |an )?(?:(?:complete|full|ai|responsive) )?(?:website|landing page) (?:for|about|called|named) (.+)",
        text,
        re.I,
    )
    if site:
        return Step("site", site[1])
    if re.fullmatch(r"(?:create|build|make|generate)(?: me)? (?:a |an )?(?:(?:complete|full|ai|responsive) )?(?:website|landing page)", name):
        return Step("site", "")
    match = re.fullmatch(r"(?:create|build) (?:a )?starter website (?:called|for|named) (.+)", text, re.I)
    if match:
        return Step("website", match[1])
    if re.fullmatch(
        r"(?:create|write|build) (?:a )?python (?:program (?:that calculates|to calculate) student marks|marks calculator)",
        name,
    ):
        return Step("marks")
    match = re.fullmatch(
        r"create (?:a )?(?:text )?file (?:called |named )?([a-z0-9_-]{1,64}\.txt) containing (.+)", text, re.I
    )
    if match and not re.fullmatch(r"(?:con|aux|nul|prn|com\d|lpt\d)\.txt", match[1], re.I):
        return Step("document", match[1] + " " + match[2])
    if name in ("last project", "show my projects"):
        return Step("recall", "Verified project")
    if name in ("open file", "choose file", "open a file"):
        return Step("pick")
    match = re.fullmatch(r"(?:type|insert)(?: in notepad)?[: ]+(.+)", text, re.I)
    if match:
        return Step("insert", match[1])
    match = re.fullmatch(
        r"(?:trim|clip) video (?:from )?([0-9]{1,5})(?: seconds?)? (?:for )?([0-9]{1,3})(?: seconds?)?( muted)?",
        name,
    )
    if match and int(match[1]) <= 86400 and 1 <= int(match[2]) <= 600:
        return Step("clip", f"{match[1]} {match[2]} " + ("muted" if match[3] else "original"))
    if name in MEDIA:
        return Step("media", name)
    if name in ("list tasks", "list notes", "list reminders"):
        return Step(name)
    if name in ALIASES:
        return Step(ALIASES[name])
    match = re.fullmatch(r"(?:open|launch|start|run) (?:the )?(.+?)(?: please)?", name)
    if match and match[1] in APPS:
        return Step("open", match[1])
    match = re.fullmatch(r"(?:complete|finish|dismiss) (?:task |reminder )?#?([0-9]{1,9})", name)
    if match:
        return Step("complete", match[1])
    match = re.fullmatch(
        r"remind me in ([1-9][0-9]{0,4}) (second|minute|hour|day)s? (?:to )?(.+)", text, re.I
    )
    if match:
        seconds = int(match[1]) * {"second": 1, "minute": 60, "hour": 3600, "day": 86400}[match[2].lower()]
        if seconds <= 366 * 86400:
            return Step("reminder", match[3], seconds)
        raise ValueError("Choose a reminder within 366 days.")
    from backend.personal_memory import SAVE, SECRET
    if re.fullmatch(SAVE, text, re.I) or (re.match(r"remember\b", text, re.I) and SECRET.search(text)):
        raise ValueError("Use the personal memory command separately without secrets.")
    for prefix, kind in (
        ("remember", "note"),
        ("take a note", "note"),
        (r"(?:add|create) (?:a )?task to", "task"),
        ("add a task", "task"),
        ("add task", "task"),
        ("search the web for", "search"),
        ("search for", "search"),
        ("find related notes about", "related"),
        ("find files named", "find"),
        ("search notes for", "recall"),
    ):
        match = re.fullmatch(prefix + r"[:, ]+(.+)", text, re.I)
        if match:
            if kind=="search":
                from backend.task_intent import search_query
                return Step(kind, search_query(match[1]))
            return Step(kind, match[1])
    from backend.live_apps import parse_app

    return parse_app(name)


def plan(text):
    if re.match(r"for each app\b", text, re.I):
        from backend.live_routines import app_loop
        return [Step("app_work", app_loop(text)[2])]
    from backend.live_apps import window_references
    windows = window_references(text)
    if windows:
        return windows
    text = re.sub(r"^open (?:ms |microsoft )?paint (?:and )?then (draw|sketch) ", r"\1 ", text, flags=re.I)
    single = parse(text)
    if single and single.kind=="insert":
        if not single.value.isprintable() or len(single.value)>500:
            raise ValueError("Use a single line of up to 500 printable characters.")
        return [single]
    if single and single.kind=="react_preview":
        return [single]
    if single and single.kind=="project_note":
        if len(single.value)>500 or not single.value.isprintable():
            raise ValueError("Use up to 500 printable characters for a project note.")
        return [single]
    if single and single.kind in {"file_append", "file_rename", "file_group"}:
        if len(single.value) > 1000 or not single.value.isprintable():
            raise ValueError("Use up to 1000 printable characters.")
        return [single]
    if single and single.kind in {"app_work", "builder"}:
        if len(single.value)>1450 or not single.value.isprintable():
            raise ValueError("Use a single line of up to 1450 characters.")
        return [single]
    if single and single.kind == "desktop_research":
        return [single]
    if single and single.kind == "compare_pages":
        if len(single.value) > 1010 or not single.value.isprintable():
            raise ValueError("Use two short public HTTPS links.")
        return [single]
    if single and single.kind == "app_goal":
        if not single.value.isprintable():
            raise ValueError("Use a single line for app settings.")
        return [single]
    if single and single.kind in {"python_program","python_function","python_repair","editor_project"}:
        if len(single.value) > 1200 or not single.value.isprintable():
            raise ValueError("Use up to 1200 printable characters for a local project.")
        return [single]
    parts = re.split(r"\s+(?:and )?then\s+", " ".join(text.split()), flags=re.I)
    steps = []
    for part in parts:
        reference=re.fullmatch(r"(focus|switch to|minimize|maximize|restore|close) (?:it|that window|the same window)[.!?]?",part,re.I)
        if reference and steps and steps[-1]:
            previous=steps[-1]
            if previous.kind in ("open","installed","named_window"):
                name=previous.value.split(" ",1)[1] if previous.kind=="named_window" else previous.value
                part=reference[1]+" "+name
        steps.append(parse(part))
    if not any(steps):
        return []
    if len(parts) > 5 or not all(steps):
        raise ValueError("Use up to five supported commands joined by 'then'. Nothing ran.")
    if len(steps) > 1 and any(s.kind in LOCAL_ACTIONS - COMPOSABLE for s in steps):
        raise ValueError("Submit desktop-only actions individually.")
    if any(len(s.value) > 200 or not s.value.isprintable() for s in steps):
        raise ValueError("Use up to 200 printable characters per command.")
    return steps


def notebook(step):
    DB.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        return notebook_in(db, step)


def notebook_in(db, step, *, limit=10):
    """Use the caller's transaction so a scheduled run and its effects commit together."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, kind TEXT, body TEXT, due REAL, done INTEGER DEFAULT 0)"
    )
    if step.kind in ("note", "task", "reminder"):
        due = time.time() + step.delay if step.delay else None
        row = db.execute("INSERT INTO items(kind,body,due) VALUES (?,?,?)", (step.kind, step.value, due))
        return f"Saved {step.kind} #{row.lastrowid}" + (
            f" for {datetime.fromtimestamp(due):%b %d %H:%M:%S}" if due else ""
        )
    if step.kind == "complete":
        row = db.execute("UPDATE items SET done=1 WHERE id=? AND kind!='note' AND done=0", (step.value,))
        return f"Completed #{step.value}." if row.rowcount else "No matching open item."
    if step.kind == "due":
        return db.execute(
            "SELECT id,body FROM items WHERE kind='reminder' AND due<=? AND done=0 ORDER BY due LIMIT 10",
            (time.time(),),
        ).fetchall()
    kind = "note" if step.kind == "recall" else step.kind.split()[1][:-1]
    rows = db.execute(
        "SELECT id,body,due FROM items WHERE kind=? AND done=0 AND instr(lower(body),lower(?))>0 ORDER BY due,id DESC LIMIT ?",
        (kind, step.value, limit),
    )
    return (
        "\n".join(
            f"#{i} {body}" + (f" · {datetime.fromtimestamp(due):%b %d %H:%M}" if due else "")
            for i, body, due in rows
        )
        or f"No matching {kind}s."
    )


def health():
    disk = shutil.disk_usage(Path.home())
    battery = psutil.sensors_battery()
    return (
        f"{datetime.now():%A, %b %d, %H:%M} · CPU {psutil.cpu_percent(0.2)}% · "
        f"RAM {psutil.virtual_memory().percent}% · Disk space: {disk.free / 2**30:.1f} GiB free"
        + (f" · Battery {battery.percent:.0f}%" if battery else "")
    )


def execute(step):
    if step.kind == "portfolio_visits":
        from backend.portfolio_visits import report
        return report(step.value) if step.value else report()
    if step.kind == "health":
        return health()
    if step.kind == "briefing":
        return f"{health()}\nTasks\n{notebook(Step('list tasks'))}\nReminders\n{notebook(Step('list reminders'))}"
    if step.kind == "media":
        code = MEDIA[step.value]
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)
        return f"Sent {step.value}."
    if step.kind == "search":
        if not webbrowser.open("https://duckduckgo.com/?q=" + quote_plus(step.value)):
            raise OSError()
        return "Sent the search to the browser."
    if step.kind == "find":
        matches = []
        for folder in ("Desktop", "Documents", "Downloads"):
            root = Path.home() / folder
            if root.is_dir():
                for entry in root.iterdir():
                    if step.value.casefold() in entry.name.casefold() and entry.is_file():
                        matches.append(f"{folder}/{entry.name}")
                        if len(matches) == 10:
                            return "\n".join(matches)
        return "\n".join(matches) or "No matching files at the top level."
    return notebook(step)
