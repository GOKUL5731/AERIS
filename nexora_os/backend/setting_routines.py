"""Save verified end states and rebind them to current UI Automation controls."""
import re
import time

PREFIX = "Settings together: "
KINDS = {"check": "checkbox", "uncheck": "checkbox", "select tab": "tab",
         "select option": "option", "expand": "item", "collapse": "item"}


def parse(command):
    from backend import app_work, live_routines, live_apps

    if not command.startswith(PREFIX) or len(command) > 850 or not command.isprintable():
        return
    body = command[len(PREFIX):]
    if app_work.is_chain(body) or live_routines.replay_command((body,)) != body:
        return
    app, actions = app_work.parse(body)
    if live_apps.BLOCKED.search(app) or len(actions) > 5:
        return
    names = set()
    desired = []
    for step in actions:
        label, verb = step["label"], step["verb"]
        if (verb not in KINDS or step["expected"] or label.casefold() in names
                or re.search(r"\b(?:then|otherwise)\b", label, re.I)):
            return
        names.add(label.casefold())
        desired.append((verb, label))
    if sum(v == "select tab" for v, _ in desired) > 1:
        return
    return app, desired


def draft(app, plan):
    # Check a complete round trip so that an observed label cannot add a step.
    desired = [(verb, control["name"]) for verb, control in plan]
    command = PREFIX + f"Use {app} to " + " then ".join(
        f"{verb} {label}" for verb, label in desired)
    if parse(command) == (app, desired):
        return command


def verified(reply, app, window, plan):
    from backend.live_apps import WindowResult
    result = WindowResult(reply, app.lower(), window)
    result.command = draft(app, plan)
    return result


def run(command, source, stop, confirm, window=None, *, correction=None):
    from backend import app_work, app_controls, control_goals
    from backend.app_continuation import Question, Window, Checkpoint
    from backend.tool_bridge import name as tool_name, selected, TOOLS

    parsed = parse(command)
    if source != "the local dashboard" or not parsed:
        return False, "This settings routine is unavailable. No settings changed."
    app, desired = parsed
    stop()
    if window is None and app.casefold() in {"chrome", "google chrome"} and not app_work.find_windows("chrome", False):
        profiles = app_work.chrome_profiles()
        if not profiles:
            return False, "I couldn't verify Chrome profiles. No settings changed."
        if len(profiles) > 1:
            question = Question((), profiles=profiles, setting_request=command)
            return False, Checkpoint((command,), 0, question, time.monotonic()+120).prompt()
        ok, window = app_work.open_profile(profiles[0][0], profiles, stop)
        if not ok:
            return False, window
    if window is None:
        ok, found = app_work.resolve(app, stop, allow_choice=True)
        if not ok:
            if isinstance(found, Question) and found.windows:
                question = Question(found.windows, setting_request=command)
                return False, Checkpoint((command,), 0, question, time.monotonic()+120).prompt()
            return False, found
        target, born = found
        window = Window.capture(target)
        if window.born != born:
            return False, "The application restarted. No settings changed."

    target = window.target
    tool = tool_name(app.lower())
    if (target.exe in app_controls.EXCLUDED or not window.current()
            or (tool in TOOLS and selected(tool) != "default")
            or target not in app_work.find_windows(app.lower())):
        return False, "The application or selected account changed. No settings changed."

    def checked(data, check):
        check()
        if not window.current():
            return False, "The window changed. No further steps ran."
        return app_controls.request_worker(data, check)

    binding = dict(hwnd=target.hwnd, pid=target.pid, born=window.born)
    ok, current = checked(dict(binding, verb="observe"), stop)
    if not ok:
        return False, current
    if correction:
        old, replacement = correction
        if replacement not in current or any(c["name"].casefold() == old.casefold() for c in current):
            return False, "The settings changed while you were choosing. Nothing was sent."
        desired = [(verb, replacement["name"] if label == old else label) for verb, label in desired]
    plan, missing = [], []
    for verb, label in desired:
        matches = [c for c in current if c["name"].casefold() == label.casefold()]
        if len(matches) != 1 or matches[0]["kind"] != KINDS[verb]:
            missing.append(label)
        else:
            plan.append((verb, matches[0]))
    if missing:
        # Changing one label is an explicit choice, never a fuzzy automatic click.
        if not correction and len(missing) == 1 and window.current():
            from backend.live_pointer import rank_controls
            label = missing[0]
            role = KINDS[next(verb for verb, item in desired if item == label)]
            reserved = {item.casefold() for _, item in desired}
            candidates = {c["name"]: c for c in current
                          if c["kind"] == role and c["name"].casefold() not in reserved
                          and c["name"].casefold() != "cancel"}
            ranked = rank_controls(label, "", list(candidates), [], app_work.SENSITIVE)
            options = tuple(candidates[name] for name in ranked if draft(app, [
                (verb, {"name": name if item == label else item}) for verb, item in desired]))
            if options:
                labels = tuple(c["name"] for c in options) + ("Cancel",)
                question = Question((window,), labels, setting_request=command,
                                    renamed_setting=label, setting_options=options)
                return False, Checkpoint((command,), 0, question, time.monotonic()+120).prompt()
        return False, ("I couldn't verify these saved controls in " + app + ": "
                       + ", ".join(missing) + ". No settings changed.")
    where = f"{app} (PID {target.pid})"
    ok, reply = control_goals.apply_settings(binding, where, plan, source, stop, confirm,
                                            checked, review="saved settings")
    if ok and window.current():
        if correction:
            return True, verified(reply + " The original routine is unchanged.", app, window, plan)
        from backend.live_apps import WindowResult
        return True, WindowResult(reply, app.lower(), window)
    return ok, reply
