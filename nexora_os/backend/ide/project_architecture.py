"""Analyze resolved local imports without loading or executing project modules."""
from collections import Counter, deque
from pathlib import PurePosixPath
import re


def parse(text):
    project=r"(?:my |the |this )?(?:(last|previous|recent) )?project"
    intro=r"(?:(?:can|could|would) you )?(?:please )?"
    for pattern in (
        r"(?:explain|analy[sz]e|map|show(?: me)?|describe) (?:the )?architecture (?:of|in|for) "+project,
        r"(?:explain|analy[sz]e|map|show(?: me)?|describe) "+project+r"(?:['’]s)? (?:architecture|structure|dependencies)",
        r"how is "+project+r" (?:structured|organi[sz]ed)",
        r"(?:find|show(?: me)?|check for|are there(?: any)?) (?:circular (?:imports|dependencies)|(?:dependency|import) cycles) in "+project,
    ):
        match=re.fullmatch(intro+pattern,text,re.I)
        if match:
            return bool(match[1]),("architecture",)
    file=r"([\w./ -]+\.(?:py|[cm]?[jt]sx?))"
    match=re.fullmatch(intro+r"(?:how does "+file+r" (?:depend on|import) "+file+
                       r"|trace (?:the )?(?:imports?|dependencies|dependency path) from "+file+" to "+file+
                       r") in "+project,text,re.I)
    if match:
        return bool(match[5]),("path",match[1] or match[3],match[2] or match[4])


def nearest(graph, seeds, stop):
    """For each reachable module, remember one step towards a closest seed."""
    queue=deque(sorted(seeds))
    parents={name:None for name in queue}
    while queue:
        stop()
        name=queue.popleft()
        for other in sorted(graph.get(name,())):
            if other not in parents:
                parents[other]=name
                queue.append(other)
    return parents


def test_impact(current, baseline, forward, reverse, tests, evidence, stop):
    from .project_guide import listed
    changes={name for name in current.keys() | baseline.keys() if current.get(name)!=baseline.get(name)}
    if not changes:
        return "No tracked changes since the latest checkpoint. Run the full suite for a fresh result."
    removed=baseline.keys()-current.keys()
    # Keep deleted targets in the graph. A surviving import can point to a
    # deleted file even though it cannot be shown in the current architecture.
    toward_change=nearest(reverse,changes,stop)
    toward_test=nearest(forward,tests,stop)
    related=tests & toward_change.keys()
    unlinked=changes-toward_test.keys()
    lines=[f"Files changed since the latest checkpoint · {len(changes)}\nRelated test files · {len(related)}"]
    if related:
        lines.append("Test files to check first · "+listed(related,12))
        lines.append("Why these tests are related")
    def describe(path):
        segments=[]
        for a,b in zip(path,path[1:]):
            _,line=evidence[(a,b)]
            segments.append(f"{a} L{line}")
        end=path[-1]
        kind="removed" if end in removed else "added" if end not in baseline else "modified"
        if len(segments)>6:
            segments=segments[:3]+[f"… {len(segments)-6} more imports …"]+segments[-3:]
        return " → ".join(segments+[f"{end} ({kind})"])
    shown=set()
    for test in sorted(related)[:12]:
        path=[test]
        while toward_change[path[-1]] is not None:
            path.append(toward_change[path[-1]])
        lines.append(describe(path))
        shown.add(path[-1])
    # Several changes may lead to the same test. Explain the additional ones.
    more=(changes-unlinked)-shown
    for name in sorted(more)[:8]:
        stop()
        path=[name]
        while toward_test[path[-1]] is not None:
            path.append(toward_test[path[-1]])
        lines.append(describe(path[::-1]))
    if len(more)>8:
        lines.append(f"{len(more)-8} more linked changes omitted.")
    if removed:
        lines.append("Review removed paths · "+listed(removed))
    if unlinked:
        lines.append("No static test link found · "+listed(unlinked))
        lines.append("Run the full suite and review these changes separately.")
    else:
        lines.append("Imports suggest which tests to run first. Only a test run can confirm behavior.")
    return "\n".join(lines)


def shortest(graph,start,end,stop):
    parents={start:None}
    queue=deque([start])
    while queue:
        stop()
        node=queue.popleft()
        for neighbor in sorted(graph[node]):
            if neighbor==end:
                path=[end,node]
                while parents[node] is not None:
                    node=parents[node]
                    path.append(node)
                return path[::-1]
            if neighbor not in parents:
                parents[neighbor]=node
                queue.append(neighbor)
    return []


def groups(graph,reverse,stop):
    # Iterative Kosaraju traversal handles deep projects without recursion.
    seen=set()
    order=[]
    for root in sorted(graph):
        if root in seen:
            continue
        stack=[(root,False)]
        while stack:
            stop()
            node,done=stack.pop()
            if done:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                stack.append((node,True))
                stack.extend((v,False) for v in graph[node] if v not in seen)
    while order:
        root=order.pop()
        if root not in seen:
            continue
        component={root}
        seen.remove(root)
        pending=[root]
        while pending:
            stop()
            node=pending.pop()
            new=reverse[node]&seen
            seen.difference_update(new)
            component.update(new)
            pending.extend(new)
        if len(component)>1:
            yield component


def rank(phase):
    return ("module","conditional","dynamic","function","type guard").index(phase)


def locations(path,evidence):
    if not evidence:
        return ""
    rows=[]
    for source,target in zip(path,path[1:]):
        phase,line=evidence[source,target]
        rows.append(f"{source} L{line} ({phase})")
    return "\nImport sites · "+" · ".join(rows)


def trace(graph,source,dest,stop,evidence=None):
    pair=[]
    for target in (source,dest):
        matches=sorted(n for n in graph if target.casefold() in (n.casefold(),PurePosixPath(n).name.casefold()))
        if not matches:
            return False,f"I couldn't map {target}. Check its relative path or the skipped files."
        if len(matches)>1:
            return False,"Which file did you mean? Use a relative path from "+", ".join(matches[:8])
        pair.append(matches[0])
    path=shortest(graph,*pair,stop)
    if not path:
        return True,f"I found no resolved import path from {pair[0]} to {pair[1]}."
    return True,"Shortest import path · "+" → ".join(path)+locations(path,evidence)


def overview(graph,tests,stop,evidence=None):
    reverse={n:set() for n in graph}
    crossings=Counter()
    for name,deps in graph.items():
        stop()
        folder=PurePosixPath(name).parent
        for dep in deps:
            reverse[dep].add(name)
            other=PurePosixPath(dep).parent
            if folder!=other:
                crossings[str(folder),str(other)]+=1
    lines=[f"{len(graph)} modules · {sum(map(len,graph.values()))} resolved local imports"]
    roots=sorted((n for n in graph if n not in tests and not reverse[n] and graph[n]),
                 key=lambda n:(-len(graph[n]),n))
    if roots:
        lines.append("Start reading here (no local importers) · "+", ".join(roots[:5]))
    shared=sorted(((len(users-tests),n) for n,users in reverse.items() if len(users-tests)>=2),
                  key=lambda item:(-item[0],item[1]))
    if shared:
        lines.append("Shared modules · "+", ".join(f"{n} ({count} importers outside tests)" for count,n in shared[:5]))
    if crossings:
        lines.append("Folder dependencies · "+", ".join(f"{a} → {b} ({n})" for (a,b),n in
                    sorted(crossings.items(),key=lambda row:(-row[1],row[0]))[:5]))
    cycles=sorted(groups(graph,reverse,stop),key=lambda c:(-len(c),min(c)))
    lines.append(f"Circular import groups · {len(cycles)}")
    if cycles and evidence:
        # Filtering a sample loop can miss a second, eager loop within the same group.
        direct={n:{d for d in deps if evidence[n,d][0]=="module"} for n,deps in graph.items()}
        back={n:{d for d in users if n in direct[d]} for n,users in reverse.items()}
        eager=sorted(groups(direct,back,stop),key=lambda c:(-len(c),min(c)))
        lines.append(f"Groups with module-level cycles · {len(eager)}")
        for component in eager[:3]:
            start=min(component)
            loop=shortest({n:direct[n]&component for n in component},start,start,stop)
            lines.append("Check initialization order · "+" → ".join(loop[:12])+(" …" if len(loop)>12 else "")
                         +locations(loop[:12],evidence))
        if not eager:
            lines.append("No loop used only unconditional module-level imports. Check the call sites before changing startup code.")
    for component in cycles[:5]:
        start=min(component)
        local={name:graph[name]&component for name in component}
        path=shortest(local,start,start,stop)
        if len(path)>12:
            lines.append(f"{len(component)} files · cycle begins "+" → ".join(path[:10])+" → …")
        else:
            lines.append(f"{len(component)} files · "+" → ".join(path))
        lines[-1]+=locations(path[:10] if len(path)>12 else path,evidence)
    if cycles:
        lines.append("Review the loops for initialization order issues. A static cycle alone doesn't prove a runtime failure.")
    return "\n".join(lines)
