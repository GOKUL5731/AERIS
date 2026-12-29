from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import pytest
from fastapi import HTTPException
from backend import service_watch as svc,live_skills,presence,live_watch


def stop():
    pass


@pytest.fixture
def server(tmp_path,monkeypatch):
    monkeypatch.setattr(live_skills,"DB",tmp_path/"events.db")
    monkeypatch.setattr(presence,"DATA",tmp_path/"local")
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected chat"))
    monkeypatch.setattr(live_watch,"enabled",lambda:True)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.calls.append(self.path)
            self.send_response(self.server.code)
            self.send_header("Content-Type",getattr(self.server,"media","application/json"))
            if self.server.code==302:
                self.send_header("Location","/secret")
            self.end_headers()
            self.wfile.write(self.server.body)
        def log_message(self,*args):
            pass
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as http:
        http.calls=[]
        http.code=200
        http.body=b'{"ok":true,"private":"unlogged"}'
        http.endpoint=str(http.server_port)+"/health"
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        try:
            yield http
        finally:
            http.shutdown()
            thread.join(2)


def test_chat_and_changes(server,monkeypatch):
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda *a:prompts.append(a) or True)
    handler=presence.routes().routes[0].endpoint
    def ask(text):
        result=handler(presence.Conversation(text=text))
        assert result["private"]
        return result["reply"]
    port=server.server_port
    assert "HTTP 200" in ask(f"Is my backend on port {port} running?")
    assert "Monitoring" in ask(f"Notify me when my app on localhost:{port}/health fails")
    assert len(prompts)==1 and server.endpoint in str(prompts)
    def tick(t):return svc.tick(stop,lambda:t)
    assert not tick(1) and not tick(2)
    server.code=503
    assert not tick(31)
    assert "down" in tick(61)
    assert not tick(91)
    server.code=200
    assert "recovered" in tick(121)
    assert not tick(151)
    history=ask("Show service history")
    assert "recovered" in history and "HTTP 503" in history and "unlogged" not in history
    assert "Stopped" in ask(f"Stop monitoring port {port}")
    assert not tick(181)
    assert len(server.calls)==7 and len(prompts)==1


def test_contextual_health(server,monkeypatch):
    monkeypatch.setattr(svc,"_contexts",{})
    monkeypatch.setattr(presence,"confirm",lambda *a:pytest.fail("unexpected approval"))
    handler=presence.routes().routes[0].endpoint
    def ask(text,ref="",**kw):
        return handler(presence.Conversation(text=text,service_ref=ref,**kw))
    prompt=ask("Check whether my backend is running.")
    assert prompt["private"] and not prompt["verified"] and "Which port" in prompt["reply"]
    assert not server.calls
    ref=prompt["service_ref"]
    assert "65535" in ask("65536",ref)["reply"]
    assert "Say Aeris" in ask(str(server.server_port),ref,conversation_only=True)["reply"]
    assert not server.calls
    server.code=404
    bad=ask(str(server.server_port),ref)
    assert not bad["verified"] and "health route" in bad["reply"]
    server.code=200
    ok=ask(f"localhost:{server.server_port}/ready",bad["service_ref"])
    assert ok["verified"] and "unlogged" not in str(ok)
    server.code=503
    down=ask("Check again",ok["service_ref"])
    assert not down["verified"] and "503" in down["reply"]
    server.code=200
    assert ask("Is it running now?",down["service_ref"])["verified"]
    assert server.calls==["/health","/ready","/ready","/ready"]
    assert "No active monitors" in svc.manage("service_history","",stop)
    svc._contexts[ref]=(0,server.endpoint)
    assert "expired" in ask("Check again",ref)["reply"]
    assert len(server.calls)==4


@pytest.mark.parametrize("media,body,healthy",[
    ("text/html",b"<html>login</html>",False),
    ("text/plain",b"Not ready\n",False),
    ("text/plain",b"OK",True),
    ("application/health+json",b'{"status":"fail"}',False),
    ("application/json",b'{"status":"UP","ready":"false"}',False),
    ("application/json",b'{"status":"UP"}',True),
    ("application/json",b'false',False),
])
def test_health_payload(server,media,body,healthy):
    server.media,server.body=media,body
    step=live_skills.parse(f"Is my backend running on port {server.server_port}?")
    result=svc.manage(step.kind,step.value,stop)
    assert result.verified is healthy and server.calls==["/health"]
    assert body.decode() not in str(result)


def test_manual_monitored_check(server):
    for path in ("/health","/ready"):
        svc.manage("service_start",str(server.server_port)+path,stop)
    handler=presence.routes().routes[0].endpoint
    server.body=b'{"status":"down"}'
    response=handler(presence.Conversation(text="Is my backend running?"))
    assert "0 of 2 passed" in response["reply"] and not response["verified"]
    server.body=b'{"healthy":true}'
    again=handler(presence.Conversation(text="Check again",service_ref=response["service_ref"]))
    assert "2 of 2 passed" in again["reply"] and again["verified"]
    assert server.calls==["/health","/ready"]*2
    with svc.store() as db:
        assert db.execute("SELECT DISTINCT due,state,failures,checked FROM service_checks").fetchall()==[(0,"pending",0,0)]
    assert live_skills.parse("Check Aeris backend").kind=="backend_status"


def test_rejections_and_cancellation(server,monkeypatch):
    server.code=302
    assert svc.probe(server.endpoint)==(False,"HTTP 302")
    assert server.calls==["/health"]
    server.code=200
    server.body=b'{"status":"unhealthy"}'
    assert not svc.probe(server.endpoint)[0]
    svc.manage("service_start",server.endpoint,stop)
    def cancel(value):
        svc.manage("service_stop",value,stop)
        return False,"down"
    monkeypatch.setattr(svc,"probe",cancel)
    assert not svc.tick(stop)
    assert "No active" in svc.manage("service_history","",stop)
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True,registered=True).routes[0].endpoint(
            presence.Conversation(text=f"Monitor port {server.server_port}"))
    assert exc.value.status_code==403


@pytest.mark.parametrize("text",["monitor port 8000/health?secret=1","monitor port 443/../login",
                                 "monitor 192.168.1.2:3000","monitor localhost:8000 and delete files"])
def test_scope(text):
    assert svc.parse(text) is None

def test_deployments(server,monkeypatch):
    import sys
    from scripts import report_deployment as cli
    assert not svc.report_deployment("portal",1)
    prompts=[]
    monkeypatch.setattr(presence,"confirm",lambda *args:prompts.append(args) or True)
    handler=presence.routes().routes[0].endpoint
    def ask(line):
        return handler(presence.Conversation(text=line))["reply"]
    assert "enabled" in ask("Notify me when a deployment fails.")
    monkeypatch.setattr(sys,"argv",["report_deployment.py","portal","17"])
    cli.main()
    assert svc.report_deployment("portal",0)
    assert "exit 17" in svc.tick(stop)
    assert not svc.tick(stop)
    assert "deployment succeeded" in ask("Show deployment history")
    assert svc.report_deployment("portal",2)
    assert "disabled" in ask("Stop deployment alerts")
    assert not svc.tick(stop)
    assert not svc.report_deployment("portal",9)
    assert len(prompts)==1
    with pytest.raises(ValueError):
        svc.report_deployment("demo\nstop",3)
