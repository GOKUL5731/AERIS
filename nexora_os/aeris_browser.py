"""The browser occupies a separate pane, with its own temporary Chromium profile."""
import json
import queue
import time
from pathlib import Path
from urllib.parse import quote_plus
from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QLabel
from PySide6.QtWebEngineCore import (QWebEnginePage,QWebEngineProfile,QWebEngineSettings,
                                     QWebEngineUrlRequestInterceptor,QWebEngineScript)
from PySide6.QtWebEngineWidgets import QWebEngineView
from backend import embedded_browser as agent


class Filter(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url=info.requestUrl()
        if url.scheme() not in ("data","blob","about") and not agent.public_address(url.toString()):
            info.block(True)


class Page(QWebEnginePage):
    def acceptNavigationRequest(self,url,kind,main):
        return agent.public_address(url.toString()) or url.toString()=="about:blank"

    def createWindow(self, kind):
        return None

    def chooseFiles(self,*args):
        return []

    def javaScriptConfirm(self,*args):
        return False

    def javaScriptAlert(self,*args):
        pass


DISCOVER=r"""(()=>JSON.stringify(Array.from(document.querySelectorAll('a[href] h3'))
 .filter(h=>h.getClientRects().length&&h.innerText.trim())
 .slice(0,15).map(h=>[h.innerText.trim().slice(0,150),h.closest('a').href])))()"""

SNAPSHOT=r"""(()=>{
 const clean=s=>s.replace(/\s+/g,' ').trim()
 const links=[],seen=new Set()
 for(const a of document.links){
   if(links.length>=40)break
   const name=clean(a.innerText||a.getAttribute('aria-label')||'').slice(0,120)
   if(!name||!a.getClientRects().length||a.protocol!=='https:'||seen.has(a.href))continue
   seen.add(a.href);links.push([name,a.href])
 }
 const main=document.querySelector('main,article,[role=main]')||document.body
 return JSON.stringify({title:clean(document.title).slice(0,150),text:main.innerText.trim().slice(0,LIMIT),links})
})()"""
ARTICLE=SNAPSHOT.replace("links.length>=40","links.length>=180").replace("LIMIT",str(agent.PAGE_LIMIT+1)).replace("const links=",r"""
 if([...document.querySelectorAll('input[type=password],input[autocomplete="one-time-code"],input[autocomplete="current-password"]')]
    .some(el=>el.getClientRects().length && getComputedStyle(el).visibility!=='hidden'))
   return JSON.stringify({restricted:true,text:"",links:[]})
 const links=""")
SNAPSHOT=SNAPSHOT.replace("LIMIT","5800")


CONTROL=(Path(__file__).parent/"backend/browser_controls.js").read_text("utf-8-sig")


class BrowserPanel(QWidget):
    def __init__(self,window,show_window):
        super().__init__()
        self.shell=window
        self.reveal=show_window
        self.active=None
        self.loaded=False
        self.links=[]
        self.generation=0
        self.setMinimumWidth(320)
        self.setStyleSheet("""BrowserPanel{background:#110f0e} QPushButton,QLineEdit,QLabel{
            color:#f7e7db;font:14px 'Segoe UI';padding:7px;border:none}
            QPushButton:hover{background:#473126;border-radius:8px}
            QLineEdit{background:#251d19;border:1px solid #503527;border-radius:9px}
            QLabel{font-size:12px;color:#ffb079}""")
        layout=QVBoxLayout(self)
        layout.setContentsMargins(6,6,6,2)
        bar=QHBoxLayout()
        bar.setSpacing(2)
        layout.addLayout(bar)
        self.view=QWebEngineView(self)
        self.profile=QWebEngineProfile(window)
        self.guard=Filter(self.profile)
        self.profile.setUrlRequestInterceptor(self.guard)
        self.profile.downloadRequested.connect(lambda item:item.cancel())
        page=Page(self.profile,self.view)
        self.view.setPage(page)
        page.setBackgroundColor(QColor("#15120f"))
        page.permissionRequested.connect(lambda request:request.deny())
        for name in ("JavascriptCanOpenWindows","JavascriptCanAccessClipboard","LocalContentCanAccessFileUrls",
                     "LocalContentCanAccessRemoteUrls","FullScreenSupportEnabled","DnsPrefetchEnabled"):
            page.settings().setAttribute(getattr(QWebEngineSettings.WebAttribute,name),False)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.view.loadStarted.connect(self.started)
        self.view.loadProgress.connect(self.progress_changed)
        page.loadingChanged.connect(self.loading_changed)
        self.location=QLineEdit()
        self.location.setPlaceholderText("Search or enter an HTTPS address")
        self.location.setClearButtonEnabled(True)
        self.view.urlChanged.connect(lambda url:self.location.setText(url.toString()))
        self.location.returnPressed.connect(self.go)
        def tool(label,title,action):
            button=QPushButton(label)
            button.setToolTip(title)
            button.setAccessibleName(title)
            button.clicked.connect(action)
            bar.addWidget(button)
        tool("←","Back",self.view.back)
        tool("→","Forward",self.view.forward)
        tool("↻","Reload",self.view.reload)
        bar.addWidget(self.location,1)
        tool("Go","Open address",self.go)
        tool("×","Hide browser",self.hide_panel)
        self.welcome=QLabel("Browse with Aeris\n\nEnter a public HTTPS address above, or ask in chat\n\nResearch solar energy in Aeris browser\nOpen https://example.com and read it\nList links on this page\nFind pricing on this page\n\nCompare two or three pages\nCompare https://example.com and https://www.iana.org/help/example-domains in Aeris browser\n\nAdd “and save a report on my desktop” to keep a copy.")
        self.welcome.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.welcome.setWordWrap(True)
        self.welcome.setAlignment(Qt.AlignCenter)
        self.welcome.setStyleSheet("color:#dec7b8;font:16px 'Segoe UI';padding:18px;background:#151210")
        layout.addWidget(self.welcome,1)
        layout.addWidget(self.view,1)
        self.view.hide()
        self.status=QLabel("Aeris browser  /  Private session")
        self.status.setMinimumWidth(0)
        layout.addWidget(self.status)
        self.hide()
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(60)
        agent.available.set()

    def open_panel(self):
        if self.isHidden():
            self.show()
            width=self.shell.width()
            self.shell.setSizes([max(330,int(width*.4)),int(width*.6)])
        if not self.shell.isVisible() or self.shell.isMinimized():
            self.reveal()
        if not self.view.url().host():
            self.location.setFocus()
            self.status.setText("Enter an address above or ask Aeris to search.")

    def hide_panel(self):
        self.view.stop()
        self.complete(False,"Browser hidden.")
        self.hide()

    def go(self):
        text=self.location.text().strip()
        if not text:
            return
        self.complete(False,"The address changed during this step.")
        self.navigate(agent.address(text))

    def navigate(self,url):
        if not agent.public_address(url):
            self.status.setText("Use a public HTTPS address.")
            self.complete(False,self.status.text())
            return
        if self.view.page().isLoading():
            self.complete(False,"Wait for the current page to finish loading.")
            return
        self.loaded=False
        self.view.load(QUrl(url))

    def started(self):
        self.welcome.hide()
        self.view.show()
        self.generation+=1
        self.loaded=False
        self.links=[]
        self.status.setText("Loading…")

    def progress_changed(self,percent):
        if self.active and self.active.verb=="visit" and not self.active.cancelled:
            self.active.progress=max(self.active.progress,percent)

    def loading_changed(self,info):
        status=info.status()
        if status==info.LoadStatus.LoadStartedStatus:
            return
        domain=info.ErrorDomain
        retryable=(status==info.LoadStatus.LoadFailedStatus and
                   info.errorDomain() in (domain.ConnectionErrorDomain,domain.DnsErrorDomain)
                   and self.active and self.active.verb=="visit"
                   and info.url()==QUrl(self.active.value))
        self.finished(status==info.LoadStatus.LoadSucceededStatus,retryable)

    def finished(self,ok,retryable=False):
        if self.view.page().isLoading():
            return
        host=self.view.url().host()
        self.loaded=bool(ok and host)
        self.status.setText(("Private session  /  "+host) if self.loaded else "Could not load page")
        if self.active and self.active.verb in ("visit","capture","discover","search","link","back","forward","reload","result_visit","hint_visit"):
            if not self.loaded:
                message="Could not load that page. Check the address and connection."
                self.complete(False,agent.ConnectionFailure(message) if retryable else message)
            elif self.active.verb in ("result_visit","hint_visit"):
                expected=QUrl(json.loads(self.active.value)[2 if self.active.verb=="result_visit" else 1])
                if not self.active.navigating or self.view.url()!=expected:
                    self.complete(False,"The result redirected. I couldn't verify the requested page.")
                else:
                    self.active.loaded_page=(self.generation,self.view.url().toString())
                    self.complete(True,"Opened "+(self.view.title() or host)[:140]+" ("+host+").")
            elif self.active.verb=="capture":
                self.capture(self.active,self.generation,time.monotonic()+3)
            elif self.active.verb=="discover":
                job,revision=self.active,self.generation
                def found(raw):
                    if job is not self.active or job.cancelled:
                        return
                    if self.generation!=revision or not raw or self.view.url().host()!="www.google.com":
                        self.complete(False,"No search results available.")
                        return
                    self.complete(True,json.loads(raw))
                self.view.page().runJavaScript(DISCOVER,QWebEngineScript.ApplicationWorld,found)
            else:
                self.complete(True,"Loaded "+(self.view.title() or host)[:140]+" ("+host+").")

    def capture(self,job,revision,deadline):
        """Wait for delayed article content without navigating or resubmitting."""
        if job is not self.active or job.cancelled:
            return
        if self.generation!=revision:
            self.complete(False,"The page changed while reading it.")
            return
        def check(raw):
            if job is not self.active or job.cancelled:
                return
            data=json.loads(raw) if raw else {}
            if data and not data.get("restricted") and len(data["text"])<50 and time.monotonic()<deadline:
                QTimer.singleShot(250,lambda:self.capture(job,revision,deadline))
                return
            self.inspect(job,revision,raw)
        self.view.page().runJavaScript(ARTICLE,QWebEngineScript.ApplicationWorld,check)

    def complete(self,ok,message):
        job=self.active
        self.active=None
        if job:
            job.finish(ok,message)

    def poll(self):
        if self.active:
            if self.active.cancelled:
                self.active=None
                self.view.stop()
            return
        try:
            job=agent.requests.get_nowait()
        except queue.Empty:
            return
        if job.cancelled:
            return
        self.active=job
        try:
            self.dispatch(job)
        except Exception:
            self.complete(False,"The browser could not complete that step.")

    def dispatch(self,job):
        verb,value=job.verb,job.value
        if verb in ("suggestField","resolveHint","hint_visit"):
            if (self.isHidden() or not self.isVisible() or not self.window().isActiveWindow()
                    or self.window().isMinimized() or not self.loaded or self.view.page().isLoading()):
                self.complete(False,"No active page.")
                return
            self.control(job,"resolveHint" if verb=="hint_visit" else verb,time.monotonic()+1)
            return
        if verb=="close":
            self.complete(True,"Browser hidden.")
            self.hide_panel()
            return
        if verb in ("page_evidence","result_visit"):
            if self.isHidden() or not self.loaded or self.view.page().isLoading():
                self.complete(False,"I need a loaded page in the Aeris browser. I didn't inspect other windows.")
                return
            generation=self.generation
            url=self.view.url().toString()
            if job.expected_page and job.expected_page!=(generation,url):
                self.complete(False,"The page changed before I could read it.")
                return
            from backend.page_actions import SCRIPT,results
            if verb=="result_visit":
                expected,original,destination,listing,index=json.loads(value)
                if generation!=expected or original!=url:
                    self.complete(False,"The results changed. Nothing opened.")
                    return
                value="results"
            def receive(raw):
                if job is not self.active or job.cancelled:
                    return
                if not raw or self.generation!=generation or url!=self.view.url().toString() or self.isHidden() or not self.loaded or self.view.page().isLoading():
                    self.complete(False,"The page changed. I couldn't verify its contents.")
                    return
                try:
                    rows=json.loads(raw)
                    if verb=="result_visit":
                        from backend.site_navigation import direct
                        current=results(rows)
                        if (current!=list(map(tuple,listing)) or not 0<=index<len(current)
                                or current[index][1]!=destination or not direct(destination)):
                            self.complete(False,"The result list changed. Nothing opened.")
                            return
                        job.navigating=True
                        self.navigate(destination)
                        return
                    self.complete(True,(generation,rows,url))
                except (TypeError,ValueError,IndexError):
                    self.complete(False,"I couldn't verify the page data.")
            self.view.page().runJavaScript("("+SCRIPT+")("+json.dumps(value)+")",QWebEngineScript.ApplicationWorld,receive)
            return
        if verb in ("fill","markField","markButton","prepareField","focusField","press","prepare") and self.isHidden():
            self.complete(False,"Open the page in the Aeris browser first. I didn't change any controls.")
            return
        self.open_panel()
        if verb=="gmail_send":
            self.gmail(job,"prepare",self.generation,time.monotonic()+12)
        elif verb=="open":
            self.complete(True,"Browser open beside chat. Enter an address or ask me to search in the browser.")
        elif verb in ("visit","search","capture","discover"):
            self.navigate(agent.address(value) if verb in ("visit","capture") else "https://www.google.com/search?q="+quote_plus(value))
        elif verb in ("back","forward","reload"):
            history=self.view.history()
            if ((verb=="back" and not history.canGoBack()) or (verb=="forward" and not history.canGoForward())
                    or not self.view.url().host()):
                self.complete(False,"There is no page for that navigation.")
                return
            getattr(self.view,verb)()
        elif not self.loaded or self.view.page().isLoading():
            self.complete(False,"Open a page and let it finish loading first.")
        elif verb=="dated_trains":
            self.control(job,verb,time.monotonic()+12)
        elif verb in ("controls","fill","prepare","press","survey","populate","timetable","markButton","markField","prepareField","focusField"):
            self.control(job,verb,time.monotonic()+4)
        elif verb=="find":
            def matched(result):
                found=result.numberOfMatches() if hasattr(result,"numberOfMatches") else bool(result)
                if self.active is job:
                    self.complete(bool(found),"Highlighted the match." if found else "No matching text found.")
            self.view.findText(value,QWebEnginePage.FindFlag(0),matched)
        else:
            revision=self.generation
            self.view.page().runJavaScript(ARTICLE if verb=="snapshot" else SNAPSHOT,QWebEngineScript.ApplicationWorld,
                lambda raw:self.inspect(job,revision,raw))

    def gmail(self, job, stage, generation, deadline):
        if self.active is not job or job.cancelled:
            return
        if generation!=self.generation or time.monotonic()>deadline:
            self.complete(False,"Gmail did not confirm sending. Check Sent before trying again.")
            return
        if self.view.url().host()!="mail.google.com":
            self.complete(False,"Sign in to Gmail and open a blank compose window. Nothing sent.")
            return
        script=Path(__file__).with_name("backend").joinpath("gmail_compose.js").read_text(encoding="utf-8")
        def done(result):
            if self.active is not job or job.cancelled:
                return
            if stage=="receipt" and result=="sent":
                self.complete(True,"Gmail confirmed sending.")
                return
            following={"prepared":"verify","clicked":"receipt","wait":"receipt"}.get(result)
            if following is None:
                self.complete(False,"Check Sent before retrying." if stage=="receipt" else
                              "I couldn't verify a single blank Gmail composer and the exact recipient and text. Nothing sent automatically.")
                return
            QTimer.singleShot(450,lambda:self.gmail(job,following,generation,deadline))
        self.view.page().runJavaScript("("+script+")("+job.value+","+json.dumps(stage)+")",
                                      QWebEngineScript.ApplicationWorld,done)

    def control(self,job,action,deadline):
        if job is not self.active or job.cancelled:
            return
        args=json.loads(job.value) if job.value else []
        def retry():
            if time.monotonic()<deadline:
                QTimer.singleShot(220,lambda:self.control(job,"verify",deadline))
            else:
                self.complete(False,"I clicked once but could not verify the result. Check the browser before trying again.")
        if action=="verify" and not self.loaded:
            retry()
            return
        def result(pair):
            if job is not self.active or job.cancelled:
                return
            pair=json.loads(pair) if pair else None
            if not pair or not isinstance(pair,list):
                self.complete(False,"The browser page changed during the action. Check it before retrying.")
            elif job.verb=="hint_visit":
                if (not pair[0] or not isinstance(pair[1],dict) or pair[1].get("destination")!=args[1]
                        or self.isHidden() or not self.window().isActiveWindow() or self.view.page().isLoading()):
                    self.complete(False,"The link changed. Nothing opened.")
                    return
                # Only a navigation started here can satisfy this job.
                job.navigating=True
                self.navigate(args[1])
            elif action=="dated_trains" and pair[1]=="pending":
                if time.monotonic()<deadline:
                    QTimer.singleShot(300,lambda:self.control(job,action,deadline))
                elif len(pair)==3:
                    self.complete(True,pair[2])
                else:
                    self.complete(False,"The dated train list didn't finish loading.")
            elif action=="populate" and pair[0]:
                QTimer.singleShot(450,lambda:self.control(job,"verifyForm",deadline))
            elif action=="press" and pair[0]:
                if args[1]:
                    retry()
                else:
                    self.complete(False,"I sent one click. I couldn't verify its effect and didn't repeat it.")
            elif action=="verify" and not pair[0]:
                retry()
            elif action=="fill" and pair[0]:
                QTimer.singleShot(350,lambda:self.control(job,"verifyField",deadline))
            else:
                self.complete(bool(pair[0]),pair[1])
        js="JSON.stringify(("+CONTROL+")("+json.dumps(action)+","+json.dumps(args)+"))"
        self.view.page().runJavaScript(js,QWebEngineScript.ApplicationWorld,result)

    def inspect(self,job,revision,raw):
        if self.active is not job or job.cancelled:
            return
        if self.generation!=revision or not raw:
            self.complete(False,"The page changed. Try again.")
            return
        data=json.loads(raw)
        if data.get("restricted"):
            self.complete(False,"This page shows a sign-in form. Please handle sign-in in the browser. No page text was captured.")
            return
        links=[(label,url) for label,url in data["links"] if agent.public_address(url)]
        title=self.view.url().host()+" / "+data["title"]
        if job.verb in ("capture","snapshot"):
            job.article_links=tuple(links)
            self.complete(True,(self.view.url().toString(),data["title"],data["text"]))
        elif job.verb=="read":
            self.complete(bool(data["text"]),title+"\n"+(data["text"] or "No readable page text."))
        elif job.verb=="links":
            self.links=links
            self.complete(bool(links),title+"\n"+("\n".join(f"{i}. {name}" for i,(name,_) in enumerate(links,1))
                          or "No visible HTTPS links."))
        elif job.verb=="link":
            value=job.value.casefold()
            if value.isascii() and value.isdigit() and len(value)<4:
                i=int(value)-1
                matches=[self.links[i]] if 0<=i<len(self.links) and self.links[i] in links else []
            else:
                matches=[pair for pair in links if pair[0].casefold()==value]
                if not matches:
                    matches=[pair for pair in links if value in pair[0].casefold()]
            if len(matches)==1:
                self.navigate(matches[0][1])
            else:
                self.complete(False,"Choose a unique link. Say List links on this page, then Open link number 1.")
