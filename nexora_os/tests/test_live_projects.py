import io
import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_projects, live_skills, presence


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"projects")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"items.db")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    app=FastAPI()
    app.include_router(presence.routes())
    with TestClient(app) as client:
        yield lambda text,**kw: client.post("/api/presence/turn",json={"text":text,**kw}).json()["reply"]


@pytest.mark.skipif(sys.platform!="win32",reason="Windows action guard")
def test_create_verify_recall(api,monkeypatch):
    from backend.ide.live_site import FIELDS
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:json.dumps({k:"Example content" for k in FIELDS}))
    def run(command):
        path=Path(api(command).splitlines()[-1])
        assert path.parent.parent==live_projects.ROOT
        assert str(path) in api("show my projects")
        return path
    site=run("Create a website for <script>")
    assert "&lt;script&gt;" in site.read_text("utf8")
    marks=run("Create a Python marks calculator")
    assert marks.name=="marks.py"
    checks=json.loads(marks.with_name("verification.json").read_text())
    assert [c["exit"] for c in checks]==[0,0,0,1,1,1]
    command="Create file notes.txt containing hello"
    file=run(command)
    assert file.read_text()=="hello" and run(command)!=file
    monkeypatch.setattr(live_projects,"preview",lambda *_:b"corrupt")
    assert "Stopped" in api("Create a website for failed")
    assert len(api("show my projects").split("#"))==5


def test_tone(api):
    assert "Vanakkam" in api("வணக்கம்")
    assert presence.normalize_command("கணிப்பான் திற")=="Open calculator"
    assert presence.normalize_command("chrome open pannunga")=="Open chrome"
    assert "Mira" in api("un peru enna", person="woman")
    assert "Neenga" in api("eppadi irukka", register="professional")
    assert "Nee " in api("eppadi irukka", register="friendly")
    for name in ("../notes.txt","nul.txt","x.py"):
        assert not live_skills.plan("Create file "+name+" containing hello")


def test_model_selection():
    class Local:
        def open(self,*a,**kw):
            rows=[{"name":name,"size":n*100000000} for n,name in enumerate(["tiny","aa","bb","cloud","embed"])]
            rows.append({"name":"external","remote_host":"example.org","size":4000000000})
            return io.BytesIO(json.dumps({"models":rows}).encode())
    assert presence.local_candidates(Local(),"chat")==["bb","aa"]


@pytest.mark.skipif(sys.platform!="win32",reason="Windows action guard")
def test_unverified_halts(api,monkeypatch):
    monkeypatch.setattr(presence,"launch",lambda *_:False)
    assert "Stopped" in api("G, open notepad then remember unsafe")
    assert "unsafe" not in api("list notes")



@pytest.mark.skipif(sys.platform!="win32",reason="Windows action guard")
def test_agents(api,monkeypatch):
    assert "Saved" in api("add task plan tomorrow")
    assert "plan tomorrow" in api("create agent Morning for tasks and reminders")
    assert "RAM" in api("update agent Morning for tasks and health")
    assert "v3" in api("rollback agent Morning")
    assert "RAM" not in api("run agent Morning")
    assert not live_skills.plan("create agent test for shell")
    monkeypatch.setattr(live_skills,"health",lambda: "")
    assert "Stopped" in api("update agent Morning for health")
    assert "v3" in api("run agent Morning")


@pytest.mark.skipif(sys.platform!="win32",reason="Windows action guard")
def test_mcp(api,monkeypatch,tmp_path):
    from backend import mcp
    monkeypatch.setattr(mcp,"PLUGIN",tmp_path/"installed")
    assert "RAM" in api("install diagnostics plugin")
    assert "GiB" in api("run diagnostics plugin")
    assert "disabled" in api("remove diagnostics plugin")
    assert "Stopped" in api("run diagnostics plugin")


@pytest.mark.skipif(sys.platform!="win32",reason="Windows action guard")
def test_research(api,monkeypatch):
    import httpx
    def source(url,**kw):
        return httpx.Response(200,request=httpx.Request("GET",url),
            json={"title":"Robotics","extract":"sample source","type":"standard"})
    from backend import research_sources
    monkeypatch.setattr(research_sources, "get_json", lambda url: source(url).json())
    result=api("research robotics")
    assert "sample source" in result
    assert "sample source" not in api("list notes")
    assert "Saved" in api("learn "+result.split()[-1])
    assert "sample source" in api("list notes")


def test_draw_mode_and_geometry(tmp_path,monkeypatch):
    from backend import live_drawing as art
    from backend.paint_strokes import outlines
    monkeypatch.setattr(art,"ROOT",tmp_path)
    for text in ("draw flower line by line", "draw flower with your hand",
                 "open paint then draw flower with the mouse"):
        step, = live_skills.plan(text)
        assert step.kind=="strokes" and step.value=="flower"
        assert step.kind in live_skills.LOCAL_ACTIONS
        assert not presence.needs_confirmation([step],"the local dashboard")
    assert live_skills.plan("Draw me a blue star in Paint")[0].value=="blue star"
    paths=outlines("flower")
    assert 10<len(paths)<72
    assert all(0<=v<=1000 for path in paths for pt in path for v in pt)
    img=art.render("a flower")
    assert art.save("flower",img)!=art.save("flower",img)
    assert art.render("landscape",lambda _: [["ellipse","#21b893",[50,50,850,950]]]).size==(1000,1000)
    for row in (["shell","#FFFFFF",[0,0,10,10]],["line","#000000",[0,0,1100,800]]):
        with pytest.raises(ValueError):
            art.render("landscape",lambda _:[row])


@pytest.mark.skipif(sys.platform!="win32",reason="Windows action guard")
def test_reusable_plan_revalidated(api,monkeypatch):
    assert "Saved" in api("When I say morning check, add task Prepare then list tasks")
    assert "Prepare" in api("morning check")
    assert "Prepare" in api("Run routine morning check")
    assert "morning check" in api("list routines")
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    assert "declined" in api("Remove routine morning check")
    assert "morning check" in api("list routines")
    from backend.live_routines import resolve
    for unsafe in ("turn off wifi","create a website","run routine morning check","draw a cat by hand","close Notepad"):
        with pytest.raises(ValueError):
            resolve("When I say test case, "+unsafe)


def test_dynamic_launch_restricted():
    assert live_skills.plan("open Microsoft Word")[0].kind=="installed"
    launch=live_skills.plan("open Microsoft Word")
    # Match the single-app policy exercised in test_frame_questions.
    assert not presence.needs_confirmation(launch,"the local dashboard")
    assert presence.needs_confirmation(launch,"a paired browser")
    assert presence.needs_confirmation(launch+[presence.Step("close_window","close editor")],"the local dashboard")
    assert live_skills.plan("switch to Chrome then maximize Chrome")[1].kind=="named_window"
    for unsafe in ("open cmd.exe","open uninstall game","launch foo.exe /s","launch C:/x"):
        assert not live_skills.plan(unsafe)


def test_registry_measures_changes_and_rejects_missing_tools(tmp_path,monkeypatch):
    from backend.agents.registry import RuntimeAgent,AgentSpec
    monkeypatch.setattr(Path,"home",classmethod(lambda cls:tmp_path))
    spec=AgentSpec("Monitor","monitor project",["project.monitor"],["filesystem.read"],[])
    agent=RuntimeAgent("local",spec)
    assert agent.run({"project":"demo"})["state"]=="waiting_for_folder"
    folder=tmp_path/"Aeris Projects"/"demo"
    folder.mkdir(parents=True)
    (folder/"notes.txt").write_text("hello")
    assert agent.run({"project":"demo"})["delta"]["added"]==1
    assert not agent.run({"project":"../other"})["ok"]
    spec.objective="unknown"
    assert not agent.run({})["ok"]


def test_site_turn_clarifies_and_rechecks_bytes(api,monkeypatch):
    from backend.ide.live_site import FIELDS
    from backend import live_models
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected permission prompt"))
    used=[]
    def response(name,body):
        used.append((name,body))
        data={"bad":"copy"} if name=="broken" else {k:"Pottery studio" for k in FIELDS}
        return io.BytesIO(json.dumps({"message":{"content":json.dumps(data)}}).encode())
    class Local:
        def open(self,req,timeout):
            payload=json.loads(req.data)
            return response(payload["model"],payload["messages"][-1]["content"])
    monkeypatch.setattr(presence,"build_opener",lambda *a:Local())
    monkeypatch.setattr(presence,"local_candidates",lambda *a:["broken","backup"])
    measured=[]
    monkeypatch.setattr(live_models,"log_time",lambda role,model,start,ok:measured.append((model,ok)))
    turn=presence.routes().routes[0].endpoint
    first=turn(presence.Conversation(text="Make me a complete website"))
    assert first["choice"].startswith("site-")
    assert not live_projects.ROOT.exists()
    body=presence.Conversation(text="For a pottery studio",choice=first["choice"],conversation_only=True)
    page=turn(body)
    assert page["verified"] and "Pottery studio" in page["sitePreview"]["html"]
    assert measured==[("broken",False),("backup",True)]
    assert "pottery studio" in used[1][1]
    assert "expired" in turn(body)["reply"]
    assert len(list(live_projects.ROOT.iterdir()))==1
    entry=Path(page["reply"].splitlines()[-1])
    report=json.loads(entry.with_name("verification.json").read_text())
    assert entry.read_text("utf8")==page["sitePreview"]["html"]
    with pytest.raises(OSError):
        live_projects.VerifiedPage("Verified",b"changed",report)
    other_turn=presence.routes().routes[0].endpoint
    recall=presence.Conversation(text="Reopen my last website")
    assert other_turn(recall)["sitePreview"]==page["sitePreview"]
    entry.write_text("edited after testing")
    assert not other_turn(recall)["verified"]


def test_site_turn_cancellation_and_scope(api,monkeypatch):
    from backend.ide import site_turn
    turn=presence.routes().routes[0].endpoint
    for reply in ("cancel","open Chrome","cookies then delete files","publish the page"):
        choice=turn(presence.Conversation(text="Create a website"))["choice"]
        result=turn(presence.Conversation(text=reply,choice=choice))
        assert "sitePreview" not in result and not live_projects.ROOT.exists()
    token=site_turn.ask()["choice"]
    site_turn._pending[token]=0
    assert "expired" in turn(presence.Conversation(text="Books",choice=token))["reply"]
    with pytest.raises(presence.HTTPException) as error:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text="Shop",choice=site_turn.ask()["choice"]))
    assert error.value.status_code==403


def test_no_usable_site_copy_never_creates_an_unverified_artifact(api,monkeypatch):
    def unavailable(*a,**kw):
        raise presence.HTTPException(503,"unavailable")
    monkeypatch.setattr(presence,"answer",unavailable)
    assert "No page was saved" in api("Create a website for ceramics")
    assert not list(live_projects.ROOT.iterdir())


def test_cycle_has_two_wheels_and_connected_frame():
    from backend import live_drawing as art
    from backend.paint_strokes import outlines

    def unexpected(subject):
        pytest.fail("The bike should not depend on an AI drawing guess")

    for prompt in ("draw cycle", "draw a bicycle in paint", "draw a red bike line by line",
                   "draw cycle with your mouse", "draw சைக்கிள்"):
        step, = live_skills.plan(prompt)
        paths = outlines(step.value, unexpected)
        wheels = [p for p in paths if len(p) > 30 and max(x for x,y in p)-min(x for x,y in p)>340]
        assert len(wheels) == 2
        for wheel in wheels:
            xs, ys = zip(*wheel)
            assert abs(max(xs)-min(xs) - (max(ys)-min(ys))) < 2
        assert any((207,580) in p and (454,591) in p for p in paths)
        assert any((793,580) in p and (696,420) in p for p in paths)
    assert art.render("red cycle",unexpected).getpixel((550,360)) == (223,52,76)
    assert not any(art.is_bicycle(s) for s in ("water cycle","life cycle","motor bike"))
    contour = [100,100, 900,100, 850,800, 400,900, 100,800]
    paths = outlines("shield",lambda _: [{"kind":"polygon","color":"#ff1234","points":contour}])
    assert len(paths[0]) == 6 and paths[0][0] == paths[0][-1]


def test_registered_phone_gets_generated_art_only(tmp_path,monkeypatch):
    from backend import live_drawing as art
    from fastapi import HTTPException
    monkeypatch.setattr(art,"ROOT",tmp_path)
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"items.db")
    monkeypatch.setattr(presence,"confirm",lambda *_:pytest.fail("No permission prompt for drawing"))
    monkeypatch.setattr(presence,"executable",lambda *_: (_ for _ in ()).throw(OSError()))
    turn=next(r.endpoint for r in presence.routes(remote=True,registered=True).routes if r.path.endswith("/turn"))
    for message in ("draw from a photo","draw from my reference image","draw cycle line by line"):
        with pytest.raises(HTTPException) as rejected:
            turn(presence.Conversation(text=message))
        assert rejected.value.status_code == 403
    result=turn(presence.Conversation(text="draw cycle"))
    assert not result["verified"] and str(tmp_path) not in str(result)
    assert result["drawing"]["output"].startswith("data:image/png;base64,")
    assert result["drawing"]["reference"].startswith("data:image/png;base64,")
    assert result["drawing"]["source"]=="Built-in bicycle geometry"


def test_revise_drawing_local_only(tmp_path, monkeypatch):
    from backend import live_drawing as art, drawing_revision as revision
    from fastapi import HTTPException
    from PIL import Image
    monkeypatch.setattr(art, "ROOT", tmp_path)
    monkeypatch.setattr(presence, "DATA", tmp_path)
    monkeypatch.setattr(live_skills, "DB", tmp_path / "items.db")
    monkeypatch.setattr(presence, "executable", lambda *_: (_ for _ in ()).throw(OSError()))
    monkeypatch.setattr(revision, "_cache", {})
    def ask(text, token="", remote=False):
        turn = next(r.endpoint for r in presence.routes(remote=remote, registered=remote).routes if r.path.endswith("/turn"))
        return turn(presence.Conversation(text=text, drawing_ref=token, conversation_only=True))
    first = ask("draw cycle")
    original = Path(first["reply"].splitlines()[-1])
    saved = original.read_bytes()
    token = first["drawing"]["token"]
    with pytest.raises(HTTPException) as denied:
        ask("make it red", token, True)
    assert denied.value.status_code == 403
    red = ask("make it red", token)
    assert red["drawing"]["reference"] == first["drawing"]["output"]
    assert red["drawing"]["undo"] and red["drawing"]["revised"]
    with Image.open(red["reply"].splitlines()[-1]) as image:
        assert image.getpixel((550,360)) == (223,52,76)
    same = ask("make it red", red["drawing"]["token"])
    assert same["drawing_ref"] == red["drawing"]["token"]
    right = ask("rotate it right", same["drawing_ref"])
    blue = ask("blue colour pannu", right["drawing"]["token"])
    with Image.open(blue["reply"].splitlines()[-1]) as image:
        assert image.getpixel((639,550)) == (82,141,227)
    back = ask("undo", blue["drawing"]["token"])
    assert back["drawing"]["output"] == right["drawing"]["output"]
    assert len(list(tmp_path.glob("*.png"))) == 5 and original.read_bytes() == saved
    assert "no longer available" in ask("make it red", "0"*32)["reply"]
    assert revision.parse("make it red then delete the picture") is None
    assert revision.parse("turn off my phone") is None
    assert revision.parse("make it red") == ("paint","red")
