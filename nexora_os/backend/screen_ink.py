"""Temporary, local, input-transparent desktop annotations."""
from dataclasses import dataclass,field
import queue
import re
import threading
import time
from backend.task_intent import request_line

colors={"orange":"#ff9248","red":"#ff4858","yellow":"#ffe540","green":"#42fa93",
        "blue":"#52baff","white":"#ffffff","purple":"#bc8eff"}
_queue=queue.Queue(1)
_ready=threading.Event()

@dataclass(frozen=True)
class Ink:
    shape:str
    text:str=""
    color:str="orange"
    position:str="center"

def parse(text):
    line=request_line(text)
    if re.fullmatch(r"(?:clear|remove|hide|erase) (?:all |the |my )?(?:screen (?:marks|drawings|annotations|ink)|annotations on (?:my |the )?screen)",line,re.I):
        return Ink("clear")
    verb=re.match(r"(write|draw|mark|put|display|show|sketch) ",line,re.I)
    if not verb:
        return
    action=verb[1].lower()
    place=r"(?:on|over|onto) (?:my |the |this )?(?:desktop )?screen"
    if not re.search(r"\b"+place+r"\b",line,re.I):
        return
    line=line[verb.end():]
    position="center"
    loc=r"(?:at|in|near|on) (?:the )?((?:top|bottom)(?: left| right)?|center|centre|middle|left|right|(?:my |the )?(?:mouse|cursor|pointer))(?: corner)?"
    color="orange"
    # Parse modifiers only outside the literal content. The screen reference
    # must actually be a destination, not part of a quoted note or a question.
    target=re.match(place+r"[:,]? ",line,re.I)
    if target:
        line=line[target.end():]
    seen=set()
    for _ in range(3):
        if not target and (m:=re.search(" "+place+"$",line,re.I)):
            target=m
        elif "position" not in seen and (m:=re.search(" "+loc+"$",line,re.I)):
            position=m[1].lower()
            seen.add("position")
        elif "color" not in seen and (m:=re.search(r" in ("+"|".join(colors)+")$",line,re.I)):
            color=m[1].lower()
            seen.add("color")
        else:
            break
        line=line[:m.start()]
    if not target:
        outside=re.sub(r'["“][^"”]*["”]',"",line)
        if action not in ("show","display") and re.search(r"\b"+place+r"\b",outside,re.I):
            return Ink("unsupported")
        return
    if m:=re.fullmatch(r'(?:a |an )?(?:('+"|".join(colors)+r') )?(circle|rectangle|box|square|arrow|triangle|line|check mark|cross)',line,re.I):
        return Ink(m[2].lower(),color=(m[1] or color).lower(),position=position)
    if m:=re.fullmatch(r'["“]([^"”\r\n]{1,80})["”]',line):
        return Ink("text",m[1],color,position)
    if action in ("show","display"):
        return
    if action in ("write","put") and re.fullmatch(r"[\w ,'-]{1,65}",line) and not re.search(r"\b(?:then|click|type|open|close|and|send|save|delete|password|code|around|pointing|above|below|beside)\b",line,re.I):
        return Ink("text",line,color,position)
    return Ink("unsupported")

@dataclass
class Job:
    ink:Ink
    deadline:float
    done:threading.Event=field(default_factory=threading.Event)
    success:bool=False
    cancelled:bool=False

def show(ink,stop):
    if ink.shape=="unsupported":
        return False,'Try “Draw a red circle on my screen” or “Write "Review" on screen at the top left”.'
    if not _ready.is_set():
        return False,"The Windows screen overlay isn't running. Nothing drawn."
    job=Job(ink,time.monotonic()+3)
    try:
        _queue.put_nowait(job)
    except queue.Full:
        return False,"The screen overlay is busy."
    try:
        while not job.done.wait(.04):
            stop()
            if time.monotonic()>job.deadline:
                break
        if job.success:
            return True,("Cleared the screen annotations." if ink.shape=="clear" else
                         "Drew a temporary screen annotation. Say “clear screen marks” to remove it.")
        return False,"I couldn't verify the annotation."
    finally:
        job.cancelled=True

def install(owner):
    from PySide6.QtCore import Qt,QTimer,QPoint,QRect
    from PySide6.QtGui import QPainter,QColor,QPen,QCursor,QFont,QPolygon
    from PySide6.QtWidgets import QApplication,QWidget
    class Layer(QWidget):
        def __init__(self):
            super().__init__(None,Qt.Tool|Qt.WindowStaysOnTopHint|Qt.FramelessWindowHint|
                             Qt.WindowDoesNotAcceptFocus|Qt.WindowTransparentForInput)
            for a in (Qt.WA_ShowWithoutActivating,Qt.WA_TransparentForMouseEvents,Qt.WA_TranslucentBackground):
                self.setAttribute(a)
            self.marks=[]
            self.waiting=None
        def paintEvent(self,event):
            p=QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setFont(QFont("Segoe UI",19,QFont.Bold))
            for ink,point in self.marks:
                p.save()
                p.translate(point)
                for color,width in [("#17151d",8),(colors[ink.color],4)]:
                    p.setPen(QPen(QColor(color),width,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
                    kind=ink.shape
                    if kind=="text":
                        box=QRect(-160,-90,320,180)
                        p.fillRect(box,QColor(16,14,22,235))
                        p.setPen(QColor(colors[ink.color]))
                        p.drawText(box.adjusted(10,6,-10,-6),Qt.AlignCenter|Qt.TextWrapAnywhere,ink.text)
                        break
                    if kind=="circle":p.drawEllipse(QPoint(),60,60)
                    elif kind=="square":p.drawRect(-60,-60,120,120)
                    elif kind in ("rectangle","box"):p.drawRect(-90,-52,180,104)
                    elif kind=="triangle":p.drawPolygon(QPolygon([QPoint(0,-62),QPoint(-70,55),QPoint(70,55)]))
                    elif kind=="line":p.drawLine(-85,0,85,0)
                    elif kind=="arrow":
                        p.drawLine(-78,64,0,0)
                        p.drawLine(-32,1,0,0)
                        p.drawLine(-4,30,0,0)
                    elif kind=="check mark":
                        p.drawLine(-52,0,-15,36)
                        p.drawLine(-15,36,55,-42)
                    elif kind=="cross":
                        p.drawLine(-45,-45,45,45)
                        p.drawLine(-45,45,45,-45)
                p.restore()
            p.end()
            if self.waiting:
                self.waiting.success=self.isVisible()
                self.waiting.done.set()
                self.waiting=None
    layer=Layer()
    expires=0
    def tick():
        nonlocal expires
        if layer.waiting and not layer.waiting.cancelled and time.monotonic()<layer.waiting.deadline:return
        if layer.waiting or time.monotonic()>expires and layer.marks:
            layer.hide()
            layer.marks.clear()
            layer.waiting=None
        try:job=_queue.get_nowait()
        except queue.Empty:return
        if job.cancelled or time.monotonic()>job.deadline:return
        ink=job.ink
        if ink.shape=="clear":
            layer.hide()
            layer.marks.clear()
            job.success=not layer.isVisible()
            job.done.set()
            return
        cursor=QCursor.pos()
        screen=QApplication.screenAt(cursor) or QApplication.primaryScreen()
        g=screen.geometry()
        if layer.geometry()!=g:
            layer.marks.clear()
            layer.setGeometry(g)
        pos=ink.position
        x=g.width()//2
        y=g.height()//2
        if re.search("cursor|mouse|pointer",pos):
            x,y=cursor.x()-g.x(),cursor.y()-g.y()
        else:
            if "left" in pos:x=180
            if "right" in pos:x=g.width()-180
            if "top" in pos:y=115
            if "bottom" in pos:y=g.height()-125
        if ink.shape=="text":
            x=max(160,min(x,g.width()-160))
            y=max(90,min(y,g.height()-90))
        layer.marks=layer.marks[-11:]+[(ink,QPoint(x,y))]
        layer.waiting=job
        expires=time.monotonic()+30
        layer.show()
        layer.update()
    timer=QTimer(owner)
    timer.timeout.connect(tick)
    timer.start(40)
    timer.layer=layer
    _ready.set()
    return timer
