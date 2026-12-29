"""Request-local progress for ordered Windows control workflows.

Only counts and states may leave the request. A checkpoint offset counts
verified steps before the pending action, never the action being checked.
"""
from contextvars import ContextVar

turn = ContextVar("workflow_turn", default=None)


def mark(parts, index, offset, state="running", *, checking=False):
    item = turn.get()
    if item is None or not parts or not all(isinstance(p, str) for p in parts):
        return
    from backend.app_work import parse
    parsed = [parse(p) for p in parts]
    if not all(parsed):
        return
    sizes = [len(p[1]) for p in parsed]
    total = sum(sizes)
    if total < 2 or not 0 <= index < len(parts) or not 0 <= offset <= sizes[index]:
        return
    count = sum(sizes[:index]) + offset
    # Single assignment so the activity endpoint never reads a partial update.
    item["workflow"] = dict(total=total, verified=count, app=index+1,
                            apps=len(parts), state=state, checking=checking)


def checkpoint(saved, state):
    q = saved.question
    if not (q.window_plan or q.setting_request or q.single_action):
        mark(saved.parts, saved.index, q.offset, state, checking=bool(q.effect))


def finish(item, result):
    progress = item.get("workflow")
    if not progress:
        return
    if progress["state"] == "running":
        progress = dict(progress, state="stopped")
    result["workflow"] = progress
    if not result.get("choice"):
        result["verified"] = progress["state"] == "completed"
        if not result["verified"]:
            done, total = progress["verified"], progress["total"]
            result["spoken_summary"] = (
                f"I verified {done} of {total} steps. "
                + ("The last action is still unverified. I didn't repeat it." if progress["checking"]
                   else "I stopped before finishing the workflow.")
            )
