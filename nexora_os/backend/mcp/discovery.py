"""Rank reviewed plugin capabilities without loading server code or changing grants."""
import ast
import hashlib
import math
import re

from backend import mcp


def question(command):
    match=re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?(?:"
        r"(?:find|suggest|recommend|choose|show)(?: me)? (?:an? |the |my )?(?:best )?(?:MCP )?(?:tools?|plugins?) (?:for|to|that can)"
        r"|(?:what|which) (?:MCP )?(?:tools?|plugins?) (?:can(?: I use to| help me)?|could|will|should I use to))"
        r" (.{2,300})",command.strip().rstrip("?.!"),re.I)
    return match[1] if match else None


def catalog():
    for plugin in mcp.inventory():
        key=plugin["id"]
        path=mcp.script(key)
        try:
            if path.is_symlink():
                continue
            raw=path.read_bytes().replace(b"\r\n",b"\n")
            if hashlib.sha256(raw).hexdigest()!=mcp.SERVERS[key]["sha256"]:
                continue
            docs={item.name:ast.get_docstring(item) for item in ast.parse(raw).body
                  if isinstance(item,(ast.FunctionDef,ast.AsyncFunctionDef))}
        except (ValueError,OSError,SyntaxError):
            continue
        for tool in plugin["tools"]:
            name=tool["name"]
            description=docs.get(name)
            if description:
                yield plugin,tool,description


FILLER=set("a an me can i for to what is get my on the this are and do with how much from without currently current local use using show check find read return up one total your of information pc tool plugin help".split())


def words(text):
    return set(re.findall(r"[^\W_]+",text.casefold()))-FILLER


def rank(query,stop):
    from backend.learned_documents import embeddings
    items=list(catalog())
    wanted=words(query)
    if not items or not wanted:
        return []
    stop()
    labels=[f"{p['name']} {t['name'].replace('_',' ')}. {desc}" for p,t,desc in items]
    vector,*rows=embeddings([query,*labels],stop)
    stop()
    hits=[]
    for label,item,row in zip(labels,items,rows,strict=True):
        # Exclude negative qualifiers such as "without listing processes".
        terms=words(label.split(" without ")[0])
        overlap=len(terms & wanted)
        similarity=0.
        if vector and row and len(vector)==len(row):
            similarity=math.fsum(x*y for x,y in zip(vector,row))
        if not overlap and similarity<.58:
            continue
        score=similarity+overlap/len(wanted)
        hits.append((score,item))
    hits.sort(key=lambda hit:hit[0],reverse=True)
    return [item for score,item in hits[:3] if score>=hits[0][0]-.28]


def suggest(query,stop):
    from backend.personal_memory import SECRET
    result=dict(kind="system",private=True,silent=True,input_kind="plugin",verified=False)
    if SECRET.search(query):
        return dict(result,reply="Remove private credentials from the tool description and try again.")
    matches=rank(query,stop)
    if not matches:
        return dict(result,reply="I couldn't match that request to a reviewed plugin. Ask “Show MCP tools” to see the catalog.")
    lines=[]
    actions=[]
    for plugin,tool,description in matches:
        key,name=plugin["id"],tool["name"]
        status=plugin["status"]
        if status=="READY" and not tool["enabled"]:
            status="DISABLED"
        label={"AVAILABLE":"Available to install","READY":"Ready","DISABLED":"Disabled",
               "ERROR":"Last check failed","UPDATE":"Update required"}[status]
        lines.append(f"{plugin['name']} · {name} · {label}\n{description}\n{plugin['permission']}")
        if status=="READY":
            command=f"Run {key} tool {name}"
            if tool["argument"]:
                lines.append(f"Use “{command} <{tool['argument']}>”.")
            else:
                actions.append(dict(label="Run "+name.replace("_"," "),command=command))
        elif not any(item["command"]==f"Inspect {key} plugin" for item in actions):
            actions.append(dict(label="Inspect "+plugin["name"],command=f"Inspect {key} plugin"))
    return dict(result,verified=True,reply="\n\n".join(lines)+"\n\nNo tools ran.",plugin_actions=actions)
