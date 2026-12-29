import threading
import pytest

from backend import live_projects,live_skills,tool_bridge as bridge,app_work

LOCAL="the local dashboard"

def execute(text,approve=True,source=LOCAL):
    return bridge.run(text,source,lambda:None,lambda *_:approve)


@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(bridge,"ROOT",tmp_path/"profiles")
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"projects")


@pytest.mark.parametrize("text,kind",[
    ("Open Example and enable Preview","app_work"),
    ("Use Editor to fill Title with May then check Preview","app_work"),
    ("Open Example and list controls","app_work"),
    ("Ask Codex to build a game then test it","builder"),
    ("Use VS Code in my project to fix typography","builder"),
    ("Use Antigravity to build a dashboard","builder"),
    ("Create a poster in Canva","builder"),
    ("Open Devin","builder"),
    ("List build tools","tools_status"),
])
def test_local(text,kind):
    step,=live_skills.plan(text)
    assert step.kind==kind and kind in live_skills.LOCAL_ACTIONS


def test_isolation(monkeypatch,tmp_path):
    switch="Switch Codex account to work"
    assert not execute(switch,False)[0]
    assert not execute(switch,source="mobile")[0]
    assert not bridge.ROOT.exists()
    assert execute(switch)[0]
    assert bridge.selected("codex")=="work" and bridge.selected("canva")=="default"
    monkeypatch.setenv("OPENAI_API_KEY","testkey")
    env=bridge.environment("codex","work")
    assert "OPENAI_API_KEY" not in env and env["CODEX_HOME"]==str(bridge.profile_dir("codex","work"))
    assert bridge.parse_request("Switch Codex profile to ../bad") is None
    assert execute("Switch Codex account to default")[0]


def test_build(monkeypatch):
    monkeypatch.setattr(bridge,"codex_binary",lambda:"codex.exe")
    monkeypatch.setattr(bridge,"signed_in",lambda *_:True)
    def invoke(command,folder,env,prompt,stop,timeout):
        assert command[-1]=="-" and "workspace-write" in command
        assert "& example" in prompt and "& example" not in str(command)
        return 0
    monkeypatch.setattr(bridge,"invoke",invoke)
    task="Use Codex to build a demo & example"
    assert not execute(task,False)[0]
    assert not execute("Use Codex to fill Password with Example")[0]
    assert not live_projects.ROOT.exists()
    assert not execute(task)[0]
    folder,=live_projects.ROOT.iterdir()
    (folder/"demo.py").write_text("print(4)")
    assert "Runtime tests" in execute("Check Codex build")[1]
    assert execute("Switch Codex profile to lab")[0]
    assert not execute("Check Codex build")[0]


def test_profile_editor(monkeypatch,tmp_path):
    monkeypatch.setattr(bridge,"editor",lambda tool:("code.exe","cli.js"))
    for tool in ("vscode","antigravity"):
        cmd=bridge.editor_command(tool,"studio",tmp_path,True)
        assert "--user-data-dir" in cmd and "chat" not in cmd
        assert "chat" in bridge.editor_command(tool,"default",tmp_path,True)
    assert execute("Switch VS Code profile to studio")[0]
    from backend.live_dispatch import dispatch
    assert not dispatch("Open VS Code")
    assert live_skills.plan("Open VS Code")[0].kind=="builder"


def test_offline_draft():
    from playwright.sync_api import sync_playwright
    from backend.web_draft import draft
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",chromium_sandbox=True)
        page=browser.new_page()
        url=bridge.WEB["canva"]
        html='<textarea placeholder="Describe your design"></textarea>'
        page.route("**/*",lambda route:route.fulfill(body=html,content_type="text/html"))
        assert draft(page,url,"Tea poster",threading.Event())[0]
        html=html.replace("</textarea>","Existing</textarea>")
        assert not draft(page,url,"Replacement",threading.Event())[0]
        assert page.locator("textarea").input_value()=="Existing"
        assert not draft(page,url+"login","Stop",threading.Event())[0]
        browser.close()


def test_static_preview():
    from backend.ide.site_check import inspect_page
    data=b"<title>Test</title><h1>Title</h1><script>document.body.remove()</script>"
    assert inspect_page(data,generated=False)["passed"]
    assert not inspect_page(data+b'<a href="#missing">here</a>')["passed"]



@pytest.mark.parametrize("text,kind",[
    ("Open VS Code and create a Python program that calculates student marks.","marks"),
    ("Open Antigravity and build a student management system","directory_app"),
    ("Create a Python marks calculator in VS Code","marks"),
    ("Create a complete website for books and open it in VS Code","site"),
    ("Open VS Code and debug my Python function.","python_repair"),
    ("Create a Python marks calculator in VS Code.","marks"),
    ("Open VS Code then write a Python function to sort then reverse","python_function"),
])
def test_editor_local_route(text,kind):
    from backend.ide import editor_project
    from backend import presence
    step,=live_skills.plan(text)
    assert step.kind=="editor_project"
    assert editor_project.request(text)[1].kind==kind
    assert presence.needs_confirmation([step],LOCAL)
    with pytest.raises(presence.HTTPException) as remote:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=text))
    assert remote.value.status_code==403


def test_local_handoff(monkeypatch,tmp_path):
    from backend.ide import editor_project
    from backend import presence
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"db")
    monkeypatch.setattr(bridge,"editor",lambda tool:("code.exe","cli.js"))
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    step=live_skills.plan("Open VS Code and create a Python marks calculator")
    assert "declined" in presence.perform(step,LOCAL)
    assert not live_projects.ROOT.exists()
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    visible=[]
    monkeypatch.setattr(editor_project,"windows",lambda *_:iter(visible))
    def fake(command,cwd,env,prompt,*_):
        assert prompt=="" and "chat" not in command and command[-1]==str(cwd/"marks.py")
        assert (cwd/"marks.py").exists()
        visible.append((1,f"marks.py - {cwd.name} - VS Code"))
        return 0
    monkeypatch.setattr(bridge,"invoke",fake)
    msg=presence.perform(step,LOCAL)
    assert "new VS Code window" in msg and "240" in msg
    monkeypatch.setattr(bridge,"editor",lambda *_:None)
    msg=presence.perform(step,LOCAL)
    assert "unavailable" in msg and "240" in msg


def test_existing_window_not_proof(monkeypatch,tmp_path):
    from backend.ide import editor_project
    from types import SimpleNamespace
    monkeypatch.setattr(bridge,"editor",lambda tool:("code.exe","cli.js"))
    file=tmp_path/"marks.py"
    file.write_text("pass")
    monkeypatch.setattr(editor_project,"windows",lambda *_:iter([(1,f"marks.py - {tmp_path.name}")]))
    monkeypatch.setattr(bridge,"invoke",lambda *_:0)
    times=iter([0,1,20])
    monkeypatch.setattr(editor_project,"time",SimpleNamespace(monotonic=lambda:next(times),sleep=lambda *_:None))
    assert not editor_project.open_project("vscode","default",file,lambda:None)[0]

