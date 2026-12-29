import pytest
from backend import phone_routines as phones,live_routines as routines,live_skills as skills
from backend import presence,embedded_browser as browser,site_navigation as sites
from backend.drawing_revision import phone_session

A="a"*64
B="b"*64
COMMAND="open northwind student portal then add a task to private review then list tasks"


@pytest.fixture
def setup(tmp_path,monkeypatch):
    monkeypatch.setattr(skills,"DB",tmp_path/"db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(sites,"_cache",{})
    monkeypatch.setattr(browser.available,"is_set",lambda:True)
    monkeypatch.setattr(sites,"search",lambda term:["https://northwind.edu/"])
    monkeypatch.setattr(sites,"product_page",lambda url:(url,'<title>Northwind</title><a href="/login">Student Portal</a>'))
    devices={A:{"name":"Test iPhone"}}
    monkeypatch.setattr(phones,"registered",lambda:devices)
    approvals=[]
    def approve(source,text,*,persistent):
        assert persistent and source=="the local dashboard"
        approvals.append(text)
        return True
    monkeypatch.setattr(presence,"confirm",approve)
    visits=[]
    def visit(job):
        visits.append(job.value)
        job.finish(True,"Loaded (northwind.edu).")
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    routines.manage(routines.prepare("weekly review",COMMAND)[0])
    local=presence.routes().routes[0].endpoint
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    def pc(text="allow routine weekly review on my phone"):
        return local(presence.Conversation(text=text))
    def phone(text="run my weekly review routine",owner=A,**kwargs):
        with phone_session(owner):
            return remote(presence.Conversation(text=text,**kwargs))
    return pc,phone,devices,approvals,visits


def test_bound_grant_replay_and_removal(setup):
    pc,phone,devices,approvals,visits=setup
    assert not phone()["verified"]
    assert pc()["verified"] and COMMAND in approvals[0]
    assert "Test iPhone" in pc("show phone routine access")["reply"]
    devices[B]={"name":"Other"}
    assert not phone(owner=B)["verified"] and not phone(conversation_only=True)["verified"]
    with pytest.raises(presence.HTTPException):
        phone("allow routine weekly review on my phone")
    with pytest.raises(presence.HTTPException):
        phone("show shared routines")
    assert not visits
    result=phone()
    assert result["verified"] and "Task count 1" in result["reply"]
    assert "private review" not in str(result) and "northwind" not in str(result)
    assert not phone()["verified"] and len(visits)==1
    assert phone("Check routine status for weekly review")==result
    assert pc("stop sharing routine weekly review")["verified"]
    assert "Test iPhone" not in pc("list shared routines")["reply"]
    assert not phone()["verified"] and len(visits)==1 and len(approvals)==1


@pytest.mark.parametrize("language",["english","tanglish"])
def test_voice_requires_name_and_privacy(setup,language):
    pc,phone,devices,approvals,visits=setup
    assert pc()["verified"]
    speech=dict(language=language,conversation_only=True)
    assert not phone("Run routine weekly review",wake_detected=True,**speech)["verified"]
    assert not visits
    result=phone("Mira, run my weekly review routine",**speech)
    assert result["verified"] and result["delivery"]
    assert "count" not in str(result["delivery"]) and "review" not in str(result["delivery"])
    assert result["delivery"][0]["language"]==language,result["delivery"]
    status=phone("Check routine status for weekly review",**speech)
    assert status["verified"] and status["delivery"]==result["delivery"]
    repeat=phone("Aeris, run routine weekly review",**speech)
    assert not repeat["verified"] and repeat["delivery"] and len(visits)==1
    assert not phone("Aeris, run routine weekly review",owner=B,**speech)["verified"]


@pytest.mark.parametrize("event",["edit","replace","revoked","declined","wrong","emergency"])
def test_invalid_grants(setup,monkeypatch,event):
    pc,phone,devices,approvals,visits=setup
    devices[B]={"name":"Second"}
    assert not pc()["verified"] and not approvals
    if event=="declined":
        monkeypatch.setattr(presence,"confirm",lambda *args,**kw:False)
    assert pc("allow routine weekly review on phone aaaaaaaa")["verified"]==(event!="declined")
    if event=="edit":
        with routines.database() as db:
            db.execute("UPDATE routines SET commands=?",(COMMAND+" then list notes",))
    if event=="replace":
        with routines.database() as db:
            db.execute("DELETE FROM routines")
        routines.manage(routines.prepare("weekly review",COMMAND)[0])
    if event=="revoked":
        devices.pop(A)
    if event=="wrong":
        assert not phone(owner=B)["verified"]
    elif event=="emergency":
        (presence.DATA/"emergency_stop.json").write_text('{"active":true}')
        with pytest.raises(presence.HTTPException):
            phone()
    else:
        assert not phone()["verified"]
    assert not visits


@pytest.mark.parametrize("event",["redirect","ambiguous","revoke","rollback"])
def test_no_notebook_effects_on_interruption(setup,monkeypatch,event):
    pc,phone,devices,approvals,visits=setup
    assert pc()["verified"]
    def visit(job):
        if event=="revoke":
            assert pc("stop sharing routine weekly review")["verified"]
        job.finish(True,"Loaded (other.edu)." if event=="redirect" else "Loaded (northwind.edu).")
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    if event=="ambiguous":
        monkeypatch.setattr(sites,"product_page",lambda url:(url,'<title>Northwind</title><a href="/one">Student Portal</a><a href="/two">Student Portal</a>'))
    if event=="rollback":
        original=skills.notebook_in
        def fail(db,step):
            if step.kind=="list tasks":
                return original(db,step)
            original(db,step)
            raise OSError()
        monkeypatch.setattr(skills,"notebook_in",fail)
    if event=="revoke":
        with pytest.raises(presence.HTTPException):
            phone()
    else:
        assert not phone()["verified"]
    assert "private review" not in skills.notebook(skills.Step("list tasks"))
