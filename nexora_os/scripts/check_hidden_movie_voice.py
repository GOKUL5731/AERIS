"""Exercise a hidden Qt page, muting only the disposable page under test."""

import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aeris_windows import configure_home_audio

app = QApplication([])
view = QWebEngineView()
profile = QWebEngineProfile(app)
page = QWebEnginePage(profile, view)
view.setPage(page)
configure_home_audio(page)
page.setAudioMuted(True)
done = False
attempts = 0


def inspect(value):
    global done, attempts
    if done:
        return
    attempts += 1
    if value == "ok":
        done = True
        print("Hidden reaction started and stopped", flush=True)
        app.quit()
    elif attempts == 45:
        print("Stopped with state", str(value)[:60], flush=True)
        app.quit()
    else:
        QTimer.singleShot(450, poll)


def poll():
    page.runJavaScript(
        """
    (()=>{
      if(!document.querySelector('.orb-status'))return 'waiting'
      if(!window.stage){
        window.stage='sent'
        const start=AudioBufferSourceNode.prototype.start
        const stop=AudioBufferSourceNode.prototype.stop
        AudioBufferSourceNode.prototype.start=function(...a){
          window.stage='playing '+this.context.state
          return start.apply(this,a)
        }
        AudioBufferSourceNode.prototype.stop=function(...a){
          window.stage='ok'
          return stop.apply(this,a)
        }
        window.dispatchEvent(new CustomEvent('aeris-film',{detail:'The sunlight in that forest looks warm and beautiful. What do you think?'}))
      }else if(window.stage==='playing running'){
        window.dispatchEvent(new CustomEvent('aeris-film',{detail:null}))
      }
      return window.stage
    })()
    """,
        inspect,
    )


page.loadFinished.connect(lambda ok: QTimer.singleShot(2500, poll))
page.load(QUrl("http://127.0.0.1:8000/"))
QTimer.singleShot(34000, app.quit)
app.exec()
view.deleteLater()
app.processEvents()
sys.exit(0 if done else 1)
