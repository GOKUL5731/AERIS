"""Local, read-only source analysis. Never import the selected project."""
import ast
from collections import defaultdict,Counter
from datetime import datetime
from pathlib import Path, PurePosixPath
import posixpath
import re
import uuid

from backend import live_files, live_projects, live_workbench, project_memory
from . import js_inspection, js_project, project_inventory, project_tests, recent_project
from . import project_architecture


def parse(command):
    text = command.rstrip(" .!?")
    if re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?"
        r"(?:(?:what|which) tests? (?:should I run|are affected|cover (?:my |the )?changes)"
        r"|what should I test|(?:show|find|recommend|list)(?: me)? (?:affected|related|impacted) tests)"
        r"(?: (?:in|for|on) (?:my |the |this )?(?:(?:last|previous|recent) )?project)?"
        r"(?: (?:since (?:my |the )?(?:last )?checkpoint|after (?:my |the )?changes|first))?", text, re.I):
        return True, ("test_impact",)
    architecture=project_architecture.parse(text)
    if architecture:
        return architecture
    if re.fullmatch(r"(?:document|(?:write|generate|create|make) (?:a )?(?:readme|project guide|documentation) for) (?:my |the )?(?:(?:last|previous|recent) )?project", text, re.I):
        return bool(re.search(r"\b(last|recent|previous)\b", text, re.I)), None
    match = re.fullmatch(r"(?:what depends on|which files (?:use|import)) ([\w./ -]+) in (?:my |the )?(?:(last|recent|previous) )?project", text, re.I)
    if match:
        return bool(match[2]), match[1].strip()


def python_outline(path):
    if path.stat().st_size > 512000:
        raise ValueError
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    symbols, imports = [], []
    for node in tree.body:
        if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            symbols.append((node.name,node.lineno))
            if isinstance(node,ast.ClassDef):
                symbols.extend((node.name+"."+child.name,child.lineno) for child in node.body
                               if isinstance(child,(ast.FunctionDef,ast.AsyncFunctionDef)) and not child.name.startswith("_"))
    def collect(node,scope):
        if isinstance(node,ast.Import):
            imports.extend(((0,item.name),scope,node.lineno) for item in node.names)
        elif isinstance(node,ast.ImportFrom):
            if node.module:
                imports.append(((node.level,node.module),scope,node.lineno))
            for item in node.names:
                module=".".join(filter(None,[node.module,item.name]))
                imports.append(((node.level,module),scope,node.lineno))
        elif isinstance(node,ast.If):
            test=node.test
            guard=(isinstance(test,ast.Name) and test.id=="TYPE_CHECKING" or
                   isinstance(test,ast.Attribute) and test.attr=="TYPE_CHECKING")
            nested="conditional" if scope=="module" else scope
            for child in node.body:
                collect(child,"type guard" if guard else nested)
            for child in node.orelse:
                collect(child,nested)
        else:
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and scope!="type guard":
                scope="function"
            elif isinstance(node,(ast.Try,ast.For,ast.While,ast.With,ast.Match)) and scope=="module":
                scope="conditional"
            for child in ast.iter_child_nodes(node):
                if isinstance(child,(ast.stmt,ast.ExceptHandler,ast.match_case)):
                    collect(child,scope)
    collect(tree,"module")
    return symbols[:100], imports


def links(name, imports, known):
    parent = posixpath.dirname(name)
    for item in imports:
        if isinstance(item,tuple):
            level, module = item
            roots = [posixpath.normpath(posixpath.join(parent,"../"*(level-1)))] if level else ["","src"]
            candidates = []
            for root in roots:
                base = posixpath.normpath(posixpath.join(root,module.replace(".","/")))
                candidates.extend([base+".py",base+"/__init__.py"])
        elif item.startswith(("./","../")):
            base = posixpath.normpath(posixpath.join(parent,item))
            candidates = [base]
            if base.endswith(".js"):
                candidates.extend([base[:-3]+ext for ext in (".ts",".tsx")])
            candidates.extend(base+tail+ext for tail in ("","/index") for ext in js_inspection.EXTENSIONS)
        else:
            continue
        for candidate in candidates:
            if candidate in known:
                if candidate != name:
                    yield candidate
                break


def consumers(reverse, seeds):
    seen = set(seeds)
    pending = list(seen)
    while pending:
        for name in reverse.get(pending.pop(),()):
            if name not in seen:
                seen.add(name)
                pending.append(name)
    return seen - set(seeds)


def listed(items,limit=8):
    values = sorted(items)
    return (", ".join(values[:limit]) or "none found") + (f" (+{len(values)-limit} more)" if len(values)>limit else "")


def code(value):
    return chr(96)+str(value).replace(chr(96),"'")+chr(96)


def run(task,stop):
    recent,target = task
    if recent:
        root,binding,baseline = recent_project.selected()
    else:
        root = live_workbench.picker("folder")
        if not root:
            return False,"No folder selected."
        baseline = {}
    identity = project_memory.identity(root)
    current = project_memory.signature(root,stop)
    if not current:
        return False,"I found no supported source files in this folder."
    known = current.keys() | baseline.keys()
    query=target if isinstance(target,tuple) else None
    if target and not query:
        matches = sorted(n for n in known if n.casefold()==target.casefold() or
                         ("/" not in target and Path(n).name.casefold()==target.casefold()))
        if len(matches)!=1:
            return False,("Use a relative path to choose between "+listed(matches)) if matches else "I couldn't find that file in the project."
        target = matches[0]
    for name in current:
        if (root/name).stat().st_nlink != 1:
            return False,"I found a linked file. Choose a standalone project copy."
    js = {}
    runtime_dirs=tuple(n[:-5] for n in current if re.search(r"/lib/python3\.\d+/os\.py$",n,re.I)
                       and n[:-5]+"site.py" in current)
    def bundled(name):
        parts=PurePosixPath(name.casefold()).parts
        return name.startswith(runtime_dirs) or any(p.endswith(("-dist","_dist")) for p in parts[:-1])
    def priority(name):
        return (bundled(name), "src" not in PurePosixPath(name).parts, name)
    # Avoid allocating parser budget to shipped runtimes in the overview. Keep
    # these files accessible for explicit path, impact and source map requests.
    scan=current.keys()
    if query and query[0]=="architecture":
        scan={name for name in current if not bundled(name)}
    reasons={}
    diagnostics=js_inspection.syntax_report(root,[root/n for n in sorted(scan,key=priority)],stop,outlines=js,skipped=reasons)
    tests = set(project_tests.test_files(n for n in scan if n.endswith(".py"))) | set(js_project.test_files(scan))
    reverse = defaultdict(set)
    forward = {}
    evidence = {}
    rows,dependencies,skipped = [],[],[]
    for name in sorted(scan):
        stop()
        path = root/name
        try:
            if path.name.lower() in ("package.json","requirements.txt","pyproject.toml"):
                packages = project_inventory.dependency_names(path)
                dependencies.append(f"- {code(name)} — {listed(map(code,packages),100)}")
                continue
            if path.suffix.lower()==".py":
                if path.stat().st_size>512000:
                    reasons[name]="file over 500 KiB"
                    skipped.append(name)
                    continue
                symbols,imports = python_outline(path)
            elif path.suffix.lower() in js_inspection.EXTENSIONS:
                if name not in js or js[name]["errors"]:
                    reasons.setdefault(name,"syntax error" if name in js else "parser unavailable")
                    skipped.append(name)
                    continue
                symbols,imports = js[name]["symbols"],js[name]["imports"]
            else:
                continue
        except SyntaxError:
            reasons[name]="syntax error"
            skipped.append(name)
            continue
        except (ValueError,TypeError,AttributeError,LookupError,RecursionError):
            reasons[name]="couldn't read or parse"
            skipped.append(name)
            continue
        edges=set()
        for item,phase,line in imports:
            for dep in links(name,[item],known):
                edges.add(dep)
                key=(name,dep)
                if key not in evidence or project_architecture.rank(phase)<project_architecture.rank(evidence[key][0]):
                    evidence[key]=(phase,line)
        forward[name]=edges
        for dep in edges:
            reverse[dep].add(name)
        rows.append(f"### {code(name)}\n\nLocal imports · {listed(map(code,edges),50)}\n\nPublic definitions · "+
                    (", ".join(code(f"{s} L{line}") for s,line in symbols) or "none found"))
    stop()
    if (identity!=project_memory.identity(root) or current!=project_memory.signature(root,stop)
            or (recent and recent_project.selected()[1]!=binding)):
        return False,"The project changed during inspection. Please retry."
    scope = "Static Python and JS/TS imports only. Aliases and dynamic imports may be missing. No tests or project code ran."
    if diagnostics:
        scope+="\n"+diagnostics[0]
    if skipped:
        counts=Counter(reasons.values())
        scope += "\nSkipped files · "+", ".join(f"{reason} ({n})" for reason,n in sorted(counts.items()))
        scope += "\n"+listed(skipped)
        errors=[name for name,reason in reasons.items() if reason=="syntax error"]
        if errors:
            scope+="\nSyntax errors · "+listed(errors)
    # Exclude deleted and unreadable files from the current architecture.
    # The impact analysis below still needs the original checkpoint.
    graph={name:{dep for dep in deps if dep in forward} for name,deps in forward.items()}
    if query and query[0]=="architecture" and len(scan)<len(current):
        scope+=f"\nArchitecture excludes {len(current)-len(scan)} files in bundled Python runtimes and distribution folders."
    if not query:
        excluded={name for name in graph if bundled(name)}
        if excluded:
            graph={name:deps-excluded for name,deps in graph.items() if name not in excluded}
            scope+=f"\nArchitecture excludes {len(excluded)} modules in bundled Python runtimes and distribution folders."
    if query:
        if query[0]=="test_impact":
            report=project_architecture.test_impact(current,baseline,forward,reverse,tests,evidence,stop)
            return True, f"{root.name} · {report}\n{scope}"
        if not graph:
            return False,"I couldn't map any supported modules. "+scope
        if query[0]=="path":
            ok,answer=project_architecture.trace(graph,*query[1:],stop,evidence)
            return ok,answer+"\n"+scope
        return True,project_architecture.overview(graph,tests,stop,evidence)+"\n"+scope
    if target:
        direct = reverse[target]
        affected = consumers(reverse,{target})
        return True,(f"{target}\nDirect imports by {listed(direct)}\nIndirect users · {listed(affected-direct)}"
                     f"\nRelated tests · {listed(affected & tests)}\n{scope}")
    if not rows and not dependencies:
        return False,"I couldn't map any supported modules or manifests. "+scope
    summary = f"{len(rows)} modules mapped · {len(tests)} test files detected"
    lines = [f"# {code(root.name)} · Project guide",datetime.now().astimezone().isoformat(timespec="minutes"),summary,scope]
    if skipped:
        lines.append("## Skipped files\n"+"\n".join(f"- {code(name)} — {reasons[name]}" for name in skipped))
    if recent:
        added,removed = current.keys()-baseline.keys(),baseline.keys()-current.keys()
        modified = {n for n in current.keys() & baseline.keys() if current[n]!=baseline[n]}
        changes = added|removed|modified
        related = tests & (changes|consumers(reverse,changes))
        summary += f"\n{len(changes)} change{'s' if len(changes)!=1 else ''} since checkpoint. Related tests · {listed(related)}"
        lines.append("## Since the saved checkpoint")
        for title,names in [("Added",added),("Modified",modified),("Removed",removed),("Related tests",related)]:
            lines.append(f"{title} ({len(names)}) · {listed(map(code,names),100)}")
    if graph:
        lines.extend(["## Architecture",project_architecture.overview(graph,tests,stop,evidence)])
    lines.extend(["## Detected tests",listed(map(code,tests),100),"## Declared packages",
                  "\n".join(dependencies) or "No supported manifest found.","## Source map",
                  "Up to 100 named definitions per module. L indicates the source line.",*rows])
    data = ("\n\n".join(lines)+"\n").encode()
    output = live_projects.ROOT
    if output.is_relative_to(root):
        return False,"Select a project subfolder so the guide can stay outside your sources."
    live_files.folder(output.parent)
    output.mkdir(exist_ok=True)
    live_files.folder(output)
    file = output/f"Project-guide-{uuid.uuid4().hex[:10]}.md"
    stop()
    with file.open("xb") as stream:
        stream.write(data)
    if file.read_bytes()!=data:
        return False,"I couldn't verify the saved guide."
    return True,f"{summary}\n{scope}\nSaved and verified the guide at {file}"
