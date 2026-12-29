"""Windows-only consent and visible stop control for window sharing."""


def install(app, home, menu, tray, relay):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox
    from backend.window_share import sharing, window_for
    from backend.presence import check_stop, HTTPException
    from aeris_devices import registered
    from PySide6.QtWidgets import QInputDialog, QPushButton

    share_action = menu.addAction("Window sharing")
    stop_view = QPushButton()
    stop_view.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
    stop_view.setAttribute(Qt.WA_ShowWithoutActivating)
    stop_view.setStyleSheet("background:#921f12;color:white;font-size:15px;font-weight:600;padding:12px;border-radius:6px")

    def stop_sharing():
        sharing.stop()
        stop_view.hide()

    stop_view.clicked.connect(stop_sharing)

    def choose_window():
        from backend.live_apps import windows
        owner, code, active, _ = sharing.status()
        if active:
            stop_sharing()
            return
        if not owner:
            QMessageBox.information(home,"Share one window","On a paired phone open Devices, then Screen and Request window.")
            return
        device = registered().get(owner[0])
        if not device:
            stop_sharing()
            return
        options = [w for t in windows() if (w:=window_for(t))]
        if not options:
            QMessageBox.information(home,"Window sharing","Open the window you want to share first.")
            return
        labels = [f"{i+1}. {w.target.exe} - {w.title[:100]}" for i,w in enumerate(options)]
        choice, ok = QInputDialog.getItem(home, "Share one window",
            f"Match code {code} on {device['name']}. Select a window:", labels, 0, False)
        if not ok:
            stop_sharing()
            return
        selected = options[labels.index(choice)]
        box = QMessageBox(home)
        box.setWindowTitle("Confirm window sharing")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"Share {selected.title[:130]} with {device['name']} (code {code}) for up to five minutes?")
        box.setInformativeText("While this window is in front, its contents including changes will be sent through Cloudflare. Keep sensitive information out of view. Click the red Stop button to end sharing.")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.No)
        accepted = box.exec()==QMessageBox.Yes
        box.deleteLater()
        if not accepted:
            stop_sharing()
            return
        if sharing.status()[0]!=owner or owner[0] not in registered() or window_for(selected.target)!=selected:
            tray.showMessage("Aeris","Request expired or window changed. Request again from your phone.")
            return
        stop_view.setText("Stop sharing - "+code)
        stop_view.adjustSize()
        area = app.primaryScreen().availableGeometry()
        stop_view.move(area.right()-stop_view.width()-18,area.top()+15)
        stop_view.show()
        if not stop_view.isVisible() or not sharing.approve(owner,selected):
            stop_view.hide()

    share_action.triggered.connect(choose_window)

    def refresh_sharing():
        owner, code, active, remaining = sharing.status()
        if owner:
            try:
                check_stop()
            except HTTPException:
                stop_sharing()
                owner = None
        if owner and relay.state[0]!="Connected":
            stop_sharing()
            owner = None
        if not owner:
            stop_view.hide()
            share_action.setText("Window sharing")
        elif active:
            if (not stop_view.isVisible() or stop_view.isMinimized() or
                    not any(screen.availableGeometry().intersects(stop_view.frameGeometry()) for screen in app.screens())):
                stop_sharing()
                return
            sharing.visible(owner)
            share_action.setText("Stop window sharing")
            stop_view.setText(f"Stop sharing - {code} - {remaining}s")
            stop_view.adjustSize()
        else:
            stop_view.hide()
            share_action.setText("Share a window - "+code)
    return refresh_sharing, stop_sharing
