import json
from urllib.parse import urlsplit
import pytest
from backend import site_navigation as sites,embedded_browser as browser,presence

@pytest.fixture(autouse=True)
def reset(monkeypatch,tmp_path):
    monkeypatch.setattr(sites,"_cache",{})
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(browser.available,"is_set",lambda:True)
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected Windows action"))

@pytest.mark.parametrize("text",["open pmist studentportal","pmist studentportal web page",
    "open P M I S T student portal","pmist student portal open pannu","open pmiststudentportal"])
def test_screenshot_intent(text):
    assert browser.parse(text)==("site","pmist student portal")

@pytest.mark.parametrize("text",["Open Paint","Open Chrome","open my files","Build a website",
    "Create a portfolio website","How can I open my university portal?",
    "Open my private account login page","Do not open Northwind student portal",
    "Open student portal with password 123456","Open example.com","Open this page"])
def test_other_intents(text):
    assert not sites.resolve(text)

def test_indirect_intent(monkeypatch):
    question="Take me to the page where students log in at Northwind"
    monkeypatch.setattr(presence,"answer",lambda *a,**k:json.dumps({"organization":"Northwind","destination":"student portal"}))
    assert sites.interpret(question)==("site","northwind student portal")
    for guess in ["Someone Else","https://northwind.example","my private account"]:
        monkeypatch.setattr(presence,"answer",lambda *a,**k:json.dumps({"organization":guess,"destination":"student portal"}))
        assert not sites.interpret(question)

def test_follow_only_institution_link_and_recheck(monkeypatch):
    visits=[]
    calls=[]
    changed=[]
    def search(term):
        calls.append(term)
        return ["https://northwind.evil.example/","https://college.edu/","https://northwindstudents.example/"]
    def page(url):
        assert url=="https://college.edu/"
        target="/students" if changed else "https://northwindstudents.example/"
        return url, f'<title>Northwind</title><a href="https://northwind.evil.example">Ad</a><a href="{target}"><span>Student Login</span></a>'
    def run(req):
        assert req.verb=="visit"
        visits.append(req.value)
        req.finish(True,"Loaded site ("+urlsplit(req.value).hostname+").")
    monkeypatch.setattr(sites,"search",search)
    monkeypatch.setattr(sites,"product_page",page)
    monkeypatch.setattr(browser.requests,"put_nowait",run)
    turn=presence.routes().routes[0].endpoint
    for text in ["Open Northwind studentportal","Northwind student portal web page"]:
        result=turn(presence.Conversation(text=text))
        assert result["verified"] and result["browser_open"] and "college.edu" in result["reply"]
        changed.append(1)
    assert visits==["https://northwindstudents.example/","https://college.edu/students"]
    assert len(calls)==1

@pytest.mark.parametrize("href",["https://northwind.lure.example/","http://host.edu/","//127.0.0.1/private","/signout","/login?token=x"])
def test_search_is_not_evidence(monkeypatch,href):
    monkeypatch.setattr(sites,"product_page",lambda u:(u,f'<title>Northwind</title><a href="{href}">Student Login</a>'))
    assert not sites.candidate("northwind student portal",["https://college.edu/"],lambda:None)

def test_conflicting_sites(monkeypatch):
    monkeypatch.setattr(sites,"product_page",lambda u:(u,'<title>Northwind</title><a href="/s">Student Login</a>'))
    assert not sites.candidate("northwind student portal",["https://college.edu/","https://other.edu/"],lambda:None)

def test_no_guess_after_redirect():
    result=sites.visit("northwind student portal",("https://northwind.edu/s","https://northwind.edu/"),
                       lambda *_:(True,"Loaded site (other.example)."),lambda:None)
    assert not result[0]

def test_failed_app_offers_web_lookup(monkeypatch):
    from backend import live_apps
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    monkeypatch.setattr(live_apps,"operate",lambda *a:(False,live_apps.MissingApp("Not found")))
    result=presence.routes().routes[0].endpoint(presence.Conversation(text="Open Northwind"))
    assert result["suggestion"].lower()=="open northwind website"

def test_organization_reply_after_interruption_and_token_reuse(monkeypatch):
    queries=[]
    monkeypatch.setattr(sites,"search",lambda q:queries.append(q) or ["https://northwind.edu/"])
    monkeypatch.setattr(sites,"product_page",lambda url:(url,'<title>Northwind</title><a href="/login">Student Portal</a>'))
    def go(job):
        assert (job.verb,job.value)==("visit","https://northwind.edu/login")
        job.finish(True,"Loaded (northwind.edu).")
    monkeypatch.setattr(browser.requests,"put_nowait",go)
    turn=presence.routes().routes[0].endpoint
    ask=turn(presence.Conversation(text="open my student portal"))
    ref=ask["choice"]
    assert ref.startswith("portal-") and not queries
    aside=turn(presence.Conversation(text="What time is it?",choice=ref))
    assert aside["aside"] and not queries
    answer=turn(presence.Conversation(text="Mira, Northwind",choice=ref,conversation_only=True))
    assert answer["verified"] and answer["browser_open"] and queries==["northwind student portal official website"]
    replay=turn(presence.Conversation(text="Northwind",choice=ref))
    assert "expired" in replay["reply"] and len(queries)==1

@pytest.mark.parametrize("invalid",["open paint","password test","john@work.example","12345","https://evil.example","send mail"])
def test_name_question_rejects_unrelated_or_private_answer(invalid,monkeypatch):
    monkeypatch.setattr(sites,"search",lambda q:pytest.fail("Unexpected disclosure"))
    turn=presence.routes().routes[0].endpoint
    ref=turn(presence.Conversation(text="Open employee portal"))["choice"]
    result=turn(presence.Conversation(text=invalid,choice=ref))
    assert result["choice"]!=ref and "employee portal" in result["reply"]
    assert "Cancelled" in turn(presence.Conversation(text="cancel",choice=result["choice"]))["reply"]

def test_ambiguous_followup_rechecks_original_source(monkeypatch):
    history=[]
    monkeypatch.setattr(sites,"search",lambda q:["https://northwind.edu/","https://college.edu/"])
    source=['<title>Northwind</title><a href="/login">Student Portal</a>']
    monkeypatch.setattr(sites,"product_page",lambda u:(u,source[0]))
    def go(job):
        history.append(job.value)
        job.finish(True,"Loaded (college.edu).")
    monkeypatch.setattr(browser.requests,"put_nowait",go)
    turn=presence.routes().routes[0].endpoint
    ask=turn(presence.Conversation(text="open northwind student portal"))
    assert ask["choices"]==["northwind.edu/login","college.edu/login"] and not history
    result=turn(presence.Conversation(text="second one",choice=ask["choice"]))
    assert result["verified"] and history==["https://college.edu/login"]
    turn(presence.Conversation(text="Forget saved portals"))
    ask=turn(presence.Conversation(text="open northwind student portal"))
    source[0]=source[0].replace("/login","/different")
    result=turn(presence.Conversation(text="1",choice=ask["choice"]))
    assert result["verified"] is False and len(history)==1

def test_portal_question_cannot_move_to_remote(monkeypatch):
    monkeypatch.setattr(sites,"search",lambda q:pytest.fail("unexpected remote navigation"))
    local=presence.routes().routes[0].endpoint
    ref=local(presence.Conversation(text="Open student portal"))["choice"]
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    with pytest.raises(presence.HTTPException) as err:
        remote(presence.Conversation(text="Northwind",choice=ref))
    assert err.value.status_code==403
    assert "Cancelled" in local(presence.Conversation(text="cancel",choice=ref))["reply"]

def test_verified_memory_after_restart(monkeypatch,tmp_path):
    import subprocess, sys
    from pathlib import Path
    from backend import portal_memory
    visits=[]
    def visit(job):
        visits.append(job.value)
        job.finish(True,"Loaded (northwind.edu).")
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    monkeypatch.setattr(sites,"search",lambda q:["https://northwind.edu/"])
    monkeypatch.setattr(sites,"product_page",lambda u:(u,'<title>Northwind</title><a href="/old">Student Login</a>'))
    turn=presence.routes().routes[0].endpoint
    result=turn(presence.Conversation(text="Open Northwind student portal"))
    assert result["verified"] and "Saved on this PC" in result["reply"]
    assert b"northwind" not in portal_memory.location().read_bytes().lower()
    subprocess.run([sys.executable,"-c",'''
import sys
from pathlib import Path
from backend import presence, portal_memory
presence.DATA=Path(sys.argv[1])
assert portal_memory.records()["northwind student portal"]["origins"]==["https://northwind.edu/"]*2
''',str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,timeout=15)
    sites._cache.clear()
    monkeypatch.setattr(sites,"search",lambda q:pytest.fail("Unexpected search"))
    monkeypatch.setattr(sites,"product_page",lambda u:(u,'<title>Northwind</title><a href="/new">Student Login</a>'))
    assert turn(presence.Conversation(text="Open my student portal"))["verified"]
    assert visits==["https://northwind.edu/old","https://northwind.edu/new"]
    assert "northwind.edu" in turn(presence.Conversation(text="Show saved portals"))["reply"]
    remote=presence.routes(remote=True,registered=True).routes[0].endpoint
    for cmd in ["Show saved portals","Forget saved portals"]:
        with pytest.raises(presence.HTTPException) as error:
            remote(presence.Conversation(text=cmd))
        assert error.value.status_code==403
    assert portal_memory.location().exists()
    assert "Cleared" in turn(presence.Conversation(text="Forget saved portals"))["reply"]
    assert not portal_memory.location().exists() and not sites._cache
    assert turn(presence.Conversation(text="Open my student portal"))["choice"]

def test_ambiguous_memory_and_expiry(monkeypatch):
    from backend import portal_memory
    for name in ("northwind","southwind"):
        assert portal_memory.remember(name+" student portal",("https://"+name+".edu/",)*2)
    turn=presence.routes().routes[0].endpoint
    assert turn(presence.Conversation(text="Open my student portal"))["choice"]
    now=sites.time.time()
    monkeypatch.setattr(sites.time,"time",lambda:now+portal_memory.TTL+1)
    assert not portal_memory.lookup()

def test_memory_exclusions_and_corruption():
    from backend import portal_memory
    pair=("https://northwind.edu/",)*2
    assert not portal_memory.remember("northwind patient portal",pair)
    assert not portal_memory.remember("northwind",pair)
    portal_memory.location().write_bytes(b"damaged")
    assert not portal_memory.lookup()
    assert not portal_memory.remember("northwind student portal",pair)
    assert portal_memory.location().read_bytes()==b"damaged"

def test_recover_missing_app_without_launch_or_search(monkeypatch):
    from backend import live_apps,portal_memory
    from contextlib import nullcontext
    items=[("Other",None)]
    monkeypatch.setattr(live_apps,"catalog",lambda:nullcontext(items))
    turn=presence.routes().routes[0].endpoint
    offer=turn(presence.Conversation(text="Open Northwind"))
    assert offer["suggestion"].lower()=="open northwind website"
    calls=[]
    monkeypatch.setattr(sites,"search",lambda q:["https://northwind.org/"])
    monkeypatch.setattr(sites,"product_page",lambda u:(u,"<title>Northwind</title>"))
    def visit(job):
        calls.append(job.value)
        job.finish(True,"Loaded (northwind.org).")
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    assert turn(presence.Conversation(text=offer["suggestion"]))["verified"]
    assert b"northwind" not in portal_memory.location(True).read_bytes()
    sites._cache.clear()
    monkeypatch.setattr(sites,"search",lambda q:pytest.fail("unrequested search"))
    result=turn(presence.Conversation(text="Open Northwind"))
    assert result["browser_open"] and result["verified"]
    assert calls==["https://northwind.org/"]*2
    assert "northwind.org" in turn(presence.Conversation(text="Show web alternatives"))["reply"]
    monkeypatch.setattr(sites,"product_page",lambda u:("https://northwind.com/","<title>Northwind</title>"))
    assert turn(presence.Conversation(text="Open Northwind"))["suggestion"]
    assert len(calls)==2
    items.append(("Northwind Desktop",None))
    assert not live_apps.absent("Northwind")
    monkeypatch.setattr(presence,"confirm",lambda *args:True)
    monkeypatch.setattr(live_apps,"operate",lambda *a:(False,"Ambiguous"))
    assert "Ambiguous" in turn(presence.Conversation(text="Open Northwind"))["reply"]
    items.append(("Northwind",None))
    monkeypatch.setattr(live_apps,"operate",lambda *a:(False,"Launch failed"))
    assert "Launch failed" in turn(presence.Conversation(text="Open Northwind"))["reply"]
    assert len(calls)==2
    assert "Cleared" in turn(presence.Conversation(text="Forget web alternatives"))["reply"]
    assert not portal_memory.lookup(web=True)

def test_web_alternative_separation_and_exclusions():
    from backend import portal_memory as memory
    pair=("https://northwind.org/",)*2
    assert not memory.remember("other",pair,web=True)
    assert not memory.remember("desktop",("https://desktop.org/",)*2,web=True)
    assert memory.remember("northwind",pair,web=True)
    assert memory.remember("northwind student portal",pair)
    memory.manage("forget",web=True)
    assert memory.lookup() and not memory.lookup(web=True)

@pytest.mark.parametrize("answer",["the second one","rendu","Northwind","2"])
def test_remembered_choice_rechecks_source(answer,monkeypatch):
    from backend import portal_memory
    for name in ["northwind","southwind"]:
        assert portal_memory.remember(name+" student portal",("https://"+name+".edu/",)*2)
    monkeypatch.setattr(sites,"search",lambda q:pytest.fail("Unexpected search"))
    monkeypatch.setattr(sites,"product_page",lambda u:(u,'<title>Northwind</title><a href="/new">Student Portal</a>'))
    visited=[]
    def visit(job):
        visited.append(job.value)
        job.finish(True,"Loaded (northwind.edu).")
    monkeypatch.setattr(browser.requests,"put_nowait",visit)
    turn=presence.routes().routes[0].endpoint
    ask=turn(presence.Conversation(text="Take me back to my portal"))
    assert ask["choices"]==["southwind student portal","northwind student portal"]
    assert "2. northwind" in ask["spoken_summary"] and not visited
    retry=turn(presence.Conversation(text="third",choice=ask["choice"]))
    assert retry["choices"]==ask["choices"] and not visited
    result=turn(presence.Conversation(text=answer,choice=retry["choice"]))
    assert result["verified"] and visited==["https://northwind.edu/new"]

def test_role_disambiguation_and_expiry(monkeypatch):
    names={"northwind student portal":{},"northwind staff portal":{}}
    monkeypatch.setattr(sites.portal_memory,"lookup",lambda:names)
    ask=sites.known_portal("portal")
    retry=sites.resume(ask["choice"],"northwind")
    assert sites.resume(retry["choice"],"staff")==("site","northwind staff portal")
    stale=sites.known_portal("portal")
    names.clear()
    assert sites.resume(stale["choice"],"first")["choices"]==[]


@pytest.mark.parametrize("query,expected",[
    ("I need to get to the PMIST studentportal","pmist student portal"),
    ("I’d like to see the student login page for Northwind please","northwind student portal"),
    ("Take me to my Northwind student portal","northwind student portal"),
    ("I want the Northwind student portal web page","northwind student portal"),
    ("Can you pull up the Acme employeeportal for me?","acme employee portal"),
    ("I would like to access our Northwind parent sign in page","northwind parent portal")])
def test_natural_navigation(query,expected):
    assert browser.parse(query)==("site",expected)


@pytest.mark.parametrize("query",["I can't get into the Northwind student portal",
    "How do I open Northwind student portal?", "Should I open the Northwind student portal?",
    "I need to open my Northwind student portal and send a file",
    "Take me to where staff or students log in at Northwind"])
def test_no_automatic_navigation(query,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**k:pytest.fail("unexpected model call"))
    assert not sites.resolve(query) and not sites.interpret(query)


@pytest.mark.parametrize("role",["employee portal","portal","website","staff portal"])
def test_no_role_substitution(role,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**k:json.dumps({"organization":"Northwind","destination":role}))
    assert not sites.interpret("Take me to the page where students log in at Northwind")


@pytest.mark.skipif(__import__("os").getenv("AERIS_PORTAL_TEST")!="1",reason="requires local model")
@pytest.mark.parametrize("query,expected",[
    ("Take me to the page where students log in at Northwind","northwind student portal"),
    ("I am looking for the place where employees sign in at Contoso","contoso employee portal"),
    ("Can you get me to where PMIST students log in?","pmist student portal")])
def test_local_model_navigation(query,expected):
    assert sites.interpret(query)==("site",expected)


def test_purpose_only_infers_role(monkeypatch):
    def classify(body,control_plan):
        assert body.text=="my grades"
        assert list(control_plan[1]["properties"])==["destination"]
        return json.dumps({"organization":"Other","destination":"student portal"})
    monkeypatch.setattr(presence,"answer",classify)
    assert sites.interpret("Take me to where I can check my grades at Northwind")==("site","northwind student portal")


def test_progress_extends_only_visits_without_signalling_success():
    job=browser.Request("visit","https://example.org/")
    assert job.timed_out(25)
    job.progress=47
    assert not job.timed_out(25) and job.timed_out(46)
    assert not job.done.is_set()
    assert browser.Request("capture","",progress=55).timed_out(25)


@pytest.mark.parametrize("query",["Show me where I can see my password at Acme",
    "Show me where I can see my grades at Acme and email them",
    "Show me where I can see my grades at Acme with my account",
    "Don't show me where I can see my payslips at Acme"])
def test_no_private_purpose_navigation(query,monkeypatch):
    monkeypatch.setattr(presence,"answer",lambda *a,**k:pytest.fail("unexpected model call"))
    assert not sites.interpret(query)


@pytest.mark.skipif(__import__("os").getenv("AERIS_PORTAL_TEST")!="1",reason="requires local model")
@pytest.mark.parametrize("record,role",[("grades","student"),("payslips","employee"),
    ("medical records","patient"),("exam timetable","student"),("stuff",None)])
def test_inferred_destination(record,role):
    expected=("site","contoso "+role+" portal") if role else None
    assert sites.interpret("Show me where I can see my "+record+" at Contoso")==expected
