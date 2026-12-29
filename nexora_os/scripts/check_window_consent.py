"""Run real sharing controls offscreen without consulting personal windows or sending pixels."""
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QInputDialog,QMenu,QMessageBox,QPushButton,QWidget
from backend import window_share as view, window_share_ui,live_apps,presence
import aeris_devices

app=QApplication([])
home=QWidget()
menu=QMenu()
relay=SimpleNamespace(state=("Connected","",0))
target=SimpleNamespace(exe="fixture")
chosen=view.Window(target,1,"Synthetic worksheet")
owner="test"
session=view.Session()
def begin():
    assert session.request(owner,dict(action="start",id="a"*32),lambda:None)["state"]=="waiting"

with patch.object(view,"sharing",session), patch.object(view,"window_for",lambda t:chosen), \
     patch.object(aeris_devices,"registered",lambda:{owner:{"name":"Test phone"}}), \
     patch.object(live_apps,"windows",lambda:[target]), patch.object(presence,"check_stop",lambda:None):
    refresh,stop=window_share_ui.install(app,home,menu,None,relay)
    action=menu.actions()[0]
    begin()
    refresh()
    assert session.code in action.text()
    states=[]
    def respond():
        dialog=app.activeModalWidget()
        if isinstance(dialog,QInputDialog):
            states.append("selection")
            dialog.accept()
        elif isinstance(dialog,QMessageBox):
            states.append("confirmation")
            if (dialog.defaultButton()!=dialog.button(QMessageBox.No) or session.code not in dialog.text()
                or "Synthetic worksheet" not in dialog.text()):
                states.append("invalid")
                dialog.reject()
            else:
                dialog.button(answer).click()
    timer=QTimer()
    timer.timeout.connect(respond)
    timer.start(40)
    for answer in (QMessageBox.No,QMessageBox.Yes):
        action.trigger()
        refresh()
        if answer==QMessageBox.No:
            assert session.status()[0] is None
            begin()
            refresh()
        else:
            assert session.status()[2]==chosen
            red=next(w for w in app.topLevelWidgets() if isinstance(w,QPushButton) and w.isVisible())
            assert "Stop sharing" in red.text() and session.code in red.text()
            red.click()
            assert not red.isVisible() and session.status()[0] is None
    assert states==["selection","confirmation"]*2,states
    print("PASS Windows selector, code, default decline, consent, visible timer and Stop")
