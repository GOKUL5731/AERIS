"""No external delivery. Every mail transport and model call is replaced."""
import json
import pytest
from backend import gmail_draft as mail,presence


@pytest.fixture()
def chat(tmp_path,monkeypatch):
    sent=[]
    opened=[]
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(mail,"_pending",{})
    monkeypatch.setattr(mail,"open_gmail",lambda stop,url=mail.COMPOSE:opened.append(url) or True)
    monkeypatch.setattr(mail,"send",lambda draft,stop:sent.append(draft))
    def answer(body,**kwargs):
        assert "control_plan" in kwargs
        data=json.loads(body.text)
        return json.dumps({"subject":"Meeting","body":"See you on Monday." if not data["body"] else "Please join us on Tuesday."})
    monkeypatch.setattr(presence,"answer",answer)
    def turn(text,ref="",remote=False,**kw):
        handler=next(r.endpoint for r in presence.routes(remote=remote,registered=remote).routes if r.path.endswith("/turn"))
        return handler(presence.Conversation(text=text,mail_ref=ref,**kw))
    return turn,sent,opened


def test_continuous_mail(chat):
    turn,sent,opened=chat
    def voice(text,ref=""):
        return turn(text,ref,conversation_only=True,wake_detected=not ref)
    first=voice("open gmail and write mail to friend@example.org asking about a meeting")
    assert opened==[mail.COMPOSE] and first["private"] and "Monday" in first["reply"]
    assert "friend@" not in first["spoken_summary"]
    second=voice("make it polite and change the day to Tuesday",first["mail_ref"])
    assert "Tuesday" in second["reply"] and not sent
    assert not voice("ok send it",first["mail_ref"])["verified"]
    third=voice("change the subject to Team meeting",second["mail_ref"])
    review=voice("yes",third["mail_ref"])
    assert not sent and "Team meeting" in review["reply"]
    assert voice("OK, send it.",review["mail_ref"])["verified"]
    assert len(sent)==1 and sent[0].subject=="Team meeting" and sent[0].to=="friend@example.org"
    assert not voice("send it",review["mail_ref"])["verified"] and len(sent)==1


def test_draft_changes(chat):
    turn,sent,opened=chat
    res=turn("write an email")
    for text in ("to a@example.org","subject: Weekly update","body: We are meeting today.","replace today with tomorrow","change recipient to b@example.org"):
        res=turn(text,res["mail_ref"])
    assert "b@example.org" in res["reply"] and "tomorrow" in res["reply"] and not sent
    turn("cancel draft",res["mail_ref"])
    assert not turn("ok send it",res["mail_ref"])["verified"] and not sent


def test_remote_and_unaddressed(chat):
    turn,sent,opened=chat
    for options in ({"remote":True},{"conversation_only":True}):
        turn("open gmail and write mail",**options)
    assert not opened and not sent


def test_ambiguous_result_is_never_retried(chat,monkeypatch):
    turn,sent,opened=chat
    res=turn("compose email to user@example.org about the meeting")
    monkeypatch.setattr(mail,"send",lambda d,s:sent.append(d) or "Check Sent")
    for _ in range(2):
        assert not turn("send it",res["mail_ref"])["verified"]
    assert len(sent)==1


def test_mail_dom_without_network():
    from pathlib import Path
    from playwright.sync_api import sync_playwright
    js=(Path(mail.__file__).with_name("gmail_compose.js")).read_text("utf8")
    with sync_playwright() as api:
        browser=api.chromium.launch(channel="chrome",headless=True,chromium_sandbox=True)
        page=browser.new_page()
        html="""<section><input name="to"><input name="subjectbox"><div contenteditable="true" role="textbox" aria-label="Message Body" style="min-height:30px"></div>
        <button role="button" aria-label="Send (Ctrl+Enter)" onclick="window.clicks++;document.querySelector('output').innerText='Message sent'">Send</button></section>
        <output role="status"></output><script>window.clicks=0;document.querySelector('input').onchange=function(){
        const chip=document.createElement('span');chip.setAttribute('email',this.value);this.value='';this.after(chip)}</script>"""
        page.route("**/*",lambda r:r.fulfill(body=html,content_type="text/html"))
        page.goto("https://mail.google.com/mail/u/0/")
        def run(stage):
            return page.evaluate("args=>("+js+")(...args)",[dict(to="fake@example.org",body="Test only",subject="Hello"),stage])
        assert run("prepare")=="prepared"
        page.locator("[email]").evaluate("e=>e.setAttribute('email','wrong@example.org')")
        assert run("verify")=="unsafe" and page.evaluate("clicks")==0
        page.locator("[email]").evaluate("e=>e.setAttribute('email','fake@example.org')")
        assert run("verify")=="clicked" and run("receipt")=="sent" and page.evaluate("clicks")==1
        assert run("verify")=="unsafe"
        browser.close()


def test_spoken_address_and_multi_part_edit(chat):
    turn,sent,opened=chat
    first=turn("open gmail and write mail to friend at example dot org about a meeting")
    second=turn("Change Monday to Tuesday and make the message more polite",first["mail_ref"])
    assert "Tuesday" in second["reply"] and "more polite" not in second["reply"]
    assert turn("send the email",second["mail_ref"])["verified"]
    assert sent[0].to=="friend@example.org"


def test_dashboard_revision_transport(chat):
    from pathlib import Path
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright
    turn,sent,opened=chat
    dist=Path(__file__).resolve().parents[1]/"frontend/dist"
    requests=[]
    with sync_playwright() as api:
        browser=api.chromium.launch(channel="chrome",headless=True,chromium_sandbox=True,args=["--mute-audio"])
        page=browser.new_page()
        page.set_default_timeout(9000)
        def route(r):
            path=urlsplit(r.request.url).path
            if path=="/api/presence/turn":
                data=r.request.post_data_json
                requests.append(data)
                result=turn(data["text"],data.get("mail_ref",""))
                return r.fulfill(json={**result,"delivery":[],"silent":True,"spoken_summary":""})
            f=dist/(path.strip("/") or "index.html")
            if f.is_file() and dist in f.resolve().parents:
                return r.fulfill(path=str(f))
            return r.fulfill(json={})
        page.route("**/*",route)
        page.goto("http://127.0.0.1:8998/")
        field=page.get_by_label("Message Aeris",exact=True)
        for text,expected in [("Open Gmail and write mail to friend@example.org about a meeting","See you on Monday."),
                              ("Change Monday to Tuesday and make it more polite","Please join us on Tuesday."),
                              ("OK, send it","Gmail confirmed the message was sent.")]:
            field.fill(text)
            field.press("Enter")
            page.get_by_text(expected,exact=False).first.wait_for()
        assert len(sent)==1 and sent[0].body=="Please join us on Tuesday."
        assert requests[1]["mail_ref"]!=requests[2]["mail_ref"] and not requests[2]["history"]
        browser.close()
