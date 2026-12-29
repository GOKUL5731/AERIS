"""Exercise both compact chat surfaces without touching the foreground player."""
import os
import queue
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def floating():
    import uvicorn
    from playwright.sync_api import sync_playwright, expect
    from aeris_desktop import desktop_app

    controls = queue.SimpleQueue()
    with socket.socket() as sock, sync_playwright() as browser_api:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        api = desktop_app(port, controls, floating=True, token=b"fixture")
        server = uvicorn.Server(uvicorn.Config(api, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs=dict(sockets=[sock]), daemon=True)
        thread.start()
        browser = browser_api.chromium.launch(channel="msedge", args=["--mute-audio"])
        try:
            page = browser.new_page(viewport=dict(width=252, height=402),
                                    extra_http_headers={"x-aeris-session":"fixture"})
            page.route("**/api/desk/observe**", lambda r: r.fulfill(json={}))
            page.route("**/api/presence/speech**", lambda r: r.fulfill(status=204))
            page.route("**/api/presence/turn", lambda r: r.fulfill(json={"reply":"Received " + r.request.post_data_json["text"]}))
            page.goto(f"http://127.0.0.1:{port}/")
            body = page.locator(".desk-body")
            body.click()
            box = page.locator(".desk-quick input")
            expect(box).to_be_focused()
            expect(box).to_be_in_viewport(ratio=1)
            assert controls.get(timeout=3) == "compose"
            page.keyboard.type("hello")
            page.keyboard.press("Enter")
            expect(page.locator(".desk-bubble")).to_have_text("Received hello")
            expect(box).to_have_value("")
            box.press("Escape")
            expect(box).to_be_hidden()
            assert controls.get(timeout=3) == "dismiss"
            body.hover()
            page.mouse.down()
            page.mouse.move(160,210,steps=4)
            page.mouse.up()
            assert controls.get(timeout=3) == "drag"
            expect(box).to_be_hidden()
            assert controls.empty()
            print("Float click, focus, type, Enter, reply, Escape and drag passed")
        finally:
            browser.close()
            server.should_exit = True
            thread.join(4)


def movie_chat():
    import win32gui, win32api
    from PySide6.QtCore import Qt, QPoint, QUrl
    from PySide6.QtWidgets import QApplication, QMenu, QLabel
    from PySide6.QtTest import QTest
    from backend import movie_companion as film
    import aeris_movie as movie
    from types import SimpleNamespace

    app = QApplication([])
    closed = threading.Event()
    closed.set()
    menu = QMenu()
    guest = movie.MovieCaption(SimpleNamespace(url=QUrl), "fixture", closed, Path("unused"), menu, {})
    guest.guard.stop()
    player = film.Player(123, os.getpid(), 1, b"fixture")
    c = film.companion
    c.enable(True)
    c.reset(player)
    c.joined = True
    c.last_seen = time.monotonic()
    c.subtitles = [(c.last_seen, "Catch the morning train")]
    guest.reaction = (c.generation, player, "hello", False)
    guest.chat_generation = c.generation
    guest.avatar = QLabel("Kai")
    guest.avatar.setFixedSize(124,172)
    guest.layout().addWidget(guest.avatar, 0, Qt.AlignRight | Qt.AlignVCenter)
    win32gui.GetWindowRect = lambda hwnd: (0, 0, 800, 500)
    win32api.MonitorFromWindow = lambda *args: 1
    win32api.GetMonitorInfo = lambda monitor: dict(Device="test", Monitor=(0,0,800,600))
    returned = []
    surface = QLabel("Synthetic player")
    surface.show()
    def restore(hwnd):
        returned.append(hwnd)
        surface.activateWindow()
        app.processEvents()
    win32gui.SetForegroundWindow = restore
    win32gui.GetForegroundWindow = lambda: int(guest.entry.winId()) if guest.entry.isVisible() else player.hwnd
    film.capture = lambda player: None
    film.read_subtitle = lambda frame: None
    film.identify = lambda hwnd: player if hwnd == player.hwnd else None
    movie.foreground = film.foreground = lambda: film.identify(win32gui.GetForegroundWindow())
    guest.place_guest()
    app.processEvents()
    def click():
        QTest.mouseClick(guest, Qt.LeftButton, pos=guest.avatar.geometry().center())
        app.processEvents()
        guest.place_guest()
        assert guest.entry.isVisible() and guest.entry.input.hasFocus()
        assert guest.entry.y() >= guest.avatar.mapToGlobal(QPoint(0,172)).y()
    click()
    QTest.keyClick(guest.entry.input, Qt.Key_Escape)
    assert not guest.entry.isVisible() and returned == [123]
    click()
    QTest.keyClicks(guest.entry.input, "What did he just say?")
    QTest.keyClick(guest.entry.input, Qt.Key_Return)
    assert not guest.entry.isVisible() and returned == [123,123]
    for _ in range(200):
        time.sleep(.025)
        app.processEvents()
        if not guest.sending:
            break
    assert "morning train" in guest.label.text(), guest.label.text()
    click()
    win32gui.GetForegroundWindow = lambda: 999
    guest.place_guest()
    assert not guest.entry.isVisible() and not guest.isVisible()
    print("Movie click, placement, focus, Escape, player return, subtitle reply and app switch passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(AERIS_DATA_ROOT=directory, QT_QPA_PLATFORM="offscreen")
        floating()
        movie_chat()
