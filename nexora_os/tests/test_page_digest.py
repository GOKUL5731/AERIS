from contextlib import closing
import sqlite3
import pytest
from backend import presence,live_skills,page_digest as digest,embedded_browser as browser,site_navigation as sites,desktop_research,research_office

URL="https://northwind.edu/article"
TEXT="""Click here to learn more about the following pages on this website.
Northwind researchers tested solar panels using three different materials.
The team recorded daily output over a period of twelve months.
Northwind researchers tested solar panels using three different materials.
The highest output came from panels with a new protective coating."""

@pytest.fixture
def local(monkeypatch,tmp_path):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"notes.db")
    monkeypatch.setattr(desktop_research,"target_dir",lambda:tmp_path)
    monkeypatch.setattr(browser.available,"is_set",lambda:True)
    monkeypatch.setattr(sites,"_cache",{})
    monkeypatch.setattr(sites,"search",lambda q:["https://northwind.edu/","https://northwind.org/"])
    monkeypatch.setattr(sites,"product_page",lambda url:(url,"<title>Northwind</title>"))
    calls=[]
    def visit(job):
        assert job.verb in ("capture","snapshot")
        calls.append(job.value)
        job.finish(True,(job.value or URL,"Northwind panels",TEXT))
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    turn=presence.routes().routes[0].endpoint
    def send(text,**kwargs):
        return turn(presence.Conversation(text=text,**kwargs))
    return send,calls

@pytest.mark.parametrize("fmt",["docx","pptx"])
def test_office_output(local,tmp_path,fmt):
    send,calls=local
    result=send(f"Open {URL} then summarize it then save it as a {fmt}")
    assert result["verified"] and calls==[URL]
    report=browser.saved_report(result["browser_ref"])
    assert "Click here" not in report.summary and report.summary.count("Northwind researchers")==1
    assert all(line in TEXT for line in report.summary.splitlines() if line)
    file,=tmp_path.glob("*."+fmt)
    assert research_office.verified(file.read_bytes(),fmt,report)
    again=send("Recheck these sources",browser_ref=result["browser_ref"])
    assert again["verified"] and "All saved passages" in again["reply"]

def test_choice_to_note(local):
    send,calls=local
    first=send("Open Northwind website, summarize it, and save it to my notes")
    assert len(first["choices"])==2 and not calls
    result=send("second one",choice=first["choice"])
    assert result["verified"] and calls==["https://northwind.org/"]
    with closing(sqlite3.connect(live_skills.DB)) as db:
        note,=db.execute("select body from items where kind='note'").fetchall()
    assert "https://northwind.org/" in note[0] and "solar panels" in note[0]

@pytest.mark.parametrize("bad",["https://northwind.edu/login","https://northwind.edu/?token=123","https://127.0.0.1/","http://northwind.edu/"])
def test_invalid_address(local,bad):
    send,calls=local
    result=send("Summarize "+bad+" and save it as a note")
    assert not result["verified"] and not calls and not live_skills.DB.exists()

@pytest.mark.parametrize("url,text",[(URL,"Too little text"),("https://other.org/",TEXT),(URL+"?token=123",TEXT)])
def test_no_output_on_failed_capture(local,monkeypatch,url,text):
    send,_=local
    monkeypatch.setattr(browser.requests,"put_nowait",lambda job:job.finish(True,(url,"Sample",text)))
    result=send("Summarize "+URL+" and save to my notes")
    assert not result["verified"] and not live_skills.DB.exists()

def test_current_page(local):
    send,calls=local
    result=send("Summarize this page and save to notes")
    assert result["verified"] and calls==[""]
    assert digest.parse("Summarize this web page") is None

def test_long_capture_is_transient_and_searchable(local,monkeypatch):
    send,_=local
    raw=TEXT+"\n"+"Archive section\n"*600+"Calibration number 84271\n"+"Other sections\n"*8000+"beyondlimit"
    monkeypatch.setattr(browser.requests,"put_nowait",lambda job:job.finish(True,(URL,"Article",raw)))
    first=send("Summarize "+URL+" and save to notes")
    key=first["browser_ref"]
    assert "120,000" in first["reply"] and "84271" not in first["reply"]
    assert len(browser.saved_report(key).pages[0])==browser.PAGE_LIMIT
    assert "84271" not in live_skills.notebook(live_skills.Step("list notes"))
    def answer(body,*,control_plan):
        assert "84271" in body.document and "84271" not in body.text
        assert not body.history and len(body.document)<=6000
        return '{"findings":[{"source":1,"quote":"Calibration number 84271","explanation":"The calibration number was 84271."}]}'
    monkeypatch.setattr(presence,"answer",answer)
    assert "84271" in send("What does it say about calibration?",browser_ref=key)["reply"]
    exact=send("Show the passage about calibration",browser_ref=key)
    assert exact["verified"] and URL in exact["reply"] and "84271" in exact["reply"]
    assert not send("Quote the passage about beyondlimit",browser_ref=key)["verified"]
    browser.discard(key)
    assert "expired" in send("Show the passage about calibration",browser_ref=key)["reply"]

def test_compare_matching_sections_then_ask_other_question(monkeypatch):
    urls=["https://one.org/","https://two.org/"]
    def load(action,url):
        assert action=="capture"
        return True,(url,"Page","Other introductory material. "*320+"Warranty for "+url+" lasts two years.\n"
                     +"Specifications. "*240+"Shipping available from "+url)
    def answer(body):
        assert "Warranty" in body.document
        assert "Shipping" not in body.document
        return "Two warranties [1] [2]."
    monkeypatch.setattr(presence,"answer",answer)
    ok,report=browser.compare_pages(urls,False,load,lambda:None,lambda *_:None,"warranty")
    assert ok and len(report.pages)==2 and "Shipping" not in report
    key=browser.remember(report)
    def follow(body,*,control_plan):
        assert body.document.count("Shipping")==2 and len(body.document)<=6000
        return '{"findings":[{"source":1,"quote":"Shipping available from","explanation":"Shipping is available."},{"source":2,"quote":"Shipping available from","explanation":"This also offers shipping."}]}'
    ok,result=browser.follow(key,"Which sources mention shipping?",presence.Conversation(text="Question"),follow,lambda:None)
    assert ok and all(u in result for u in urls)
    browser.discard(key)


@pytest.mark.parametrize("source,quote",[(1,"An invented passage about the team"),(2,"Northwind researchers tested solar panels")])
def test_unsupported_quote_never_presented(local,monkeypatch,source,quote):
    import json
    send,_=local
    key=send("Summarize "+URL)["browser_ref"]
    def invalid(body,*,control_plan):
        return json.dumps({"findings":[dict(source=source,quote=quote,explanation="Unsupported inference")]})
    monkeypatch.setattr(presence,"answer",invalid)
    result=send("What does the article say about researchers?",browser_ref=key)
    assert not result["verified"] and "Unsupported inference" not in result["reply"]
    browser.discard(key)

def test_named_question_through_choice(local,monkeypatch):
    send,calls=local
    def answer(body,control_plan):
        assert "how long" in body.text and "twelve months" in body.document
        return '{"findings":[{"source":1,"quote":"over a period of twelve months","explanation":"It took a year."}]}'
    monkeypatch.setattr(presence,"answer",answer)
    first=send("Open Northwind website and tell me how long the team recorded output and save it to notes")
    assert first["choices"] and not calls
    result=send("second one",choice=first["choice"])
    assert result["verified"] and calls==["https://northwind.org/"]
    assert "It took a year." in result["reply"]
    notes=live_skills.notebook(live_skills.Step("list notes"))
    assert "twelve months" in notes and "It took a year" not in notes

def test_question_missing_no_save(local):
    send,calls=local
    result=send(f"Open {URL} and tell me about penguins and save it to notes")
    assert not result["verified"] and calls==[URL] and not live_skills.DB.exists()

def test_heading_with_answer_and_model_unavailable(local,monkeypatch):
    from fastapi import HTTPException
    send,_=local
    def offline(*a,**k):
        raise HTTPException(503)
    monkeypatch.setattr(presence,"answer",offline)
    monkeypatch.setattr(browser.requests,"put_nowait",lambda job:job.finish(True,(URL,"Example","Tuition fees:\nAnnual cost is 25000 rupees.")))
    result=send(f"Open {URL} and tell me about tuition fees")
    assert result["verified"] and "25000" in result["reply"]

def test_linked_source_fallback(local,monkeypatch):
    from backend import linked_articles
    send,_=local
    calls=[]
    def visit(job):
        job.article_links=tuple(("Tuition fees",u) for u in [
            "https://other.edu/tuition","https://northwind.edu/fees?token=abc",
            URL+"/login","https://northwind.edu/logout","https://northwind.edu/fees%20x",
            URL+"/fees/bad",URL+"/fees/gate",URL+"/fees#details",URL+"/fees#more",URL+"/fourth"])
        job.finish(True,(URL,"Northwind","Tuition fees\nNews and contact information for students."))
    def get(url):
        calls.append(url)
        if url.endswith("bad"):
            raise ValueError("Redirected")
        if url.endswith("gate"):
            return '<input type="password">Tuition fees are private.'
        return "<title>Costs</title><main>Tuition fees are 48000 rupees for this academic year.</main>"
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    monkeypatch.setattr(linked_articles,"linked_html",get)
    monkeypatch.setattr(presence,"answer",lambda *a,**k:'{"findings":[]}')
    result=send(f"Open {URL} and show me tuition fees and save it to notes")
    assert result["verified"] and calls==[URL+"/fees/bad",URL+"/fees/gate",URL+"/fees"]
    notes=live_skills.notebook(live_skills.Step("list notes"))
    assert URL+"/fees" in notes and "48000" in notes and "private" not in notes
    assert "linked public HTML" in result["reply"]

def test_linked_cancel_and_limit(monkeypatch):
    from backend import linked_articles as links
    calls=[]
    def read(url):
        calls.append(url)
        raise OSError()
    monkeypatch.setattr(links,"linked_html",read)
    page=(URL,"Northwind","",tuple(("housing",URL+f"/housing/{i}") for i in range(9)))
    def cancel():
        raise RuntimeError("Stopped")
    with pytest.raises(RuntimeError):
        links.resolve(page,"housing",cancel,lambda *_:None)
    assert not calls
    assert links.resolve(page,"housing",lambda:None,lambda *_:None) is None
    assert len(calls)==3

def test_redirect_no_second_request(monkeypatch):
    from backend.knowledge import public_fetch as fetch
    calls=[]
    class Redirect:
        status=302
        def __init__(self,*args): pass
        def request(self,method,target,headers):
            calls.append(target)
            assert "Cookie" not in headers
        def getresponse(self):return self
        def close(self):pass
    monkeypatch.setattr(fetch,"PinnedHTTPS",Redirect)
    monkeypatch.setattr(fetch,"public_target",lambda url:(digest.urlsplit(url),"192.0.2.1"))
    with pytest.raises(ValueError,match="redirected"):
        fetch.linked_html(URL)
    assert calls==["/article"]
