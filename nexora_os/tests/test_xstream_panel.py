"""Only synthetic TV buttons. No connection to the physical box."""
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton
from backend.xstream_panel import Remote, home_tv, DISPLAY_BUTTONS, home_display


def test_remote_controls(monkeypatch):
    app = QApplication.instance() or QApplication([])
    out = []
    monkeypatch.setattr(Remote, "send", lambda self, action: out.append(action) or True)
    panel = Remote()
    for text in ("TV channel 105","TV volume 10","back","turn on AC","volume down then delete","open youtube on tv"):
        panel.command.setText(text)
        QTest.keyClick(panel.command,Qt.Key.Key_Return)
    assert out == ["channel 105","volume 10","back","youtube"]
    for tab in range(panel.tabs.count()):
        panel.tabs.setCurrentIndex(tab)
        page = panel.tabs.currentWidget()
        for field in page.findChildren(QLineEdit):
            field.setText("123" if tab==1 else "blue sky")
            before = len(out)
            QTest.keyClick(field,Qt.Key.Key_Return)
            assert len(out) == before+1 and out[-1] == ("channel 123" if tab==1 else "type blue sky")
            field.setText("123" if tab==1 else "blue sky")
        for button in page.findChildren(QPushButton):
            button.click()
    for button in panel.findChildren(QPushButton):
        if not panel.tabs.isAncestorOf(button):
            button.click()
    for key in (Qt.Key.Key_Up,Qt.Key.Key_Right,Qt.Key.Key_Down,Qt.Key.Key_Left,Qt.Key.Key_Return,Qt.Key.Key_Escape,Qt.Key.Key_Space):
        QTest.keyClick(panel,key)
    assert out[-7:] == ["up","right","down","left","ok","back","play pause"]
    display={"display:"+cmd for row in DISPLAY_BUTTONS for _,cmd in row}
    assert display <= set(out) and all(home_display.parse(cmd[8:]) for cmd in display)
    assert set(out) <= {*home_tv.KEYS,*home_tv.APPS,*display,"status","channel 123","type blue sky","channel 105","volume 10"}
    assert set(home_tv.APPS) <= set(out)
    panel.close()
    app.processEvents()
