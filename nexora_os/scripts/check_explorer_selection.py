"""Native selection smoke test. Only test-owned files are eligible for approval."""
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

import win32gui
from PySide6.QtWidgets import QApplication, QLabel
from win32com.client import Dispatch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import file_group, live_skills, live_workbench, presence


class Dashboard(QLabel):
    def changeEvent(self, event):
        from PySide6.QtCore import QEvent
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange:
            file_group.dashboard_activation(int(self.winId()) if self.isActiveWindow() else None)


def wait_for(probe, message):
    until = time.monotonic() + (90 if "--interactive" in sys.argv else 8)
    while time.monotonic() < until:
        QApplication.processEvents()
        value = probe()
        if value:
            return value
        time.sleep(.05)
    raise AssertionError(message)


def main():
    app = QApplication([])
    dashboard = Dashboard("Aeris  ·  Checking file selection")
    dashboard.setWindowTitle("Aeris focus check")
    interactive = "--interactive" in sys.argv
    if interactive:
        dashboard.show()
    dashboard.resize(340, 80)
    shell = Dispatch("Shell.Application")
    existing = {int(item.HWND) for item in shell.Windows()}
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp)
        directory = root / "Aeris test selection"
        directory.mkdir()
        selected = [directory/"Class notes.txt", directory/"Monday.txt"]
        ignored = directory/"Keep here.txt"
        for file in (selected if interactive else [*selected, ignored]):
            file.write_bytes(file.name.encode())
        live_skills.DB = root/"history.sqlite3"
        presence.DATA = root
        live_workbench.picker = lambda mode: (_ for _ in ()).throw(AssertionError("Unexpected picker"))
        allowed = [False]

        def approve(source, label):
            allowed[0] = (str(directory/"Coursework") in label and ignored.name not in label
                          and all(file.name in label for file in selected))
            return allowed[0]

        presence.confirm = approve
        turn = presence.routes().routes[0].endpoint
        def candidate():
            for item in shell.Windows():
                if int(item.HWND) not in existing and item.LocationURL == directory.as_uri():
                    return item
        subprocess.Popen(["explorer.exe", "/n,", str(directory)])
        window = wait_for(candidate, "No isolated Explorer window")
        try:
            hwnd = int(window.HWND)
            simulated = "--simulate-focus" in sys.argv
            if simulated:
                print("Using simulated foreground handles with a live Explorer view")
                active = stack.enter_context(patch("win32gui.GetForegroundWindow",return_value=hwnd))
                stack.enter_context(patch("backend.desktop_context.current_target",
                                          return_value=SimpleNamespace(hwnd=hwnd,exe="explorer")))
            elif not interactive and win32gui.GetForegroundWindow()!=hwnd:
                win32gui.ShowWindow(hwnd, 9)
                try:
                    win32gui.SetForegroundWindow(hwnd)
                except win32gui.error:
                    print("Windows declined Explorer focus")
            wait_for(lambda:win32gui.GetForegroundWindow()==hwnd, "Explorer was not active")
            view = window.Document
            for index, path in enumerate([] if interactive else selected):
                item = wait_for(lambda:view.Folder.ParseName(path.name), "Test file not displayed")
                view.SelectItem(item, 1 | 8 | (4 if index==0 else 0))
            wait_for(lambda:set(file_group.explorer_selection() or []) == set(selected), "Selection mismatch")
            print("Read the two selected files directly from Explorer")
            if interactive:
                ignored.write_bytes(ignored.name.encode())
                dashboard.setText("Selection ready. Activate this test dashboard.")
            if simulated:
                active.return_value = int(dashboard.winId())
                file_group.dashboard_activation(active.return_value)
            elif not interactive:
                dashboard.show()
                dashboard.activateWindow()
            wait_for(lambda:win32gui.GetForegroundWindow()==int(dashboard.winId()), "Dashboard was not active")
            assert file_group.selection_window() == hwnd, f"Missing Explorer context, handoff={file_group._handoff}"
            # Keep the live request inside the test directory even if focus changes.
            read = file_group.explorer_selection
            def isolated_selection():
                paths = read()
                assert paths and set(paths) == set(selected)
                return paths
            file_group.explorer_selection = isolated_selection
            result = turn(presence.Conversation(text="Create a new folder called Coursework and move these files"))
            assert allowed[0] and result.get("verified"), result.get("reply")
            assert all((directory/"Coursework"/p.name).read_bytes()==p.name.encode() for p in selected)
            assert ignored.read_bytes()==ignored.name.encode()
            print("Verified Explorer to dashboard selection and group move")
            allowed[0] = False
            result = turn(presence.Conversation(text="Undo last file move"))
            assert allowed[0] and result.get("verified"), result.get("reply")
            assert all(p.read_bytes()==p.name.encode() for p in [*selected, ignored])
            assert not (directory/"Coursework").exists()
            print("Restored both test files and left the third file alone")
        finally:
            dashboard.close()
            if (candidate() and window.LocationURL == directory.as_uri()
                    and sum(int(w.HWND)==hwnd for w in shell.Windows())==1):
                window.Quit()
                wait_for(lambda:not win32gui.IsWindow(hwnd), "Test Explorer window did not close")
            app.quit()


if __name__ == "__main__":
    main()
