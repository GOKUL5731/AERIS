"""A standalone Aeris Xstream remote using the same Windows pairing as chat."""
import asyncio
import json
from pathlib import Path
import sys
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QIcon, QIntValidator
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from backend import home_tv, smart_home, home_display

ROOT = Path(__file__).resolve().parents[1]
DISPLAY_BUTTONS = [
    [("Mirror Samsung","mirror screen to samsung"),("Cast to Airtel","cast screen to airtel")],
    [("Extend Samsung","extend desktop to samsung"),("Stop sharing","stop sharing")],
    [("Duplicate","duplicate screen"),("Extend","extend display")],
    [("Move player to TV","move movie to tv"),("Return player","move movie to laptop")],
    [("Pause movie","pause laptop movie"),("Resume movie","resume laptop movie")],
    [("Laptop only","laptop only"),("Display status","projection status")],
]


def display_request(text):
    from urllib.request import Request
    from backend.gpu_runtime import local_opener
    if not home_display.parse(text):
        raise ValueError
    # The long-lived Windows host owns the cast even if the panel closes.
    req = Request("http://127.0.0.1:8000/api/presence/turn",json.dumps({"text":text}).encode(),
                  {"Content-Type":"application/json","X-Aeris":"live"})
    with local_opener().open(req,timeout=80) as response:
        reply = json.load(response)
    return reply["reply"], bool(reply.get("verified"))


def check_stop():
    path = ROOT/"data/emergency_stop.json"
    if path.exists() and json.loads(path.read_text("utf-8")).get("active") is not False:
        raise InterruptedError


class Send(QThread):
    result = Signal(str, bool)

    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        try:
            if self.action.startswith("display:"):
                message, verified = display_request(self.action[8:])
            else:
                message, verified = asyncio.run(home_tv.control(self.action, check_stop))
        except InterruptedError:
            message, verified = "Aeris emergency stop is active.", False
        except FileNotFoundError:
            message, verified = "Pair Xstream in Aeris first.", False
        except Exception:
            message = ("Check Aeris on Windows and the current display layout." if self.action.startswith("display:")
                       else "No confirmation. Check Wi-Fi and box power, then refresh.")
            verified = False
        self.result.emit(message, verified)


STYLE = """
QWidget {color:#f6f2ef; background:#100f10; font: 10pt 'Segoe UI';}
QLabel#brand {color:#ff9260; font: 700 9pt 'Segoe UI'; letter-spacing:3px;}
QLabel#title {font:600 18pt 'Segoe UI';}
QLabel#small {color:#c2b8b2; font:9pt 'Segoe UI';}
QLabel#status {background:#211c1a; color:#ffc69d; border-radius:10px; padding:10px;}
QPushButton {background:#252324; border:1px solid #343133; border-radius:10px;
            min-height:35px; padding:2px 6px; font-weight:500;}
QPushButton:hover {background:#383335; border-color:#86604c;}
QPushButton:pressed {background:#704327;}
QPushButton#ok {background:#ff884d; color:#1a0f09; font:700 13pt 'Segoe UI';}
QPushButton#ok:hover {background:#ffa877;}
QPushButton#off {color:#ffa389;background:#341f1c;}
QTabWidget::pane {border:0px;}
QTabBar::tab {background:#100f10; color:#bcaeaa; padding:7px; border-bottom:2px solid #302a28;}
QTabBar::tab:selected {color:#ffa779; border-color:#ff8145;}
QLineEdit {border:1px solid #4a4440; background:#1c1918; border-radius:9px; padding:9px;}
QLineEdit:focus {border-color:#ff884d;}
"""


class Entry(QLineEdit):
    def keyPressEvent(self,event):
        super().keyPressEvent(event)
        # Never bubble editor keystrokes into the TV's directional pad.
        event.accept()


class Remote(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aeris  •  Xstream Remote")
        self.setWindowIcon(QIcon(str(ROOT/"frontend/public/aeris-192.png")))
        self.setStyleSheet(STYLE)
        self.worker = None
        self.pending = []
        self.closing = False
        self.setMinimumWidth(396)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,16,18,15)
        layout.setSpacing(10)
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.addWidget(QLabel("AERIS    /    HOME", objectName="brand"))
        titles.addWidget(QLabel("Xstream", objectName="title"))
        header.addLayout(titles,1)
        header.addWidget(self.button("Refresh","status"))
        header.addWidget(self.button("On","on"))
        header.addWidget(self.button("Off","off"))
        layout.addLayout(header)
        self.status = QLabel("Checking your paired box…", objectName="status", wordWrap=True)
        self.status.setMinimumHeight(48)
        layout.addWidget(self.status)
        self.tabs = QTabWidget()
        self.tabs.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self.tabs,1)
        pad = self.tab("Remote")
        self.grid(pad, [
            [("Back","back"),("Home","home"),("Menu","menu")],
            [("Guide","guide"),("▲","up"),("Info","info")],
            [("◀","left"),("OK","ok"),("▶","right")],
            [("Live TV","live tv"),("▼","down"),("Search","search")],
            [("Rewind","rewind"),("Play / pause","play pause"),("Forward","fast forward")],
            [("Previous","previous"),("Stop","stop"),("Next","next")],
        ])
        channel = self.tab("Channels")
        self.grid(channel, [[(str(i),str(i)) for i in range(n,n+3)] for n in (1,4,7)] +
                  [[("Last","last channel"),("0","0"),("Guide","guide")]])
        self.field(channel, "Channel number", "channel ", 4)
        apps = self.tab("Apps")
        choices = [(name.title(),name) for name in home_tv.APPS]
        self.grid(apps, [choices[n:n+2] for n in range(0,len(choices),2)])
        apps.addWidget(QLabel("Apps must already be installed on your box.",objectName="small"))
        share = self.tab("Share")
        share.addWidget(QLabel("Mirroring shows the whole laptop screen, including notifications.",wordWrap=True,objectName="small"))
        self.grid(share,[[(label,"display:"+text) for label,text in row] for row in DISPLAY_BUTTONS])
        more = self.tab("More")
        self.grid(more, [[("Settings","settings"),("Input","input"),("Apps","apps")],
                         [("Audio","audio track"),("Subtitles","subtitles"),("Recents","recent apps")],
                         [("Page up","page up"),("Page down","page down"),("Delete","delete letter")],
                         [("Red","red"),("Green","green"),("Blue","blue")]])
        more.addWidget(self.button("Yellow","yellow"))
        self.field(more,"Focus a search box on TV first", "type ", 160)
        more.addWidget(QLabel("Use search text only. Never enter a PIN or password.",objectName="small",wordWrap=True))
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(line)
        self.grid(layout, [[("Vol −","volume down"),("Mute","mute"),("Vol +","volume up")],
                           [("CH −","channel down"),("Unmute","unmute"),("CH +","channel up")]])
        self.command = Entry(placeholderText="Try “TV channel 105” or “TV volume 10”")
        self.command.setMaxLength(120)
        self.command.returnPressed.connect(self.submit_command)
        layout.addWidget(self.command)
        layout.addWidget(QLabel("Arrow keys navigate    •    Enter selects    •    Esc goes back",objectName="small"))
        QTimer.singleShot(0, lambda:self.send("status"))

    def submit_command(self):
        text = self.command.text().strip()
        if home_display.parse(text):
            if self.send("display:"+text):
                self.command.clear()
                self.command.clearFocus()
            return
        parsed = smart_home.parse(text) or smart_home.parse("tv "+text)
        if parsed and parsed[0]=="tv" and self.send(parsed[1]):
            self.command.clear()
            self.command.clearFocus()
        else:
            self.status.setText("Use a single TV command, such as TV guide or TV back.")

    def tab(self,label):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0,10,0,0)
        self.tabs.addTab(page,label)
        return layout

    def field(self, layout, hint, prefix, length):
        row = QHBoxLayout()
        entry = Entry(placeholderText=hint)
        entry.setMaxLength(length)
        if prefix == "channel ":
            entry.setValidator(QIntValidator(0,9999,entry))
        def submit():
            text = entry.text().strip()
            if text and self.send(prefix+text):
                entry.clear()
                entry.clearFocus()
        entry.returnPressed.connect(submit)
        row.addWidget(entry)
        button = QPushButton("Send")
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(submit)
        row.addWidget(button)
        layout.addLayout(row)

    def button(self, label, action):
        b = QPushButton(label)
        b.setToolTip(action.title())
        b.setAccessibleName(action.title())
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if action in ("ok","off"):
            b.setObjectName(action)
        b.clicked.connect(lambda:self.send(action))
        return b

    def grid(self,layout,rows):
        grid = QGridLayout()
        grid.setSpacing(7)
        for r,row in enumerate(rows):
            for c,(label,action) in enumerate(row):
                grid.addWidget(self.button(label,action),r,c)
                grid.setColumnStretch(c,1)
        layout.addLayout(grid)

    def keyPressEvent(self,event):
        keys = {Qt.Key.Key_Up:"up",Qt.Key.Key_Down:"down",Qt.Key.Key_Left:"left",
                Qt.Key.Key_Right:"right",Qt.Key.Key_Return:"ok",Qt.Key.Key_Enter:"ok",
                Qt.Key.Key_Escape:"back", Qt.Key.Key_Space:"play pause"}
        action = keys.get(event.key())
        if not event.isAutoRepeat() and action:
            self.send(action)
        else:
            super().keyPressEvent(event)

    def send(self,action):
        if self.closing or len(self.pending) >= 4:
            return False
        if action.startswith("display:"):
            if self.worker:
                self.status.setText("A command is still running. Wait for the result.")
                return False
            self.status.setText("Checking Windows display and media controls…")
        self.pending.append(action)
        if not self.worker:
            self.next_action()
        return True

    def next_action(self):
        if self.worker:
            self.worker.deleteLater()
            self.worker = None
        if self.closing:
            QApplication.quit()
        elif self.pending:
            self.worker = Send(self.pending.pop(0))
            self.worker.result.connect(self.show_result)
            self.worker.finished.connect(self.next_action)
            self.worker.start()

    def show_result(self,message,verified):
        self.status.setText(message)
        if not verified and not message.startswith(("Sent ","Text sent")):
            self.pending.clear()

    def closeEvent(self,event):
        if self.worker:
            self.pending.clear()
            self.closing = True
            event.ignore()
            self.hide()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Remote()
    window.show()
    sys.exit(app.exec())
