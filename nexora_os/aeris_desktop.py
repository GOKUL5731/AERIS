"""Aeris Live window with an independent loopback service and no system autostart."""

import secrets
import queue
from typing import Literal
import socket
import sys
import threading
import time
from pathlib import Path


def configure_desktop_output():
    # pythonw has no console streams. Uvicorn and ML libraries inspect isatty().
    if sys.stdout is not None and sys.stderr is not None:
        return
    import ctypes
    import os
    import traceback

    directory = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Aeris"
    directory.mkdir(parents=True, exist_ok=True)
    logfile = directory / "desktop.log"
    if logfile.exists() and logfile.stat().st_size > 2_000_000:
        logfile.replace(directory / "desktop-previous.log")
    output = logfile.open("a", encoding="utf-8", buffering=1, errors="replace")
    if sys.stdout is None:
        sys.stdout = output
    if sys.stderr is None:
        sys.stderr = output

    def report(kind, value, tb):
        traceback.print_exception(kind, value, tb, file=output)
        output.flush()
        ctypes.windll.user32.MessageBoxW(
            None, f"Aeris encountered {kind.__name__}. Details saved in {logfile}", "Aeris", 16
        )

    sys.excepthook = report


if __name__ == "__main__":
    configure_desktop_output()


import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.presence import routes, check_stop
from backend.initiative import Initiative, Movement, observe
from backend.desktop_context import DesktopContext, command_from

DIST = Path(__file__).resolve().parent / "frontend/dist"


def desktop_app(port, controls=None, floating=False, initiative=None, token=None, monitor=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    context = DesktopContext()
    initiative = initiative or Initiative()
    setting = Path.home() / ".aeris-auto"
    initiative.enabled = not setting.exists() or setting.read_bytes() != b"paused"
    preferences = Path.home() / ".aeris-conversation"
    if controls is not None:

        @app.post("/api/desk/preferences")
        def save_style(
            language: Literal["auto", "english", "tanglish"],
            register: Literal["auto", "professional", "friendly"],
        ):
            preferences.write_text(language + " " + register, encoding="ascii")
            return {"ok": True}

        @app.post("/api/desk/observe")
        def observe_desktop(busy: bool = False):
            with initiative.lock:
                if not initiative.enabled:
                    return {}
                check_stop()
                state = observe()
                check_stop()
                decision = initiative.decide(time.monotonic(), state, busy)
                if monitor and not decision and not initiative.quiet and not monitor.messages.empty():
                    return {"message": monitor.messages.get_nowait()}
                return decision

        @app.post("/api/desk/automatic")
        def automatic(enabled: bool):
            if enabled:
                check_stop()
            with initiative.lock:
                setting.write_bytes(b"enabled" if enabled else b"paused")
                initiative.enabled = enabled
                initiative.quiet = True
                controls.put("resume" if enabled else "pause")
            return {"enabled": enabled}

        @app.post("/api/desk/{action}")
        def control(action: Literal["float", "panel", "stand", "walk", "sit", "drag", "hide", "exit", "compose", "dismiss", "run", "larger", "smaller", "normal"]):
            if action in ("walk","run"):
                check_stop()
            controls.put(action)
            return {"ok": True}

    def handle_desktop(text):
        command = command_from(text)
        return context.respond(command) if command else None

    from backend.desktop_help import FieldHelp
    help_session=FieldHelp(initiative) if controls is not None else None
    app.include_router(routes(desktop_handler=handle_desktop if controls is not None else None,field_help=help_session))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    sensor_health = {}

    @app.middleware("http")
    async def guard(req: Request, call_next):
        if token and not secrets.compare_digest(req.headers.get("x-aeris-session", "").encode(), token):
            return JSONResponse({"detail": "Private desktop session required."}, 403)
        if req.method != "GET" and req.headers.get("origin") != f"http://127.0.0.1:{port}":
            return JSONResponse({"detail": "Only the local desktop may send commands."}, 403)
        response = await call_next(req)
        # Log changes in service availability only, never media or transcripts.
        if req.url.path in ("/api/presence/signals", "/api/presence/listen"):
            if sensor_health.get(req.url.path) != response.status_code:
                sensor_health[req.url.path] = response.status_code
                print("Companion", req.url.path, response.status_code, flush=True)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    preference = Path.home() / ".aeris-avatar"

    @app.post("/api/presence/avatar")
    def select_avatar(person: Literal["man", "woman"]):
        preference.write_text(person, encoding="ascii")
        return {"ok": True}

    @app.get("/")
    def home():
        person = "man" if preference.exists() and preference.read_bytes() == b"man" else "woman"
        fields = preferences.read_bytes().split() if preferences.exists() else []
        language = (
            fields[0].decode() if len(fields) == 2 and fields[0] in (b"english", b"tanglish") else "auto"
        )
        register = (
            fields[1].decode() if len(fields) == 2 and fields[1] in (b"friendly", b"professional") else "auto"
        )
        mode = ("float" if floating else "panel") if controls is not None else ""
        return HTMLResponse(
            (DIST / "companion.html")
            .read_text(encoding="utf-8-sig")
            .replace(
                "<body>",
                f'<body data-desktop="{person}" data-mode="{mode}" data-auto="{int(initiative.enabled)}" data-language="{language}" data-register="{register}">',
            ), headers={"Cache-Control": "no-store"}
        )

    @app.get("/guide.html")
    def guide():
        return FileResponse(DIST / "guide.html", headers={"Cache-Control": "no-store"})

    @app.get("/aeris-man.glb")
    def male_model():
        return FileResponse(DIST / "aeris-man.glb")

    @app.get("/aeris-mira.vrm")
    def model():
        return FileResponse(DIST / "aeris-mira.vrm")

    app.mount("/assets", StaticFiles(directory=DIST / "assets"))
    return app


def floating_image(frame):
    """Recover a premultiplied alpha edge from the floating view's green matte."""
    import numpy as np
    from PySide6.QtGui import QImage

    image = frame.convertToFormat(QImage.Format_RGBA8888_Premultiplied)
    pixels = np.frombuffer(image.bits(), dtype=np.uint8).reshape(image.height(), image.width(), 4)
    red, green, blue, alpha = pixels.transpose(2, 0, 1)
    base = np.maximum(red, blue)
    # Preserve teal controls and small natural color differences in opaque pixels.
    excess = green.astype(np.int16) - base
    key = excess > 24
    np.subtract(255, excess, out=alpha, where=key, casting="unsafe")
    np.copyto(green, base, where=key)
    return image


def main():
    from launcher import start_local_model

    check_motion = "--check-motion" in sys.argv
    check_chat = "--check-quick-chat" in sys.argv
    checking = check_chat or "--check-render" in sys.argv or check_motion
    if not checking:
        start_local_model()
    from PySide6.QtCore import Qt, QUrl, QTimer
    from PySide6.QtWidgets import QApplication, QMainWindow, QWidget
    from PySide6.QtQuickWidgets import QQuickWidget
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtGui import QColor, QCursor, QPainter, QMouseEvent
    from PySide6.QtCore import QEvent

    class FloatingFrame(QWidget):
        """Replace the entire floating surface, including transparent pixels."""

        def __init__(self, container):
            super().__init__(container)
            self.image = None
            self.setMouseTracking(True)
            # This layer supplies every pixel. Don't composite the web widget a second time.
            self.setAttribute(Qt.WA_OpaquePaintEvent)
            self.hide()

        def event(self, event):
            # Floating controls still belong to the web view. Mirror local pointer
            # coordinates while its render surface sits outside the visible area.
            if event.type() in (
                QEvent.MouseMove,
                QEvent.MouseButtonPress,
                QEvent.MouseButtonRelease,
                QEvent.MouseButtonDblClick,
            ):
                forwarded = QMouseEvent(
                    event.type(),
                    event.position(),
                    event.globalPosition(),
                    event.button(),
                    event.buttons(),
                    event.modifiers(),
                )
                QApplication.sendEvent(view.focusProxy() or view, forwarded)
                return True
            if event.type() in (QEvent.Leave, QEvent.Wheel):
                QApplication.sendEvent(view.focusProxy() or view, event.clone())
                return True
            return super().event(event)

        def present(self, view):
            surface = view.findChild(QQuickWidget)
            if surface is None or not surface.isVisible():
                self.hide()
                return
            frame = surface.grabFramebuffer()
            if frame.isNull():
                return
            self.image = floating_image(frame)
            if self.geometry() != view.rect():
                self.setGeometry(view.rect())
            # Chromium can restack the internal widget after initial page load.
            self.raise_()
            if self.isHidden():
                self.show()
                # Some Windows Qt/Chromium combinations blend new transparent pixels
                # over the last WebGL frame. Force a full opaque repaint underneath
                # the replacement layer. Only the floating view uses this matte.
                view.page().setBackgroundColor(QColor(0, 255, 0))
            self.update()

        def paintEvent(self, event):
            with QPainter(self) as painter:
                painter.setCompositionMode(QPainter.CompositionMode_Source)
                if self.image is not None:
                    painter.drawImage(self.rect(), self.image)
                else:
                    painter.fillRect(self.rect(), Qt.transparent)

    gui = QApplication(sys.argv)
    controls = queue.SimpleQueue()
    initiative = Initiative()
    floating = "--float" in sys.argv or check_motion or check_chat
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        from backend.live_watch import Monitor

        monitor = Monitor()
        token = secrets.token_urlsafe(32).encode()
        app = desktop_app(port, controls, floating, initiative, token, monitor)
        if checking:
            initiative.enabled = False
        server = uvicorn.Server(
            uvicorn.Config(app, proxy_headers=False, log_level="error", use_colors=False, access_log=False)
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.02)
        if not server.started:
            raise RuntimeError("Unable to start desktop API")
        window = QMainWindow()
        window.setWindowTitle("Aeris Desktop Companion - Auto")
        window.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        window.setAttribute(Qt.WA_TranslucentBackground)
        window.setStyleSheet("background: transparent;")
        screen = gui.primaryScreen().availableGeometry()
        window.resize(420, min(780, screen.height() - 70))
        window.move(screen.right() - 450, screen.top() + 36)
        from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor

        class PrivateSession(QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, info):
                url = info.requestUrl()
                if url.scheme() == "http" and url.host() == "127.0.0.1" and url.port() == port:
                    info.setHttpHeader(b"X-Aeris-Session", token)
                elif url.scheme() not in ("blob", "data", "about"):
                    info.block(True)

        container = QWidget()
        window.setCentralWidget(container)
        view = QWebEngineView(container)
        session = PrivateSession(view)
        view.page().setUrlRequestInterceptor(session)
        layer = FloatingFrame(container)

        def prepare_surface(*_):
            for widget in [view, *view.findChildren(QQuickWidget)]:
                widget.setAttribute(Qt.WA_OpaquePaintEvent, False)
                widget.setAttribute(Qt.WA_NoSystemBackground, False)

        view.loadFinished.connect(prepare_surface)
        view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        view.settings().setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, False)
        url = f"http://127.0.0.1:{port}/"
        from backend import field_guide
        field_guide.install(window,url.rstrip("/"),session)
        print(url, flush=True)
        from PySide6.QtWebEngineCore import QWebEnginePermission
        from PySide6.QtWidgets import QMessageBox
        from backend.scan_download import attach
        attach(view, f"http://127.0.0.1:{port}")
        if not checking:
            from backend.companion_senses import connect_companion
            camera_allowed,release_sensors=connect_companion(view,window,url)
            gui.aboutToQuit.connect(release_sensors)

        def permission(request):
            origin = request.origin()
            if (
                origin.scheme() == "http"
                and origin.host() == "127.0.0.1"
                and origin.port() == port
                and request.permissionType() == QWebEnginePermission.PermissionType.MediaVideoCapture
                and not checking and camera_allowed()
            ):
                request.grant()
            else:
                request.deny()

        view.page().permissionRequested.connect(permission)
        ready = False
        waiting = QTimer(window)

        def report_render(name):
            nonlocal ready
            if name in ("Mira", "Kai"):
                ready = True
                waiting.stop()
                print(f"Aeris rendered {name}.", flush=True)
                if check_motion:
                    start_motion_check()
                elif check_chat:
                    from PySide6.QtTest import QTest
                    def verify(value):
                        nonlocal ready
                        ready = bool(value and composing and floating)
                        print("Quick chat keyboard:", ready, flush=True)
                        gui.quit()

                    def type_sample():
                        QTest.keyClicks(view.focusProxy() or view, "hello")
                        QTimer.singleShot(450, lambda: view.page().runJavaScript(
                            "document.querySelector('.desk-quick input')?.value === 'hello'", verify))

                    QTest.mouseClick(layer, Qt.LeftButton, pos=layer.rect().center())
                    QTimer.singleShot(650, type_sample)
                elif checking:
                    gui.quit()
            elif time.monotonic() >= deadline:
                waiting.stop()
                if checking:
                    print("Aeris could not verify the 3D view.", file=sys.stderr)
                    gui.quit()
                elif (
                    QMessageBox.question(
                        window,
                        "Aeris startup",
                        "The 3D character is taking longer than expected. Reload the interface?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    == QMessageBox.Yes
                ):
                    view.reload()
                    verify_render()

        def verify_render():
            nonlocal deadline
            deadline = time.monotonic() + 40
            waiting.start(500)

        deadline = 0.0
        waiting.timeout.connect(
            lambda: view.page().runJavaScript(
                "document.querySelector('.live-person canvas')?.dataset.character || ''", report_render
            )
        )
        view.load(QUrl(url))
        verify_render()
        motion = "stand"
        direction = -1
        x = 0.0
        drag = None
        composing = False
        last = time.monotonic()
        next_check = last
        movement = Movement(last)
        next_auto = last
        from backend import paint_strokes

        DRAWING = paint_strokes.DRAWING

        scale = 1.0
        next_gaze = last
        def position(initial=False, resize=False):
            nonlocal x
            area = window.screen().availableGeometry()
            width, height = (round(252*scale), round(402*scale)) if floating else (430, min(784, area.height() - 40))
            left = area.right() - width - 20 if initial else window.x() + (window.width() - width) // 2
            x = max(area.left(), min(left, area.right() - width + 1))
            width, height = min(width,area.width()), min(height,area.height())
            bottom = window.geometry().bottom() if resize else area.bottom()
            top = max(area.top(), min(bottom,area.bottom()) - height + 1)
            window.setGeometry(int(x), top, width, height)
            view.setGeometry(width + 4 if floating else 0, 0, width, height)
            if not floating:
                layer.hide()
                view.setFocus()

        def notify():
            view.page().runJavaScript(
                f"window.dispatchEvent(new CustomEvent('aeris-motion',{{detail:{{motion:'{motion}',direction:{direction},floating:{str(floating).lower()}}}}}))"
            )

        def tick():
            nonlocal floating, motion, x, direction, drag, last, next_check, next_auto, composing, scale, next_gaze
            now = time.monotonic()
            dt, last = min(0.06, now - last), now
            if not window.isMinimized():
                if floating:
                    layer.present(view)
                elif not layer.isHidden():
                    layer.hide()
                    view.update()
            if checking and not check_chat:
                return
            if floating and now >= next_gaze and not window.isMinimized() and not checking:
                next_gaze = now + .10
                offset = QCursor.pos() - window.geometry().center()
                gx = max(-1,min(1,offset.x()/425))
                gy = max(-1,min(1,(-offset.y()-window.height()*.27)/320))
                view.page().runJavaScript(f"window.aerisCursor={{x:{gx:.2f},y:{gy:.2f}}}")
            while not controls.empty():
                action = controls.get()
                movement.override(now, 5 if action in ("resume", "float") else 90)
                if action in ("pause", "resume"):
                    motion = "stand"
                    notify()
                    continue
                if action in ("compose", "dismiss"):
                    composing = action == "compose" and floating
                    if composing:
                        if motion in ("walk","run"):
                            motion = "stand"
                            notify()
                        (view.focusProxy() or view).setFocus()
                    else:
                        movement.override(now, 3)
                    continue
                if action in ("larger","smaller","normal"):
                    if floating:
                        scale = {"larger":1.3,"smaller":.86,"normal":1.0}[action]
                        position(resize=True)
                    continue
                if action == "exit":
                    window.close()
                    return
                if action == "hide":
                    window.showMinimized()
                elif action == "drag":
                    drag = QCursor.pos() - window.pos()
                    motion = "stand"
                    notify()
                elif action in ("float", "panel"):
                    floating = action == "float"
                    if not floating:
                        view.page().runJavaScript("delete window.aerisCursor")
                        view.page().setBackgroundColor(QColor(14, 22, 34))
                    motion = "stand"
                    position()
                    notify()
                elif action in ("stand", "walk", "sit", "run"):
                    motion = action
                    x = float(window.x())
                    notify()
            if DRAWING.is_set() and motion != "draw":
                motion = "draw"
                movement.override(now, 45)
                notify()
            elif not DRAWING.is_set() and motion == "draw":
                motion = "stand"
                notify()
            if motion == "draw":
                pen_x, pen_y = paint_strokes.POINT
                view.page().runJavaScript(f"window.aerisPen=[{pen_x:.3f},{pen_y:.3f}]")
            if drag is not None:
                if gui.mouseButtons() & Qt.LeftButton:
                    pointer = QCursor.pos()
                    bounds = (gui.screenAt(pointer) or window.screen()).availableGeometry()
                    pos = pointer - drag
                    window.move(
                        max(bounds.left(), min(pos.x(), bounds.right() - window.width() + 1)),
                        max(bounds.top(), min(pos.y(), bounds.bottom() - window.height() + 1)),
                    )
                    x = float(window.x())
                else:
                    drag = None
            if (
                floating
                and not composing
                and not DRAWING.is_set()
                and initiative.enabled
                and not window.isMinimized()
                and drag is None
                and now >= next_auto
            ):
                next_auto = now + 0.2
                bounds = window.screen().availableGeometry()
                hover = window.geometry().contains(QCursor.pos())
                stale = initiative.last_tick is None or now - initiative.last_tick > 12
                decision = None
                if not stale:
                    try:
                        check_stop()
                    except Exception:
                        movement.override(now)
                    else:
                        decision = movement.choose(
                            now,
                            initiative.quiet,
                            hover,
                            x,
                            bounds.left(),
                            bounds.right() - window.width() + 1,
                        )
                elif movement.walking:
                    movement.override(now, 5)
                    decision = ("stand", 0)
                if decision:
                    motion, facing = decision
                    direction = facing or direction
                    notify()
            if not floating or motion not in ("walk","run") or window.isMinimized():
                return
            if now >= next_check:
                next_check = now + 0.5
                try:
                    check_stop()
                except Exception:
                    movement.override(now)
                    motion = "stand"
                    notify()
                    return
            bounds = window.screen().availableGeometry()
            left, right = bounds.left(), bounds.right() - window.width() + 1
            x += direction * dt * (245 if motion=="run" else 128) * scale
            if x < left or x > right:
                direction = 1 if x < left else -1
                x = max(left, min(right, x))
                notify()
            window.move(round(x), window.y())

        def start_motion_check():
            # Compare what Qt actually painted with the latest clean WebGL frame.
            # A canvas-only check misses trails left in Windows' backing store.
            nonlocal ready
            ready = False
            QTimer.singleShot(14000, gui.quit)
            poses = iter(("stand", "walk", "sit", "stand"))
            silhouettes = []

            def advance():
                nonlocal motion, ready
                target = next(poses, None)
                if target is None:
                    ready = silhouettes[2] - silhouettes[0] > 10 and abs(silhouettes[3] - silhouettes[0]) < 8
                    if ready:
                        print("Aeris motion and transparency verified.", flush=True)
                    gui.quit()
                    return
                motion = target
                notify()
                QTimer.singleShot(1300, compare)

            def compare():
                import numpy as np
                from PySide6.QtGui import QImage

                def alpha(image):
                    rgba = image.convertToFormat(QImage.Format_RGBA8888)
                    return (
                        np.frombuffer(rgba.constBits(), dtype=np.uint8)
                        .reshape(rgba.height(), rgba.width(), 4)[:, :, 3]
                        .copy()
                    )

                if layer.image is None:
                    gui.quit()
                    return
                if view.geometry().intersects(container.rect()) or layer.isHidden():
                    print("Unfiltered render surface is visible.", flush=True)
                    gui.quit()
                    return
                expected = alpha(layer.image)
                actual = alpha(window.grab().toImage())
                if actual.shape != expected.shape:
                    gui.quit()
                    return
                stale = int(np.count_nonzero((expected < 5) & (actual > 80)))
                print(f"{motion}: {stale} stale pixels", flush=True)
                h, w = expected.shape
                region = expected[h // 10 : h * 7 // 10, w // 3 : 2 * w // 3]
                rows = np.flatnonzero((region > 160).sum(axis=1) > 6)
                if stale > expected.size * 0.002 or not len(rows):
                    gui.quit()
                    return
                silhouettes.append(int(rows[0]))
                print(f"Silhouette starts at {rows[0]}", flush=True)
                advance()

            advance()

        background = threading.Thread(target=monitor.run, args=(initiative, check_stop), daemon=True)
        if not checking:
            background.start()
        else:
            window.setAttribute(Qt.WA_ShowWithoutActivating)
            window.setWindowOpacity(0)
        window.showNormal()
        position(True)
        QTimer.singleShot(400, lambda: position(True))
        timer = QTimer()
        timer.timeout.connect(tick)
        timer.setTimerType(Qt.PreciseTimer)
        if not checking or check_motion or check_chat:
            timer.start(25)
        gui.exec()
        monitor.quit.set()
        server.should_exit = True
        thread.join(2)
        if checking and not ready:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
