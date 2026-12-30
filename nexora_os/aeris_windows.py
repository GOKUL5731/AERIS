"""Aeris Windows host with an outbound paired Cloudflare connection."""
import os
import sys
import time
import threading
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ["LOCALAPPDATA"]) / "Aeris"
EXE = ROOT.parent / "Aeris.exe"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
URL = "http://127.0.0.1:8000"


def desktop_unlocked():
    """Suspend the local microphone while the secure desktop or lock screen is active."""
    import ctypes
    user=ctypes.WinDLL("user32")
    user.OpenInputDesktop.restype=ctypes.c_void_p
    desktop=user.OpenInputDesktop(0,False,0x0001)
    if not desktop:
        return False
    try:
        name=ctypes.create_unicode_buffer(256)
        size=ctypes.c_ulong()
        ok=user.GetUserObjectInformationW(ctypes.c_void_p(desktop),2,name,ctypes.sizeof(name),ctypes.byref(size))
        return bool(ok and name.value.casefold()=="default")
    finally:
        user.CloseDesktop(ctypes.c_void_p(desktop))


def owns_voice():
    from backend.companion_senses import companion_active, listener_event
    return not (DATA/"voice-paused").exists() and not companion_active(listener_event()) and desktop_unlocked()


def configure_wake(page,tray,menu,ready):
    from backend.companion_senses import companion_active, listener_event
    from PySide6.QtCore import QTimer
    from PySide6.QtWebEngineCore import QWebEngineScript
    paused=DATA/"voice-paused"
    action=menu.addAction("Listen for Aeris in the background")
    action.setCheckable(True)
    action.setChecked(not paused.exists())
    script=QWebEngineScript()
    script.setName("Aeris Windows voice host")
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setRunsOnSubFrames(False)
    script.setSourceCode(f"if(location.origin==='{URL}')window.aerisVoiceHost='waiting'")
    page.scripts().insert(script)
    last=None
    generation=0

    def sync(force=False):
        nonlocal generation,last
        if not ready() or page.url().toString().rstrip("/")!=URL:
            last=None
            return
        enabled=action.isChecked()
        state="off" if not enabled else "on" if desktop_unlocked() else "locked"
        if state=="on" and companion_active(listener_event()):
            state="companion"
        if not force and state==last:
            return
        if last=="on" and state!="on":
            from backend.gpu_runtime import release_speech
            threading.Thread(target=release_speech,daemon=True,name="aeris-release-speech").start()
        tray.setToolTip(tray.toolTip().split(" | Voice")[0]+" | Voice "+state)
        generation+=1
        last=state
        page.runJavaScript("window.aerisVoiceHost='"+state+"';window.dispatchEvent(new Event('aeris-voice-host'));")
        action.setText("Listen for Aeris in the background"+(" (paused while locked)" if state=="locked" else ""))

    def change(enabled):
        try:
            if enabled:
                paused.unlink(missing_ok=True)
            else:
                paused.touch()
        except OSError:
            tray.showMessage("Aeris","Voice changed for this session only. I couldn't save the setting.")
        sync(True)

    def tick():
        action.setChecked(not paused.exists())
        sync()
        if last not in ("on","off","companion"):
            return
        version=generation
        def stopped(value):
            if version==generation and value in ("requested","stopped"):
                enabled=value=="requested"
                action.setChecked(enabled)
                change(enabled)
        page.runJavaScript("if(window.aerisVoiceHost==='on')window.dispatchEvent(new Event('aeris-voice-tick'));window.aerisVoiceHost",stopped)

    action.triggered.connect(change)
    page.loadFinished.connect(lambda ok:sync(True) if ok else None)
    timer=QTimer(page)
    timer.timeout.connect(tick)
    timer.start(1000)
    return action


def configure_home_audio(page):
    """Permit spoken reactions only on the app's own local page."""
    from PySide6.QtWebEngineCore import QWebEngineSettings
    setting = QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture
    def update(url):
        local = url.scheme() == "http" and url.host() == "127.0.0.1" and url.port() == 8000
        page.settings().setAttribute(setting, not local)
    page.urlChanged.connect(update)
    update(page.url())


def startup(enable=None):
    command = f'"{ROOT / "venv/Scripts/pythonw.exe"}" -E -s "{ROOT / "aeris_windows.py"}" --background'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        try:
            current = winreg.QueryValueEx(key, "Aeris")[0]
        except FileNotFoundError:
            current = None
        if enable is None:
            return current in (command, f'"{EXE}" --background')
        if current and current not in (command, f'"{EXE}" --background'):
            raise OSError("Another installation uses this entry.")
        if enable:
            winreg.SetValueEx(key, "Aeris", 0, winreg.REG_SZ, command)
        elif current:
            winreg.DeleteValue(key, "Aeris")


class EscapeStop:
    """Observe Escape edges only while a local desktop request owns input."""
    def __init__(self):
        self.owner=None
        self.held=False
        self.first=None

    def tick(self,owner,pressed,cancel):
        if self.owner!=owner:
            self.first=None
            self.owner=owner
        down=bool(owner and pressed())
        if down and not self.held:
            now=time.monotonic()
            if self.first is not None and now-self.first<=.65:
                cancel(owner)
                self.first=None
            else:
                self.first=now
        self.held=down


def main():
    os.chdir(ROOT)
    os.environ.update(AERIS_LOCAL_ONLY="1", AERIS_PRIVACY_MODE="LOCAL_ONLY",
                      AERIS_ZERO_COST_ONLY="1", AERIS_ALLOW_PAID_USAGE="0",
                      AERIS_CLOUD_PROVIDER_ORDER="LOCAL_HF_VISION,LOCAL_COMPATIBLE,LOCAL_OLLAMA,CUSTOM")
    from PySide6.QtCore import QTimer, QUrl, Qt, QLockFile
    from PySide6.QtGui import QIcon, QColor
    from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEnginePermission
    from aeris_relay import Relay
    from launcher import start_local_model, port_available, probe_running_revision

    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aeris.Windows.Assistant")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Aeris")
    icon = QIcon(str(ROOT / "frontend/public/aeris-512.png"))
    app.setWindowIcon(icon)
    DATA.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(DATA / "windows.lock"))
    lock.setStaleLockTime(0)
    request_pair = DATA / "pair.request"
    wake = DATA / "show.request"
    if not lock.tryLock(0):
        if "--pair" in sys.argv:
            request_pair.touch()
        elif "--background" not in sys.argv:
            wake.touch()
        return
    wake.unlink(missing_ok=True)
    tray = QSystemTrayIcon(icon)
    menu = QMenu()
    tray.setContextMenu(menu)
    relay = Relay()
    local = {"status": "Starting", "server": None}
    hidden = "--background" in sys.argv

    from PySide6.QtWidgets import QSplitter
    from PySide6.QtGui import QShortcut, QKeySequence
    from aeris_browser import BrowserPanel

    from PySide6.QtCore import QEvent
    from backend.file_group import dashboard_activation

    class Home(QSplitter):
        def changeEvent(self, event):
            super().changeEvent(event)
            if event.type() == QEvent.ActivationChange:
                dashboard_activation(int(self.winId()) if self.isActiveWindow() else None)

        def closeEvent(self, event):
            if tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
                event.ignore()
                self.hide()
            else:
                app.quit()

    shell = Home(Qt.Horizontal)
    shell.setChildrenCollapsible(False)
    shell.setHandleWidth(4)
    home = QWebEngineView()
    home.setMinimumWidth(320)
    shell.addWidget(home)
    home.setZoomFactor(1.0)
    home.page().zoomFactorChanged.connect(
        lambda factor: home.setZoomFactor(1.0) if abs(factor-1.0)>0.001 else None
    )
    shell.resize(1280, 800)
    shell.setWindowTitle("Aeris")
    shell.setWindowIcon(icon)
    configure_home_audio(home.page())
    home.page().setBackgroundColor(QColor("#090706"))
    home.setHtml('<body style="background:#090706;color:#ff9a43;display:grid;place-items:center;font:24px Segoe UI">Starting Aeris…</body>')

    def retry_start():
        if local["status"]=="Ready" and home.url().toString().rstrip("/")==URL:
            home.reload()

    def rendered(ok):
        if home.url().toString().rstrip("/") == URL:
            if not ok:
                QTimer.singleShot(5000,retry_start)
                return
            home.page().runJavaScript("!!document.querySelector('#root canvas')", lambda present:
                                      print("Aeris Home rendered:", bool(present), flush=True))
    home.loadFinished.connect(lambda ok: QTimer.singleShot(3000, lambda: rendered(ok)))

    def permission(request):
        kinds = QWebEnginePermission.PermissionType
        label = {kinds.MediaAudioCapture:"microphone", kinds.MediaVideoCapture:"camera"}.get(request.permissionType())
        if (label and request.origin().toString().rstrip("/") == URL and home.isVisible()
                and QMessageBox.question(home, "Aeris", f"Allow access to your {label}?",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes):
            request.grant()
        else:
            request.deny()

    home.page().permissionRequested.connect(permission)
    from backend.scan_download import attach
    attach(home, URL)

    def show():
        if not shell.isVisible() or shell.isMinimized():
            shell.showNormal()
        shell.raise_()
        shell.activateWindow()

    browser=BrowserPanel(shell,show)
    from backend.field_guide import install
    guide_timer=install(shell,URL)
    from backend import screen_ink
    ink_timer=screen_ink.install(shell)
    shell.addWidget(browser)
    browser.hide()
    def address_bar():
        browser.open_panel()
        browser.location.setFocus()
        browser.location.selectAll()
    shortcut=QShortcut(QKeySequence("Ctrl+L"),shell)
    shortcut.activated.connect(address_bar)
    if "--browser" in sys.argv:
        QTimer.singleShot(450,address_bar)

    closing = threading.Event()

    def backend():
        try:
            start_local_model()
            while not port_available(8000):
                import psutil
                info = probe_running_revision()
                pid = info.get("process_id")
                if pid and info["status"] in ("MATCHES_IMPORT_SNAPSHOT", "SOURCE_CHANGED"):
                    proc = psutil.Process(pid)
                    if (Path(proc.cwd()).resolve() == ROOT and "backend.server:app" in proc.cmdline()
                            and any(c.laddr.port == 8000 and c.status == "LISTEN" for c in proc.net_connections("tcp"))):
                        local["status"] = ("Dashboard update pending" if info["status"] == "SOURCE_CHANGED"
                                           else "Existing dashboard")
                        while not closing.wait(1):
                            if not proc.is_running():
                                break
                        if closing.is_set():
                            return
                        local["status"] = "Starting"
                        continue
                local["status"] = "Port 8000 unavailable"
                return
            if closing.is_set():
                return
            from backend.dashboard_build import ensure_dashboard, validate, current
            frontend = ROOT / "frontend"
            if not current(frontend):
                local["status"] = "Updating dashboard"
                try:
                    ensure_dashboard(frontend)
                except Exception:
                    try:
                        validate(frontend / "dist")
                    except (OSError, ValueError):
                        local["status"] = "Dashboard build failed"
                        return
                    local["update_failed"] = True
                local["status"] = "Starting"
                if closing.is_set():
                    return
            import uvicorn
            server = uvicorn.Server(uvicorn.Config("backend.server:app", host="127.0.0.1", port=8000,
                                                   proxy_headers=False, access_log=False, log_level="error"))
            local["server"] = server
            server.run()
        finally:
            if local["status"] == "Starting" or local["status"] == "Ready":
                local["status"] = "Dashboard stopped"

    worker = threading.Thread(target=backend, daemon=True)
    worker.start()
    menu.addAction("Open Aeris", show)
    voice_action=configure_wake(home.page(),tray,menu,lambda: local["status"]=="Ready")
    menu.addAction("Open Aeris browser", address_bar)
    def companion():
        import subprocess
        import psutil
        for proc in psutil.process_iter(["name", "cmdline"]):
            if proc.info["name"] == "pythonw.exe" and "aeris_desktop.py" in (proc.info["cmdline"] or []):
                tray.showMessage("Aeris", "The desktop companion is already open.")
                return
        subprocess.Popen([sys.executable, "aeris_desktop.py", "--float"], cwd=ROOT)

    menu.addAction("Open separate 3D companion", companion)
    from backend import live_watch, briefing_schedule, network_review
    from backend.presence import check_stop,desktop,request_desktop_stop
    escape=EscapeStop()
    escape_timer=QTimer(shell)
    escape_timer.timeout.connect(lambda:escape.tick(desktop.owner,
        lambda:ctypes.windll.user32.GetAsyncKeyState(0x1B)&0x8000,request_desktop_stop))
    escape_timer.start(25)
    from aeris_devices import SHARE_RUNS

    from aeris_movie import MovieCaption
    movie_caption = MovieCaption(home, URL, closing, DATA / "movie-reactions-off", menu, local)
    monitor = live_watch.Monitor()
    dns_flag=DATA / "automatic-dns-recovery"
    watchers = [
        threading.Thread(target=network_review.monitor_dns,args=(monitor.quit,dns_flag,check_stop),daemon=True),
        threading.Thread(target=briefing_schedule.run, args=(monitor, check_stop), daemon=True),
        threading.Thread(target=monitor.run, args=(None, check_stop), daemon=True),
        threading.Thread(target=monitor.reminders, args=(check_stop,), daemon=True),
    ]
    for watcher in watchers:
        watcher.start()

    def option(name, flag):
        item = menu.addAction(name)
        item.setCheckable(True)
        item.setChecked(flag.is_file())

        def persist(active):
            try:
                if active:
                    flag.touch()
                else:
                    flag.unlink(missing_ok=True)
            except OSError:
                item.setChecked(flag.is_file())
                tray.showMessage("Aeris", "Could not change this setting.")
        item.triggered.connect(persist)

    option("Pause background automations", live_watch.BACKGROUND_PAUSED)
    option("Automatically clear DNS cache after repeated Aeris lookup failures", dns_flag)
    option("Share automation status with paired devices", SHARE_RUNS)
    runs = menu.addMenu("Automation history")

    def recent_runs():
        from datetime import datetime
        runs.clear()
        try:
            check_stop()
            snapshot = live_watch.history()
            status = "Enabled" if snapshot["enabled"] else "Paused"
            runs.addAction(f"{status} · {len(snapshot['active'])} rules").setEnabled(False)
            for event in snapshot["events"]:
                when = datetime.fromtimestamp(event["time"]).strftime("%b %d %H:%M")
                runs.addAction(f"{when} · {event['rule']} · {event['status']}").setEnabled(False)
            if not snapshot["events"]:
                runs.addAction("No automation runs yet").setEnabled(False)
        except Exception:
            runs.addAction("History unavailable").setEnabled(False)

    runs.aboutToShow.connect(recent_runs)
    tray.messageClicked.connect(show)
    dashboard = menu.addAction("Starting")
    dashboard.setEnabled(False)
    menu.addSeparator()
    disabled = DATA / "cloud.off"
    cloud = menu.addAction("Cloud connection")
    cloud.setCheckable(True)
    cloud.setChecked(not disabled.exists())
    if cloud.isChecked():
        relay.start()

    def toggle(on):
        if on:
            disabled.unlink(missing_ok=True)
            relay.start()
        else:
            disabled.touch()
            relay.close()

    cloud.triggered.connect(toggle)
    pairing = QMessageBox()
    pairing.setWindowTitle("Pair a device")
    pairing.setTextFormat(Qt.PlainText)
    pairing.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    from aeris_devices import qr_png, registered, revoke
    from PySide6.QtGui import QPixmap
    pair = menu.addAction("Pair a device", pairing.show)
    browsers = menu.addMenu("Registered devices")
    from backend.window_share import sharing
    from backend.window_share_ui import install as install_sharing
    refresh_sharing, stop_sharing = install_sharing(app, home, menu, tray, relay)

    def remove_device(device):
        revoke(device)
        owner = sharing.status()[0]
        if owner and owner[0]==device:
            stop_sharing()
        if cloud.isChecked():
            relay.close()
            relay.start()
        tray.showMessage("Aeris", "Removed Windows access. Cloud access updates when Windows reconnects to Cloudflare.")

    def refresh_browsers():
        browsers.clear()
        entries = registered()
        if not entries:
            browsers.addAction("No registered browsers").setEnabled(False)
        for device, row in entries.items():
            created = time.strftime("%d %b %H:%M", time.localtime(row["created"]))
            action = browsers.addAction(f"Revoke {row['name']} · {created} · {device[:6]}")
            action.triggered.connect(lambda checked=False, d=device: remove_device(d))

    browsers.aboutToShow.connect(refresh_browsers)
    menu.addSeparator()
    from backend import portfolio_visits
    portfolio_visits.install(menu, tray, DATA)
    login = menu.addAction("Start with Windows")
    login.setCheckable(True)
    login.setChecked(startup())

    def set_login(on):
        try:
            startup(on)
        except OSError:
            login.setChecked(not on)
            tray.showMessage("Aeris", "Could not change Windows startup.")

    login.triggered.connect(set_login)
    menu.addAction("Quit Aeris", app.quit)
    tray.activated.connect(lambda reason: show() if reason == QSystemTrayIcon.Trigger else None)
    tray.show()
    if not hidden or not QSystemTrayIcon.isSystemTrayAvailable():
        show()

    previous = None
    pair_requested = "--pair" in sys.argv
    def refresh():
        nonlocal previous, pair_requested
        refresh_sharing()
        if not monitor.messages.empty():
            tray.showMessage("Aeris", monitor.messages.get())
        if request_pair.exists():
            request_pair.unlink(missing_ok=True)
            pair_requested = True
        if pair_requested and previous and previous[2] and previous[2] == relay.state[1]:
            pairing.show()
            pairing.raise_()
            pairing.activateWindow()
            pair_requested = False
        if wake.exists():
            wake.unlink(missing_ok=True)
            show()
        if local["status"] == "Starting" and getattr(local["server"], "started", False):
            local["status"] = "Ready"
            if local.get("update_failed"):
                tray.showMessage("Aeris", "Dashboard update failed. Using the previous build.")
            if voice_action.isChecked() and owns_voice():
                from backend.live_voice import prepare_desktop_voice
                prepare_desktop_voice()
                from backend.gpu_runtime import warm
                threading.Thread(target=warm,args=(owns_voice,),daemon=True,name="aeris-gpu-warm").start()
        state, key, expiry = relay.state
        if key and time.time() >= expiry:
            state, key = "Renewing", ""
        snapshot = local["status"], state, key
        if previous == snapshot:
            return
        if not previous or previous[0] != snapshot[0]:
            dashboard.setText("Local  ·  " + snapshot[0])
            if snapshot[0] in ("Ready", "Existing dashboard", "Dashboard update pending"):
                if snapshot[0] == "Dashboard update pending":
                    tray.showMessage("Aeris", "The existing dashboard needs a restart. Close its launcher to load the update.")
                home.load(QUrl(URL))
            elif snapshot[0] == "Dashboard build failed":
                home.setHtml("<body style='background:#090706;color:white;font:20px Segoe UI'>"
                             "Dashboard build failed. Run Launch Aeris.cmd check for details.</body>")
            elif snapshot[0] not in ("Starting", "Updating dashboard"):
                home.setHtml("<body style='background:#090706;color:white;font:20px Segoe UI'>"
                             + snapshot[0] + ". Quit Aeris and restart after freeing port 8000.</body>")
        previous = snapshot
        cloud.setText("Cloud  ·  " + state)
        tray.setToolTip("Aeris  ·  " + snapshot[0] + "  ·  Cloud " + state + (" | Voice enabled" if voice_action.isChecked() else " | Voice paused"))
        pair.setEnabled(bool(key))
        if key:
            from aeris_cloud import URL as mobile
            qr = QPixmap()
            qr.loadFromData(qr_png(mobile, key))
            pairing.setIconPixmap(qr)
            pairing.setText("Scan this QR on your device or open\n" + mobile + "\n\nOne-time code\n" + key +
                            "\n\nExpires at " + time.strftime("%H:%M", time.localtime(expiry)) +
                            ". Keep this code private.\nUse your regular browser to stay registered.\nCloudflare processes paired messages.")
        else:
            pairing.close()
            pairing.setIconPixmap(QPixmap())
            pairing.setText("")
        (DATA / "windows.status").write_text(f"{os.getpid()} | {snapshot[0]} | Cloud {state}", encoding="ascii")

    timer = QTimer()
    timer.timeout.connect(refresh)
    timer.start(450)
    # End idle captures before the dashboard, audio library and Python worker
    # threads begin teardown. Closing a window to the tray is not an app quit.
    from backend import live_listen
    app.aboutToQuit.connect(live_listen.closing.set)
    app.exec()
    stop_sharing()
    tray.hide()
    closing.set()
    movie_caption.stop_audio()
    movie_caption.reader.end()
    movie_caption.hide()
    monitor.quit.set()
    for watcher in watchers:
        watcher.join(1)
    relay.close()
    if local["server"]:
        local["server"].should_exit = True
        worker.join(5)
    (DATA / "windows.status").unlink(missing_ok=True)
    lock.unlock()


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    if sys.stderr is None:
        sys.stderr = sys.stdout = (DATA / "windows.log").open("a", encoding="utf8", buffering=1)
    main()

