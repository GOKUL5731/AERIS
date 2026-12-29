from types import SimpleNamespace
import aeris_windows as host
from backend import companion_senses as senses
from backend import presence


def test_windows_handoff(monkeypatch,tmp_path):
    from PySide6 import QtCore,QtWebEngineCore
    import win32event
    event=win32event.CreateEvent(None,True,False,None)
    monkeypatch.setattr(senses,"listener_event",lambda:event)
    monkeypatch.setattr(host,"DATA",tmp_path)
    monkeypatch.setattr(host,"desktop_unlocked",lambda:unlocked)
    monkeypatch.setattr(presence,"check_stop",lambda:None)
    monkeypatch.setattr(senses,"time",SimpleNamespace(monotonic=lambda:now))
    callbacks=[]
    timer=SimpleNamespace(timeout=SimpleNamespace(connect=callbacks.append),start=lambda *_:None)
    monkeypatch.setattr(QtCore,"QTimer",lambda *_:timer)
    url="http://127.0.0.1:8888/"
    def js(source,*args):
        if args:
            import json
            args[0](json.dumps(values) if source.startswith("JSON.stringify") else "")
        else:
            calls.append(source)
    page=SimpleNamespace(url=lambda:QtCore.QUrl(url),runJavaScript=js,
        scripts=lambda:SimpleNamespace(insert=lambda *_:None),loadStarted=SimpleNamespace(connect=lambda *_:None))
    window=SimpleNamespace(isVisible=lambda:True,isMinimized=lambda:mini)
    allowed,release=senses.connect_companion(SimpleNamespace(page=lambda:page),window,url)
    tick=callbacks[0]
    calls=[]
    now=0
    unlocked=True
    mini=False
    values=["waiting","waiting"]
    tick()
    assert not allowed() and senses.companion_active(event)
    assert "VoiceHost='off'" in calls[0]
    now=2
    values=["off","requested"]
    tick()
    assert allowed() and "VoiceHost='on'" in calls[-2]
    mini=True
    values=["on","on"]
    tick()
    assert not allowed() and not senses.companion_active(event)
    mini=False
    unlocked=False
    tick()
    assert not allowed() and not senses.companion_active(event)
    unlocked=True
    tick()
    assert allowed() and senses.companion_active(event)
    values=["stopped","stopped"]
    tick()
    assert not allowed() and not senses.companion_active(event)
    assert (tmp_path/"voice-paused").exists()
    release()
