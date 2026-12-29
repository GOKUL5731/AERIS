"""Use Aeris's actual Qt panel with offline HTML fixtures and fake contact data."""
import os
import sys
import time
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QUrl,Qt
from PySide6.QtWidgets import QApplication,QSplitter,QWidget
from aeris_browser import BrowserPanel,Page
from backend import presence,live_skills

app=QApplication([])
shell=QSplitter()
shell.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
shell.resize(1140,740)
shell.addWidget(QWidget())
panel=BrowserPanel(shell,shell.show)
shell.addWidget(panel)
panel.open_panel()
page=panel.view.page()
# Only inline fixture navigation is enabled in this test.
Page.acceptNavigationRequest=lambda self,url,*_:url.scheme() in ("data","about") or url.host()=="event.example.org"
html="""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; form-action 'none'">
<form><h2>Newsletter</h2><label>Name<input id="other"></label><label>Email<input type=email></label><button>Subscribe</button></form>
<form id="event"><h2>Event registration</h2>
<label>Full name *<input required id="who"></label>
<label>Email address (required)<input id="mail" type="email" required></label>
<label>Attendance mode<select required id="mode"><option value="">Choose</option><option value="f">In person</option><option value="r">Online</option></select></label>
<label>Company<input id="org"></label>
<label>Name<input name="password" type="password"></label>
<label><input type="checkbox" required id="agree">Accept terms</label>
<button>Register</button></form>"""
def wait(done):
    end=time.monotonic()+12
    while not done():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<end,panel.status.text()
def js(code):
    output=[]
    page.runJavaScript(code,lambda result:output.append(result))
    wait(lambda:bool(output))
    return output[0]
def load(body=html):
    panel.loaded=False
    page.setHtml(body,QUrl("https://event.example.org/signup"))
    wait(lambda:panel.loaded)
    js("window.sent=false;document.addEventListener('submit',e=>{window.sent=true;e.preventDefault()})")
with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(max_workers=1) as pool:
    presence.DATA=Path(tmp)
    live_skills.DB=Path(tmp)/"test.db"
    confirmations=[]
    presence.confirm=lambda _,prompt:confirmations.append(prompt) or True
    presence.answer=lambda *_:(_ for _ in ()).throw(AssertionError("Unexpected model request"))
    turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith('/turn'))
    def ask(text,ok=True):
        future=pool.submit(turn,presence.Conversation(text=text,web_ref=getattr(ask,"ref","")))
        wait(future.done)
        result=future.result()
        ask.ref=result.get("web_ref","")
        print(ascii(result["reply"][:125]),flush=True)
        assert result["verified"]==ok and result["private"] and result["silent"],result
        return result["reply"]
    load()
    assert "In person / Online" in ask("Apply for this event")
    assert "Nothing entered" in ask("Name: Alex")
    assert "email address" in ask("Email: broken",False)
    ask("Email: test@example.org")
    assert js("who.value+mail.value")=="" and not confirmations
    assert "1 required" in ask("Online")
    assert len(confirmations)==1 and "event.example.org" in confirmations[0]
    assert js("who.value==='Alex' && mail.value==='test@example.org' && mode.value==='r' && !other.value && !agree.checked && !window.sent")
    print("PASS partial answers, dropdown, one approval, isolated signup, protected consent")
    load()
    ask("Apply for this event")
    js("mode.options[1].textContent='Different session'")
    ask("name: Alex, email: test@example.org, attendance: Online",False)
    assert js("!who.value&&!mail.value&&!window.sent")
    for change in ("mail.name='alternate'", "const clone=mail.form.cloneNode(false);clone.id='another';document.body.append(clone);mail.setAttribute('form','another')"):
        load()
        ask("Apply for this event")
        js(change)
        assert "form changed" in ask("name: Alex, email: test@example.org, attendance: Online",False)
        assert js("!who.value&&!mail.value&&!window.sent")
    print("PASS changed field name and form owner")
    load()
    ask("Apply for this event")
    js("mail.oninput=()=>setTimeout(()=>mail.value='',70)")
    ask("name: Alex, email: test@example.org, attendance: Online",False)
    assert js("!mail.value&&!window.sent")
    load(html+html)
    assert "More than one" in ask("Apply for this event",False)
    load()
    ask("Apply for this event")
    ask("name: Alex")
    ask("cancel")
    assert js("!who.value&&!window.sent")
    assert all(b"test@example.org" not in path.read_bytes() for path in Path(tmp).rglob("*") if path.is_file())
    print("PASS changed options, delayed reset, ambiguous forms, cancellation, no logged contact values")
panel.hide_panel()
shell.close()
