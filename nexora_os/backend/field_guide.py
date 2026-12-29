"""Short-lived, input-transparent field guide, owned by the Windows GUI thread."""
from dataclasses import dataclass,field
import json
import queue
import threading
import time

_available=threading.Event()
_jobs=queue.Queue(maxsize=1)


@dataclass
class Mark:
    rect: tuple
    label: str
    man: bool
    deadline: float
    done: threading.Event=field(default_factory=threading.Event)
    cancelled: bool=False
    shown: bool=False
    avatar: bool=False


def show(rect,label,man,valid,stop,*,brief=False):
    if not _available.is_set():
        return False,False
    job=Mark(rect,label[:64],man,time.monotonic()+10)
    try:
        _jobs.put_nowait((job,brief))
    except queue.Full:
        return False,False
    try:
        while not job.done.wait(.08):
            stop()
            if time.monotonic()>job.deadline or not valid():
                return False,False
        return job.shown and valid(),job.avatar
    finally:
        job.cancelled=True


def install(owner,url,session=None):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt,QTimer,QUrl
    from PySide6.QtGui import QColor
    from PySide6.QtWebEngineWidgets import QWebEngineView
    import win32api
    view=None
    active=None
    until=0
    brief=False
    def check():
        nonlocal view,active,until,brief
        now=time.monotonic()
        if active and (active.cancelled or now>active.deadline or until and now>=until):
            if view:
                view.hide()
            active.done.set()
            active=None
            until=0
        if not active:
            try:
                active,brief=_jobs.get_nowait()
            except queue.Empty:
                return
            if active.cancelled:
                return
            if not view:
                view=QWebEngineView()
                if session is not None:
                    view.page().setUrlRequestInterceptor(session)
                view.setWindowFlags(Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowTransparentForInput|Qt.WindowDoesNotAcceptFocus)
                view.setAttribute(Qt.WA_TranslucentBackground)
                view.setAttribute(Qt.WA_ShowWithoutActivating)
                view.setAttribute(Qt.WA_TransparentForMouseEvents)
                view.page().setBackgroundColor(QColor(0,0,0,0))
                view.load(QUrl(url+"/guide.html"))
            left,top,right,bottom=active.rect
            monitor=win32api.GetMonitorInfo(win32api.MonitorFromPoint(((left+right)//2,(top+bottom)//2),2))
            # Qt may report the panel model while Win32 gives a display ID.
            # Resolve a unique physical rectangle, accounting for per-monitor DPI.
            def matches(s):
                g=s.geometry()
                x,y,r,b=monitor["Monitor"]
                return ((g.x(),g.y())==(x,y)
                    and abs(g.width()*s.devicePixelRatio()-(r-x))<=1
                    and abs(g.height()*s.devicePixelRatio()-(b-y))<=1)
            screens=[s for s in QApplication.screens() if matches(s)]
            screen=screens[0] if len(screens)==1 else None
            if not screen:
                active.cancelled=True
                return
            ratio=screen.devicePixelRatio()
            ox,oy,*_=monitor["Monitor"]
            view.setGeometry(screen.geometry())
            view.setWindowOpacity(0)
            view.show()
            active.data=dict(x=(left-ox)/ratio,y=(top-oy)/ratio,w=(right-left)/ratio,h=(bottom-top)/ratio,label=active.label,man=active.man)
            active.data["id"]=str(time.monotonic_ns())
            active.start=now
            active.sent=False
        job=active
        if until or view.url().toString()!=url+"/guide.html":
            return
        def received(status):
            nonlocal until
            if job is not active or job.cancelled or until:
                return
            if status=="sent":
                job.sent=True
            if status=="avatar" or status=="line" and time.monotonic()-job.start>5:
                job.shown=True
                job.avatar=status=="avatar"
                view.setWindowOpacity(1)
                until=time.monotonic()+(1.1 if brief else 4.0)
        character="Kai" if job.man else "Mira"
        script=("window.aerisMark?(window.aerisMark("+json.dumps(job.data)+"),'sent'):'wait'" if not job.sent
                else f"""document.querySelector('.tag')?.dataset.mark!=='{job.data["id"]}'?'wait':
                document.querySelector('canvas[data-character="{character}"][data-activity]')?'avatar':'line'""")
        view.page().runJavaScript(script,received)
    timer=QTimer(owner)
    timer.timeout.connect(check)
    timer.start(85)
    _available.set()
    return timer
