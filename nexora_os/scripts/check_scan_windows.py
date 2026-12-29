"""Use a private loopback page, hidden Qt view and simulated Save As selection."""
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import os,sys,tempfile,threading
from unittest.mock import patch
os.environ["QT_QPA_PLATFORM"]="offscreen"
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtWidgets import QApplication,QFileDialog
from PySide6.QtWebEngineWidgets import QWebEngineView

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from backend.scan_download import attach

app=QApplication([])
with tempfile.TemporaryDirectory() as folder:
    dest=Path(folder)/"document.txt"
    handler=partial(SimpleHTTPRequestHandler,directory=str(root/"frontend/dist/assets/scan"))
    with ThreadingHTTPServer(("127.0.0.1",0),handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        origin="http://127.0.0.1:"+str(http.server_port)
        view=QWebEngineView()
        attach(view,origin)
        def loaded(ok):
            if not ok:
                app.exit(1)
                return
            view.page().runJavaScript("""
                const a=document.createElement('a')
                a.href=URL.createObjectURL(new Blob(['Aeris scan test'],{type:'text/plain'}))
                a.download='Aeris-document.txt'
                document.body.append(a)
                a.click()
            """)
        view.loadFinished.connect(loaded)
        timer=QTimer()
        timer.timeout.connect(lambda:app.quit() if dest.is_file() else None)
        timer.start(100)
        QTimer.singleShot(10000,lambda:app.exit(2))
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(dest),"")) as picker:
            view.setUrl(QUrl(origin+"/"))
            rc=app.exec()
            assert rc==0 and picker.call_count==1 and dest.read_bytes()==b"Aeris scan test", (rc,picker.call_count)
            print("PASS embedded Windows download and disk readback")
        http.shutdown()
