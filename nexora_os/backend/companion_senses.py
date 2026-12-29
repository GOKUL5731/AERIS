"""Coordinate the local Windows tray and the visible desktop character."""
import json
import time

EVENT = r"Local\AerisCompanionListeningV1"


def listener_event():
    import win32event
    return win32event.CreateEvent(None, True, False, EVENT)


def companion_active(event):
    import win32event
    return win32event.WaitForSingleObject(event,0)==win32event.WAIT_OBJECT_0


def set_choice(directory, sensor, enabled):
    directory.mkdir(exist_ok=True,parents=True)
    path=directory/("voice-paused" if sensor=="voice" else "companion-camera-on")
    if enabled==(sensor=="camera"):
        path.touch()
    else:
        path.unlink(missing_ok=True)


def connect_companion(view,window,url):
    import win32event
    from PySide6.QtCore import QTimer
    from PySide6.QtWebEngineCore import QWebEngineScript
    from aeris_windows import DATA, desktop_unlocked
    from backend.presence import check_stop

    page=view.page()
    script=QWebEngineScript()
    script.setName("Aeris companion sensors")
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setRunsOnSubFrames(False)
    script.setSourceCode("if(location.href==='"+url+"'){window.aerisVoiceHost='waiting';window.aerisCameraHost='waiting'}")
    page.scripts().insert(script)
    event=listener_event()
    since=None
    pending=False

    def release(*_):
        nonlocal since
        since=None
        win32event.ResetEvent(event)

    def visible():
        if page.url().toString()!=url or not window.isVisible() or window.isMinimized() or not desktop_unlocked():
            return False
        try:
            check_stop()
        except Exception:
            return False
        return True

    def camera_allowed():
        return visible() and (DATA/"companion-camera-on").exists()

    def update(values):
        nonlocal pending,since
        pending=False
        try:
            values=json.loads(values)
        except (TypeError,ValueError):
            release()
            return
        if page.url().toString()!=url or not isinstance(values,list) or len(values)!=2:
            release()
            return
        active=visible()
        for sensor,value in zip(("voice","camera"),values):
            if value=="stopped" or (active and value=="requested"):
                set_choice(DATA,sensor,value=="requested")
        listening=active and not (DATA/"voice-paused").exists()
        if listening:
            if since is None:
                win32event.SetEvent(event)
                since=time.monotonic()
            listening=time.monotonic()-since>=1.25
        else:
            release()
        for sensor,value,on in zip(("voice","camera"),values,(listening,active and (DATA/"companion-camera-on").exists())):
            state="on" if on else "off"
            if state!=value or value=="requested":
                key="window.aeris"+sensor.title()+"Host"
                page.runJavaScript(f"{key}='{state}';window.dispatchEvent(new Event('aeris-{sensor}-host'));")

    def tick():
        nonlocal pending
        if page.url().toString()!=url:
            release()
        elif not pending:
            pending=True
            # PySide returns an empty string for JavaScript arrays.
            page.runJavaScript("JSON.stringify([window.aerisVoiceHost,window.aerisCameraHost])",update)

    timer=QTimer(page)
    timer.timeout.connect(tick)
    timer.start(300)
    page.loadStarted.connect(release)
    return camera_allowed,release

