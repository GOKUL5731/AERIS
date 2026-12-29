"""Bundled MCP servers. Configuration stores grants and versions, never commands."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from datetime import datetime, timezone

from ..core.event_bus import EventBus

PLUGIN = Path.home()/".aeris-diagnostics"
SERVERS = {
    "diagnostics": {
        "sha256":"e661b7e69a9c568862eaea56cd9aff02446a86dff2f45efeb92fc059f935d8b0",
        "name":"Aeris Diagnostics", "version":"2.0", "file":"diagnostics.py",
        "permission":"Read total RAM, CPU and installation drive usage on this PC.",
        "tools":{"memory_status":"", "cpu_status":"", "disk_status":""},
    },
    "github": {
        "sha256":"fa0e9bcdc232706c110369a288cff330358e5178f8218e78be5b2babd16f8ca9",
        "name":"Aeris GitHub", "version":"1.0", "file":"github_public.py",
        "permission":"Send the supplied topic or repository name to api.github.com. Public data only.",
        "tools":{"repository_info":"repository", "find_repositories":"topic"},
    },
}
LOCK = threading.Lock()


def parse(text):
    if text.lower() in ("list plugins","show plugins","list mcp servers","show mcp tools"):
        return "list"
    match = re.fullmatch(r"(install|enable|disable|remove|update|test|run|inspect) (diagnostics|github) plugin", text, re.I)
    if match:
        return " ".join(match.groups()).lower()
    match = re.fullmatch(r"(enable|disable|run) (diagnostics|github) tool (\w+)(?: (.+))?",text,re.I)
    if match:
        return " ".join([match[1].lower(),match[2].lower(),match[3].lower(),match[4] or ""]).strip()
    match = re.fullmatch(r"set (diagnostics|github) (?:plugin )?timeout (10|20|30|60)(?: seconds)?",text,re.I)
    if match:
        return f"timeout {match[1].lower()} {match[2]}"


def path(key):
    return PLUGIN if key == "diagnostics" else PLUGIN.with_name(PLUGIN.name+"-"+key)


def script(key):
    return Path(__file__).with_name(SERVERS[key]["file"])


def digest(key):
    return hashlib.sha256(script(key).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read(key):
    file = path(key)
    if not file.exists():
        return {}
    try:
        text = file.read_text(encoding="utf8")
        if key == "diagnostics" and text == "memory_status":
            # Existing installations granted RAM only. No new grant on upgrade.
            spec = SERVERS[key]
            return dict(enabled=True,tools=["memory_status"],version=spec["version"],timeout=20,
                        schemas={},digest=spec["sha256"])
        data = json.loads(text)
        if not (isinstance(data,dict) and isinstance(data.get("enabled"),bool)
                and isinstance(data.get("tools"),list) and all(t in SERVERS[key]["tools"] for t in data["tools"])
                and data.get("timeout") in (10,20,30,60)
                and isinstance(data.get("schemas"),dict) and isinstance(data.get("version"),str)):
            raise ValueError()
        return data
    except (ValueError,TypeError,OSError):
        return {"enabled":False,"tools":[],"version":"legacy","timeout":20,"schemas":{}}


def write(key, data):
    file = path(key)
    file.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf8", delete=False, dir=file.parent) as tmp:
        json.dump(data,tmp)
    try:
        os.replace(tmp.name,file)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def current(key, data):
    return bool(data and data["version"] == SERVERS[key]["version"] and script(key).is_file()
                and data.get("digest") == digest(key) == SERVERS[key]["sha256"])


def inventory():
    rows = []
    for key, spec in SERVERS.items():
        state = read(key)
        valid = current(key,state)
        enabled = bool(valid and state["enabled"])
        health = state.get("health","Untested")
        status = ("AVAILABLE" if not state else "UPDATE" if not valid else "DISABLED" if not enabled
                  else "ERROR" if health == "Failed" else "READY")
        rows.append(dict(id=key, name=spec["name"], type="Local MCP · stdio", status=status,
                         version=spec["version"], installed=state.get("version"), enabled=enabled,
                         timeout=state.get("timeout",20), permission=spec["permission"],
                         checked=state.get("checked"), health=health if valid else "Untested",
                         capabilities=list(spec["tools"]), tools=[
                             dict(name=t, argument=arg, enabled=enabled and t in state["tools"],
                                  granted=t in state.get("tools",[]),
                                  schema=state.get("schemas",{}).get(t) if valid else None)
                             for t,arg in spec["tools"].items()]))
    return rows


async def exchange(key, tool, arguments, stop):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-I",str(script(key).resolve())])
    with open(os.devnull,"w") as errors:
        async with stdio_client(params,errlog=errors) as (reader,writer), ClientSession(reader,writer) as session:
            await session.initialize()
            listed = await session.list_tools()
            expected = SERVERS[key]["tools"]
            if (listed.nextCursor or len(listed.tools) != len(expected)
                    or {t.name for t in listed.tools} != set(expected)):
                raise ValueError("Unexpected MCP tools")
            schemas = {}
            for item in listed.tools:
                schema = item.inputSchema
                arg = expected[item.name]
                required = {arg} if arg else set()
                fields = schema.get("properties",{})
                if (schema.get("type") != "object" or set(fields) != required
                        or set(schema.get("required",[])) != required
                        or (arg and fields[arg].get("type") != "string")):
                    raise ValueError("Unexpected tool parameters")
                schemas[item.name] = schema
            if not tool:
                return schemas, ""
            stop()
            result = await session.call_tool(tool, arguments)
            if result.isError or len(result.content) != 1 or result.content[0].type != "text":
                raise ValueError("Invalid response")
            text = result.content[0].text
            if not text.strip() or len(text) > 2500:
                raise ValueError("Invalid output length")
            return schemas, text


def manage(action, stop=lambda:None):
    if not LOCK.acquire(False):
        return "Another plugin request is running. Try again shortly."
    try:
        return _manage(action,stop)
    finally:
        LOCK.release()


def _manage(action, stop):
    stop()
    if action == "list":
        return "\n".join(f"{p['name']} · {p['status']} · {p['version']} · {p['permission']}\n" +
                         ", ".join(t["name"] + (" (off)" if not t["enabled"] else "") for t in p["tools"])
                         for p in inventory())
    parts = action.split(" ",3)
    op = parts[0]
    key = parts[1] if len(parts)>1 else "diagnostics"
    if key not in SERVERS:
        raise ValueError("Unknown plugin")
    spec = SERVERS[key]
    title = spec["name"]+" plugin"
    state = read(key)
    target = parts[2] if len(parts)>2 else ""
    value = parts[3] if len(parts)>3 else ""
    if op == "inspect":
        plugin = next(p for p in inventory() if p["id"] == key)
        return f"{title} · {plugin['status']}\n{spec['permission']}\n" + "\n".join(spec["tools"])
    if op == "remove":
        path(key).unlink(missing_ok=True)
        return title+" disabled and removed."
    if not state and op != "install":
        return "Stopped. Install the "+key+" plugin first."
    if op == "install" and state:
        return "Already installed. Use Update to verify the bundled version."
    if op in ("enable","disable"):
        if op == "enable" and not current(key,state):
            return "Stopped. Update this plugin before enabling it."
        on = op == "enable"
        if target:
            if target not in spec["tools"] or value:
                return "Stopped. Choose a listed tool."
            grants = set(state["tools"])
            (grants.add if on else grants.discard)(target)
            state["tools"] = sorted(grants)
        else:
            state["enabled"] = on
        write(key,state)
        return (target or title) + (" enabled." if on else " disabled.")
    if op == "timeout" and target in {"10","20","30","60"}:
        state["timeout"] = int(target)
        write(key,state)
        return f"{title} timeout set to {target} seconds."
    if op not in ("run","test","install","update"):
        return "Stopped. Unsupported plugin operation."
    if op in ("test","run") and not (current(key,state) and state["enabled"]):
        return "Stopped. Enable or update the plugin first."
    tool = ""
    args = {}
    if op == "run":
        tool = target or ("memory_status" if key == "diagnostics" else "")
        if not tool:
            return "Use Run GitHub tool repository_info owner/repository."
        if tool not in spec["tools"] or tool not in state["tools"]:
            return "Stopped. This tool is disabled or unknown."
        field = spec["tools"][tool]
        if field:
            from backend.personal_memory import SECRET
            pattern = r"[\w-]{1,39}/[\w.-]{1,100}" if field=="repository" else r"[\w .+#-]{1,80}"
            if not re.fullmatch(pattern,value) or SECRET.search(value) or value.split("/")[-1] in (".",".."):
                return "Stopped. Enter a public "+field+" without credentials or links."
            args[field] = value
        elif value:
            return "Stopped. This tool takes no input."
    if op == "install" and key == "diagnostics":
        tool = "memory_status"
    original = digest(key)
    if original != spec["sha256"] or script(key).is_symlink():
        return "Stopped. The bundled server does not match the reviewed version."
    stamp = datetime.now(timezone.utc).isoformat()
    try:
        schemas, result = asyncio.run(asyncio.wait_for(exchange(key,tool,args,stop),state.get("timeout",20)))
    except Exception as error:
        stop()
        if state and current(key,state):
            state.update(health="Failed", checked=stamp)
            write(key,state)
        return ("Stopped. Plugin timed out." if isinstance(error,asyncio.TimeoutError)
                else "Stopped. The server or tool failed its check. Check the connection and retry.")
    stop()
    if original != digest(key) or state != read(key):
        return "Stopped. Plugin changed during the request."
    if op in ("install","update"):
        if not state:
            state = dict(timeout=20,enabled=True,tools=list(spec["tools"]))
        elif state["version"]=="legacy":
            state["tools"] = []
        state.update(digest=original,version=spec["version"])
    state.update(schemas=schemas,health="Passed",checked=stamp)
    write(key,state)
    if op == "run":
        return result
    return f"{title} {dict(install='installed',update='updated',test='tested')[op]}. {len(schemas)} tools verified. " + result


class MCPManager:
    def __init__(self, bus: EventBus):
        self.bus = bus
        self.started = False

    async def start(self):
        self.started = True
        self.bus.publish("mcp.started",self.health(),"mcp")

    async def stop(self):
        self.started = False
        self.bus.publish("mcp.stopped",{}, "mcp")

    def get_all_tools(self):
        return [dict(name=t["name"],server=p["name"],read_only=True,inputSchema=t["schema"])
                for p in inventory() for t in p["tools"] if t["enabled"]]

    def health(self):
        plugins = inventory()
        return dict(ok=all(p["status"] not in ("ERROR","UPDATE") for p in plugins),
                    started=self.started,configured=any(p["enabled"] for p in plugins),
                    message="Bundled servers run on demand.",tools=len(self.get_all_tools()))
