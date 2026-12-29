"""Non-activating Windows captions for the local movie companion."""

import json
import threading
import time

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QLabel, QHBoxLayout, QWidget, QLineEdit, QPushButton, QFrame
from backend.movie_companion import companion, foreground
from backend.presence import check_stop
from backend import live_watch


class FrameReader(QWidget):
    """Qt owns a single player capture. Only sampled frames enter Python."""

    request = Signal(object)
    resumed = Signal()
    voice_until = 0
    last_check = 0
    baseline = None

    def __init__(self):
        super().__init__()
        from PySide6.QtMultimedia import (
            QWindowCapture,
            QMediaCaptureSession,
            QVideoSink,
        )

        self.source = QWindowCapture(self)
        self.session = QMediaCaptureSession(self)
        self.sink = QVideoSink(self)
        self.session.setWindowCapture(self.source)
        self.session.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.frame)
        self.request.connect(self.begin)
        self.player = None
        self.pending = None

    def read(self, player):
        event = threading.Event()
        result = []
        self.request.emit((player, event, result))
        if event.wait(2.5) and result:
            return result[0]
        event.set()

    def cancel_voice(self):
        if self.voice_until:
            self.voice_until = 0
            self.baseline = None
            self.resumed.emit()

    def end(self):
        self.cancel_voice()
        self.player = None
        if self.pending:
            self.pending[1].set()
            self.pending = None
        if self.source.isActive():
            self.source.stop()

    def validate(self):
        try:
            check_stop()
            return bool(
                self.player
                and companion.permitted(self.player)
                and foreground() == self.player
            )
        except Exception:
            return False

    def begin(self, job):
        import win32gui

        player, event, _ = job
        if self.pending and not self.pending[1].is_set():
            event.set()
            return
        if self.player != player or not self.source.isActive():
            self.end()
            self.player = player
            if not self.validate():
                self.end()
                event.set()
                return
            title = win32gui.GetWindowText(player.hwnd)
            choices = [
                w
                for w in self.source.capturableWindows()
                if w.description() == title and w.isValid()
            ]
            if len(choices) != 1 or not self.validate():
                self.end()
                event.set()
                return
            self.source.setWindow(choices[0])
            self.source.start()
        self.pending = job

    def frame(self, video):
        now = time.monotonic()
        if self.voice_until and now - self.last_check >= 0.24:
            self.last_check = now
            if now >= self.voice_until or not self.validate():
                self.cancel_voice()
            else:
                from PySide6.QtGui import QImage

                preview = (
                    video.toImage()
                    .scaled(32, 18)
                    .convertToFormat(QImage.Format_Grayscale8)
                )
                if preview.isNull():
                    self.cancel_voice()
                else:
                    pixels = bytes(preview.constBits())
                    if (
                        self.baseline is not None
                        and sum(abs(a - b) for a, b in zip(pixels, self.baseline))
                        > len(pixels) * 0.7
                    ):
                        self.cancel_voice()
                    else:
                        self.baseline = pixels
        if not self.pending:
            return
        player, event, result = self.pending
        self.pending = None
        try:
            if event.is_set() or player != self.player or not self.validate():
                return
            from PIL import Image

            frame = video.toImage()
            if not frame.isNull():
                small = frame.scaled(
                    768, 480, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                result.append(Image.fromqimage(small).convert("RGB"))
        finally:
            event.set()


class QuickEntry(QFrame):
    dismissed = Signal()

    def __init__(self, parent):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Aeris quick chat")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(292, 44)
        shell = QFrame(self)
        shell.setObjectName("entry")
        shell.setGeometry(self.rect())
        shell.setStyleSheet("""
            #entry { background:#19110c; border:1px solid #ed944e; border-radius:20px; }
            QLineEdit { background:transparent; color:#fff1e0; border:none; font:14px 'Segoe UI'; }
            QPushButton { color:#ffe7ce; background:transparent; border:0; border-radius:14px;
                font:18px 'Segoe UI'; }
            QPushButton#send { background:#ff9d54; color:#301609; }
            QPushButton:hover { background:#95481b; }
        """)
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(14, 5, 7, 5)
        layout.setSpacing(4)
        self.input = QLineEdit()
        self.input.setMaxLength(2000)
        self.input.setAccessibleName("Movie message")
        layout.addWidget(self.input, 1)
        self.send = QPushButton("↑")
        self.send.setObjectName("send")
        self.send.setAccessibleName("Send message")
        close = QPushButton("×")
        close.setAccessibleName("Close quick chat")
        close.clicked.connect(self.dismissed.emit)
        for button in (self.send, close):
            button.setFixedSize(28, 28)
            layout.addWidget(button)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.dismissed.emit()
        else:
            super().keyPressEvent(event)


class MovieCaption(QWidget):
    incoming = Signal(object)
    answered = Signal(object)

    def __init__(self, home, url, closing, flag, menu, local):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Aeris movie reaction")
        self.home, self.url, self.flag, self.local = home, url, flag, local
        self.reaction = None
        self.entry = QuickEntry(self)
        self.entry.input.returnPressed.connect(self.submit)
        self.entry.send.clicked.connect(self.submit)
        self.entry.dismissed.connect(self.dismiss)
        self.answered.connect(self.answer_ready)
        self.chat_generation = None
        self.history = []
        self.choice = ""
        self.window_ref = ""
        self.sending = False
        self.reply_until = 0
        self.setToolTip("Click the character to chat")
        self.setFixedWidth(424)
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        self.avatar = None
        self.avatar_name = None
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(
            "background:rgba(19,16,14,226); color:#fff3e6; border:1px solid #99502c; border-radius:16px; padding:14px 18px; font:15px 'Segoe UI';"
        )
        layout.addWidget(self.label, 1, Qt.AlignVCenter)
        self.toggle = menu.addAction("Join movies automatically · local frames")
        self.toggle.setCheckable(True)
        self.toggle.setChecked(not flag.exists())
        self.toggle.triggered.connect(self.set_enabled)
        from backend import movie_companion

        self.stop_action = menu.addAction(
            "Stop movie audio and clear recent sound", self.stop_audio
        )
        self.stop_action.setEnabled(False)
        self.indicator = QLabel(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput,
        )
        self.indicator.setWindowTitle("Aeris movie audio")
        self.indicator.setAttribute(Qt.WA_ShowWithoutActivating)
        self.indicator.setStyleSheet(
            "color:#ffc696;background:#201811;padding:6px 12px;font:13px 'Segoe UI'"
        )
        companion.enable(False)
        self.reader = FrameReader()
        self.reader.resumed.connect(self.cancel_voice)
        movie_companion.window_reader = self.reader.read
        self.incoming.connect(self.display)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.label.hide)
        self.guard = QTimer(self)
        self.guard.timeout.connect(self.refresh)
        self.guard.start(600)
        self.thread = threading.Thread(
            target=companion.run, args=(closing, self.incoming.emit), daemon=True
        )
        self.thread.start()

    def show_avatar(self):
        if self.avatar_name == companion.person:
            return
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtGui import QColor
        from PySide6.QtCore import QUrl

        if self.avatar is None:
            self.avatar = QWebEngineView(self)
            self.avatar.setFixedSize(124, 172)
            self.avatar.setAttribute(Qt.WA_TranslucentBackground)
            self.avatar.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.avatar.page().setBackgroundColor(QColor(Qt.transparent))
            self.layout().addWidget(self.avatar, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.avatar_name = companion.person
        self.avatar.load(
            QUrl(
                self.url
                + "/movie-guest.html?who="
                + self.avatar_name
                + "#"
                + self.avatar_name
            )
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.avatar and self.avatar.geometry().contains(event.position().toPoint()):
            self.open_entry()
            event.accept()
            return
        super().mousePressEvent(event)

    def editing(self):
        if not self.entry.isVisible() or not self.reaction:
            return False
        from backend.movie_companion import identify
        import win32gui
        player = self.reaction[1]
        return (win32gui.GetForegroundWindow() == int(self.entry.winId())
                and identify(player.hwnd) == player)

    def open_entry(self):
        if not self.avatar or not self.valid() or self.sending:
            return
        self.cancel_voice()
        self.entry.input.setPlaceholderText(f"Ask {companion.person}…")
        self.position_entry()
        self.entry.show()
        self.entry.raise_()
        self.entry.activateWindow()
        self.entry.input.setFocus()

    def position_entry(self):
        from PySide6.QtCore import QPoint
        corner = self.avatar.mapToGlobal(QPoint(self.avatar.width(), self.avatar.height() + 4))
        screen = self.screen().availableGeometry()
        self.entry.move(max(screen.left(), min(screen.right()-self.entry.width()+1,
                                               corner.x()-self.entry.width())), corner.y())

    def dismiss(self):
        import win32gui
        owns_focus = self.entry.isVisible() and win32gui.GetForegroundWindow() == int(self.entry.winId())
        self.entry.hide()
        if owns_focus and self.reaction:
            from backend.movie_companion import identify
            player = self.reaction[1]
            try:
                if identify(player.hwnd) == player:
                    win32gui.SetForegroundWindow(player.hwnd)
            except Exception:
                pass

    def submit(self):
        message = self.entry.input.text().strip()
        if not message or self.sending or not self.valid():
            return
        self.sending = True
        self.entry.input.clear()
        self.dismiss()
        generation, player = self.reaction[:2]
        self.label.setText(companion.person + "   /   Thinking…")
        self.label.show()
        self.timeout.stop()
        self.adjustSize()
        self.place_guest()
        payload = dict(text=message, history=self.history[-8:], choice=self.choice,
                       window_ref=self.window_ref, language=companion.language,
                       person="woman" if companion.person == "Mira" else "man")

        def respond():
            try:
                from backend.presence import Conversation, routes
                check_stop()
                if generation != companion.generation or not companion.permitted(player):
                    raise RuntimeError()
                turn = next(route.endpoint for route in routes().routes if route.path == "/api/presence/turn")
                result = turn(Conversation(**payload))
            except Exception:
                result = {"reply": "I couldn't finish that request. Please check the player and try again."}
            try:
                self.answered.emit((generation, message, result))
            except RuntimeError:
                pass

        threading.Thread(target=respond, daemon=True).start()

    def answer_ready(self, response):
        generation, message, result = response
        if generation != self.chat_generation:
            return
        self.sending = False
        if generation != companion.generation or not self.valid():
            self.label.hide()
            return
        self.choice = result.get("choice", "")
        self.window_ref = result.get("window_ref", "")
        reply = result["reply"]
        if not result.get("private") and not self.choice and (result.get("movie") or result.get("kind") == "chat"):
            self.history = self.history[-6:] + [
                {"role": "user", "content": message}, {"role": "assistant", "content": reply[:2000]}]
        self.reply_until = time.monotonic() + 16
        self.label.setText(companion.person + "   /   " + (reply if len(reply) <= 480 else reply[:477] + "…"))
        self.label.show()
        self.adjustSize()
        self.place_guest()
        self.timeout.start(16000)

    def set_enabled(self, enabled):
        try:
            if enabled:
                self.flag.unlink(missing_ok=True)
            else:
                self.flag.touch()
        except OSError:
            self.toggle.setChecked(False)
        self.refresh()

    def valid(self):
        try:
            check_stop()
            generation, player, _, _ = self.reaction
            return (
                generation == companion.generation
                and companion.permitted(player)
                and (foreground() == player or self.editing())
            )
        except Exception:
            return False

    def cancel_voice(self):
        if self.home.url().toString().rstrip("/") == self.url:
            self.home.page().runJavaScript(
                "window.dispatchEvent(new CustomEvent('aeris-film',{detail:null}))"
            )

    def stop_audio(self):
        companion.sound.clear()
        self.indicator.hide()
        self.stop_action.setEnabled(False)

    def update_audio(self):
        sound = companion.sound
        player = sound.player
        if player is None:
            self.indicator.hide()
            self.stop_action.setEnabled(False)
            return
        try:
            from backend.movie_companion import identify
            import win32gui
            import win32api
            from PySide6.QtGui import QGuiApplication

            check_stop()
            if not companion.permitted(player) or identify(player.hwnd) != player:
                self.stop_audio()
                return
            self.stop_action.setEnabled(True)
            active = foreground() == player
            if not active:
                sound.refresh(player, False)
                self.indicator.hide()
                return
            label = (
                "Movie audio unavailable"
                if sound.failed
                else "Aeris   /   Movie audio · 12 s local"
            )
            self.indicator.setText(label)
            self.indicator.adjustSize()
            monitor = win32api.GetMonitorInfo(
                win32api.MonitorFromWindow(player.hwnd, 2)
            )
            screen = next(
                (s for s in QGuiApplication.screens() if s.name() == monitor["Device"]),
                QGuiApplication.primaryScreen(),
            )
            rect = screen.availableGeometry()
            left, top, _, _ = win32gui.GetWindowRect(player.hwnd)
            x, y = monitor["Monitor"][:2]
            scale = screen.devicePixelRatio()
            self.indicator.move(
                max(
                    rect.left(),
                    min(
                        rect.right() - self.indicator.width(),
                        rect.left() + int((left - x) / scale) + 24,
                    ),
                ),
                max(
                    rect.top(),
                    min(
                        rect.bottom() - self.indicator.height(),
                        rect.top() + int((top - y) / scale) + 48,
                    ),
                ),
            )
            self.indicator.show()
            sound.refresh(player, self.indicator.isVisible())
        except Exception:
            self.stop_audio()

    def playback_resumed(self):
        try:
            player = foreground()
            return not player or player.playing is True
        except Exception:
            return True

    def refresh(self):
        enabled = (
            self.toggle.isChecked()
            and self.local.get("status") == "Ready"
            and not live_watch.BACKGROUND_PAUSED.exists()
        )
        if enabled != companion.enabled:
            companion.enable(enabled)
        self.update_audio()
        if self.reader.player and not self.reader.validate():
            self.reader.end()
        if self.reader.voice_until and (
            time.monotonic() > self.reader.voice_until
            or not self.valid()
            or self.playback_resumed()
            or companion.still < 2
            or companion.sound.recently_audible()
        ):
            self.reader.cancel_voice()
        if self.avatar is not None:
            self.place_guest()

    def place_guest(self):
        # Captions expire separately. Keep the seated companion anchored to
        # the active player, even after moving it between monitors.
        if not self.valid() or not companion.joined or (time.monotonic() - companion.last_seen > 18 and not self.editing() and not self.sending):
            self.entry.hide()
            self.timeout.stop()
            self.label.hide()
            self.hide()
            return
        try:
            import win32gui

            _left, top, right, _bottom = win32gui.GetWindowRect(self.reaction[1].hwnd)
            from PySide6.QtGui import QGuiApplication
            import win32api

            monitor = win32api.GetMonitorInfo(
                win32api.MonitorFromWindow(self.reaction[1].hwnd, 2)
            )
            screen = next(
                (s for s in QGuiApplication.screens() if s.name() == monitor["Device"]),
                QGuiApplication.primaryScreen(),
            )
            rect = screen.availableGeometry()
            origin = screen.geometry()
            x, y = monitor["Monitor"][:2]
            scale = screen.devicePixelRatio()
            self.move(
                max(
                    rect.left(),
                    min(
                        rect.right() - self.width(),
                        origin.left() + int((right - x) / scale) - self.width() - 28,
                    ),
                ),
                max(
                    rect.top(),
                    min(
                        rect.bottom() - self.height() - self.entry.height() - 6,
                        origin.top() + int((top - y) / scale) + 54,
                    ),
                ),
            )
            if not self.isVisible():
                self.show()
            if self.entry.isVisible():
                self.position_entry()
                if not self.editing():
                    self.entry.hide()
                else:
                    companion.last_seen = time.monotonic()
        except Exception:
            # The player can close during a Windows geometry lookup.
            self.hide()

    def display(self, event):
        if event[0] != companion.generation or self.home.url().toString().rstrip("/") != self.url:
            return
        if self.chat_generation != event[0]:
            self.entry.hide()
            self.entry.input.clear()
            self.history = []
            self.sending = False
            self.choice = self.window_ref = ""
            self.reply_until = 0
            self.chat_generation = event[0]
        elif self.entry.isVisible() or self.sending or time.monotonic() < self.reply_until:
            return
        self.reaction = event
        if not self.valid():
            return
        text = event[2]

        def present(settings):
            if self.reaction is not event or not self.valid():
                return
            companion.person = "Mira" if settings and settings[0] == "woman" else "Kai"
            companion.language = (
                "tanglish" if settings and settings[1] == "tanglish" else "auto"
            )
            if event[3]:
                if companion.still < 2 or self.playback_resumed() or not self.reader.validate():
                    return
                self.reader.voice_until = time.monotonic() + 22
                self.reader.baseline = None
                self.home.page().runJavaScript(
                    "window.dispatchEvent(new CustomEvent('aeris-film',{detail:"
                    + json.dumps(text)
                    + "}))"
                )
                return
            self.show_avatar()
            self.label.show()
            self.label.setText(companion.person + "   /   " + text)
            self.adjustSize()
            self.place_guest()
            self.timeout.start(9500)

        self.home.page().runJavaScript(
            "[localStorage.getItem('aeris-person'),localStorage.getItem('aeris-language')]",
            present,
        )
