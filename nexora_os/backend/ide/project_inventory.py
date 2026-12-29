"""Read manifest names and package structure without running repository code."""
from collections import defaultdict
import json
import re

from .project_suite import layout, ENGINES, MARKERS
from .js_project import SUFFIXES
from .python_sandbox import VerificationError


def dependency_names(path):
    if path.stat().st_size > 512000:
        raise ValueError("Large manifest")
    text = path.read_text(encoding="utf-8-sig")
    filename = path.name.lower()
    if filename == "package.json":
        parsed = json.loads(text)
        names = set()
        for section in ("dependencies","devDependencies","peerDependencies","optionalDependencies"):
            items = parsed.get(section,{})
            if not isinstance(items,dict):
                raise ValueError("Invalid dependency list")
            names.update(items)
        return {n for n in names if re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]{1,100}",n,re.ASCII)}
    if filename == "pyproject.toml":
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        cfg = tomllib.loads(text)
        lines = cfg.get("project",{}).get("dependencies",[])
        if not isinstance(lines,list):
            raise ValueError("Invalid dependency list")
        poetry = cfg.get("tool",{}).get("poetry",{}).get("dependencies",{})
        lines = [*lines,*(n for n in poetry if n != "python")]
    else:
        lines = text.splitlines()
    names = set()
    for line in lines:
        match = re.match(r"^\s*([A-Za-z0-9][\w.-]{0,99})(?=\s*(?:$|[;#@=<>\[!~]))",line,re.ASCII)
        if match:
            names.add(match[1])
    return names


def inventory(root,paths,stop):
    lines = []
    packages = defaultdict(set)
    problems = []
    sources = {}
    for path in paths:
        stop()
        rel = path.relative_to(root)
        if path.suffix in (".py", *SUFFIXES):
            sources[rel.as_posix()] = None
        for engine,names in MARKERS.items():
            if path.name.lower() not in names:
                continue
            try:
                packages[engine,rel.parent.as_posix()].update(dependency_names(path))
            except (ValueError,TypeError,RecursionError,OSError,AttributeError,ImportError):
                problems.append(rel.as_posix())
    for (engine,base),deps in sorted(packages.items())[:12]:
        names = sorted(deps,key=str.casefold)
        if names:
            lines.append(f"{engine} ({base}) · {len(names)} declared dependencies · "
                         + ", ".join(names[:12]) + (" …" if len(names)>12 else ""))
    if problems:
        lines.append("Could not inspect dependencies in "+", ".join(problems[:6]))
    if not sources:
        return lines
    try:
        units, missing = layout(root,sources,stop)
    except VerificationError as error:
        return [*lines,str(error)]
    for label,(engine,paths) in units.items():
        count = len(ENGINES[engine].test_files(paths))
        lines.append(f"{label} · {count} test file" + ("s" if count!=1 else ""))
    if missing:
        lines.append("No test files found in " + ", ".join(missing[:8]))
    return lines
