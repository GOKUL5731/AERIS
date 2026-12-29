"""End-to-end React previews through the local Aeris turn handler."""
import base64
import io
import pytest
from fastapi import HTTPException
from PIL import Image
from backend import live_skills,live_workbench,presence


def ask(text,remote=False):
    endpoint=next(r.endpoint for r in presence.routes(remote=remote).routes if r.path.endswith("/turn"))
    return endpoint(presence.Conversation(text=text))


@pytest.fixture
def app(tmp_path,monkeypatch):
    folder=tmp_path/"Studio"
    src=folder/"src"
    src.mkdir(parents=True)
    (src/"App.tsx").write_text("""import {useState} from 'react'
import './screen.css'
import {title} from './title'
export default function App(){
 const [clicked,setClicked]=useState<boolean>(false)
 return <main><h1>{title}</h1><button onClick={()=>setClicked(true)}>Reserve</button>
 {clicked && <p>Booking confirmed</p>}</main>
}""")
    (src/"title.ts").write_text("export const title:string='Studio bookings'")
    (src/"screen.css").write_text("body{background:#274535;color:white}")
    (folder/"package.json").write_text('{"scripts":{"build":"do-not-execute"}}')
    monkeypatch.setattr(presence,"DATA",tmp_path/"data")
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.db")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:folder)
    assert ask("Remember for my project: verify the booking flow")["verified"]
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda source,label: prompts.append(label) or True)
    return src,prompts


def test_confirmed_click(app):
    src,prompts=app
    result=ask("Test my React app by clicking Reserve and checking for Booking confirmed")
    assert result["verified"] and result["private"] and result["silent"],result["reply"]
    assert len(prompts)==1 and "Reserve" in prompts[0]
    for view,size in zip(result["react_previews"],[(1366,800),(390,844)],strict=True):
        im=Image.open(io.BytesIO(base64.b64decode(view["image"])))
        assert im.size==size and view["controls"]==1
        assert max(abs(a-b) for a,b in zip(im.getpixel((250,500)),(39,69,53)))<5


def test_failure_evidence(app):
    src,_=app
    (src/"screen.css").write_text("body{width:900px}")
    result=ask("Preview my React app")
    assert not result["verified"] and not result["react_previews"][0]["issues"]
    assert "overflow" in result["reply"]
    (src/"App.tsx").write_text("export default function App(){throw Error('bad')}")
    result=ask("Render my React project")
    assert not result["verified"] and "runtime error" in result["reply"]
    (src/"App.tsx").write_text("import 'missing-package';export default function App(){return null}")
    result=ask("Preview my React app")
    assert not result["verified"] and "Unsupported import" in result["reply"]


def test_permission_and_changed_source(app,monkeypatch):
    src,prompts=app
    with pytest.raises(HTTPException) as error:
        ask("Preview my React app",True)
    assert error.value.status_code==403 and not prompts
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    assert "Cancelled" in ask("Preview my React app")["reply"]
    def change(*_):
        (src/"screen.css").write_text("body{color:red}")
        return True
    monkeypatch.setattr(presence,"confirm",change)
    result=ask("Preview my React app")
    assert not result["verified"] and "changed" in result["reply"]


def test_no_false_click_or_network_success(app):
    src,_=app
    result=ask("Test my React app by clicking Reserve and checking for Studio bookings")
    assert not result["verified"] and "already visible" in result["reply"]
    (src/"App.tsx").write_text("""fetch('https://example.invalid/').catch(()=>{})
export default function App(){return <main>Request sent</main>}""")
    result=ask("Preview my React app")
    assert not result["verified"] and "console error" in result["reply"],result["reply"]


def test_jsx_main(app):
    src,_=app
    (src/"main.jsx").write_text("""import {createRoot} from 'react-dom/client'
createRoot(document.getElementById('root')).render(<button>View projects</button>)""")
    result=ask("Preview my React project in Edge")
    assert result["verified"] and "main.jsx" in result["reply"],result["reply"]
    assert all(view["controls"]==1 for view in result["react_previews"])


@pytest.fixture
def form(app):
    src,prompts=app
    (src/"App.tsx").write_text("""import {useState} from 'react'
export default function App(){
 const [saved,setSaved]=useState('')
 const [name,setName]=useState('')
 return <form onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget)
 if(data.get('terms') && data.get('slot')==='am')setSaved('Booked for '+name)}}>
 <label>Full name<input required value={name} onChange={e=>setName(e.target.value)}/></label>
 <label>Session<select name="slot"><option value="pm">Evening</option><option value="am">Morning</option></select></label>
 <label><input name="terms" type="checkbox"/>Accept terms</label>
 <p>{name}</p><button>Reserve</button><output>{saved}</output></form>
}""")
    return src,prompts


def test_form_flow(form):
    _,prompts=form
    result=ask('Test my React app by entering "Ada Lee" in "Full name", selecting Morning from Session, checking Accept terms, then clicking Reserve and checking for "Booked for Ada Lee"')
    assert result["verified"] and result["private"] and result["silent"],result["reply"]
    assert all(v["completed"]==3 for v in result["react_previews"])
    assert len(prompts)==1 and "Ada Lee" in prompts[0] and "Morning" in prompts[0]


def test_form_errors(form):
    result=ask("Test my React app by entering Ada in Full name, clicking Reserve and checking for Ada")
    assert not result["verified"] and "already visible" in result["reply"],result["reply"]
    result=ask("Test my React app by entering Ada in Missing, clicking Reserve and checking for Saved")
    assert not result["verified"] and "field Missing" in result["reply"],result["reply"]


def test_scenario_parser():
    import json
    command='Test my React app by filling Notes with "One, then click Two", unchecking "Auto save", clicking Save and checking for "Done!"'
    step,=live_skills.plan(command)
    assert step.kind=="react_preview"
    assert json.loads(step.value)["fields"]==[
        {"action":"enter","label":"Notes","value":"One, then click Two"},
        {"action":"uncheck","label":"Auto save","value":""}]
    with pytest.raises(ValueError):
        live_skills.plan("Test my React app by entering A in Name, entering B in Name, clicking Add and verifying Done")


def test_external_submit_blocked(app):
    src,_=app
    (src/"App.tsx").write_text("""export default function App(){
     return <form action="https://example.invalid/post" method="post">
       <label>Guest<input name="guest"/></label><button>Send</button>
     </form>}""")
    result=ask("Test my React app by entering Sample in Guest, clicking Send and checking for Success")
    assert not result["verified"] and "console error" in result["reply"],result["reply"]
    for view in result["react_previews"]:
        assert view["form"]["inputs"][0]["name"]=="Guest"
        assert view["form"]["buttons"]==["Send"]


def test_rerun_after_restart_and_forget(app):
    import subprocess
    import sys
    from pathlib import Path
    import json
    src,prompts=app
    (src/"screen.css").write_text("body{width:900px}")
    first=ask("Test my React app by clicking Reserve and checking for Booking confirmed")
    assert not first["verified"] and "overflow" in first["reply"],first["reply"]
    token=first["react_replay"]
    assert b"Booking confirmed" not in live_skills.DB.read_bytes()
    resumed=ask("Resume my previous project")
    assert "390 px failed" in resumed["reply"] and "overflow" in resumed["reply"]
    assert resumed["react_replay"]==token
    (src/"screen.css").write_text("body{max-width:900px}")
    assert "Source changed" in ask("Continue my previous project")["reply"]
    script="""from backend import live_skills,presence
import sys,json
from pathlib import Path
live_skills.DB=Path(sys.argv[1])
presence.DATA=live_skills.DB.parent/"data"
presence.confirm=lambda source,message: "Booking confirmed" in message and "encrypted" in message
turn=next(r.endpoint for r in presence.routes().routes if r.path.endswith("/turn"))
result=turn(presence.Conversation(text="Rerun my React test"))
print(json.dumps([result["verified"],result["reply"]]))
"""
    raw=subprocess.check_output([sys.executable,"-c",script,str(live_skills.DB)],
        cwd=Path(__file__).resolve().parents[1],text=True,timeout=55)
    ok,reply=json.loads(raw.splitlines()[-1])
    assert ok and "390 px now passes" in reply and "sources changed" in reply,reply
    assert "390 px passed" in ask("Resume my last project")["reply"]
    assert not ask("Forget my React test #"+token)["verified"]
    assert not ask("Rerun my React test #"+token)["verified"]
    assert ask("Forget my React test")["verified"]
    assert "no saved" in ask("Rerun my React test")["reply"]
    assert "verify the booking flow" in ask("Resume my last project")["reply"]


def test_replay_build_failure_and_project_boundary(app,monkeypatch):
    src,prompts=app
    original=(src/"App.tsx").read_text()
    (src/"App.tsx").write_text("export default function App( {")
    failed=ask("Test my React app by clicking Reserve and checking for Booking confirmed")
    assert "react_replay" in failed and not failed["verified"],failed
    assert "build failed" in ask("Resume my last project")["reply"]
    other=src.parent.parent/"Other"
    other.mkdir()
    (other/"App.tsx").write_text(original)
    monkeypatch.setattr(live_workbench,"picker",lambda *_:other)
    assert ask("Remember for my project: different app")["verified"]
    assert "no saved" in ask("Rerun my React test")["reply"]
    assert len(prompts)==1
    assert ask("Resume project Studio")["verified"]
    (src/"App.tsx").write_text(original)
    result=ask("Retry my last React interaction")
    assert result["verified"] and "button and result verified" in result["reply"],result["reply"]
    with pytest.raises(HTTPException) as err:
        ask("Rerun my React test",True)
    assert err.value.status_code==403
