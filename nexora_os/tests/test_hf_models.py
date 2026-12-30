import io
import json
from uuid import uuid4
import httpx
import pytest
from PIL import Image
from backend import generated_art as art, higgsfield_art as hf, live_listen as listen, presence


@pytest.fixture
def turn(monkeypatch,tmp_path):
    monkeypatch.setattr(art,"ROOT",tmp_path)
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected chat"))
    monkeypatch.setattr(art,"request_image",lambda *_:pytest.fail("other provider"))
    monkeypatch.delenv("HF_API_KEY_ID",raising=False)
    monkeypatch.delenv("HF_API_KEY_SECRET",raising=False)
    return presence.routes().routes[0].endpoint


@pytest.fixture
def paid_opt_in(monkeypatch):
    monkeypatch.setenv("AERIS_ZERO_COST_ONLY","0")
    monkeypatch.setenv("AERIS_ALLOW_PAID_USAGE","1")


@pytest.mark.parametrize("zero,allow",[(None,None),("1","1"),("0","0"),("true","0"),("unknown","yes")])
def test_free_only_blocks_estimates_and_generation(turn,monkeypatch,zero,allow):
    for name,value in (("AERIS_ZERO_COST_ONLY",zero),("AERIS_ALLOW_PAID_USAGE",allow)):
        if value is None:
            monkeypatch.delenv(name,raising=False)
        else:
            monkeypatch.setenv(name,value)
    monkeypatch.setattr(hf,"credentials",lambda:pytest.fail("unexpected credential access"))
    monkeypatch.setattr(httpx,"Client",lambda **kw:pytest.fail("unexpected network access"))
    for text in ("Higgsfield status","use Higgsfield to create a photo of a forest"):
        result=turn(presence.Conversation(text=text))
        assert "free-only" in result["reply"] and not result.get("suggestion")
    assert not hf.render(("forest",False),None,None,"",None)["verified"]


@pytest.mark.parametrize("line",["Higsfield status","generate an image of a lake using Higgsfield",
                                "use Higgsfield to generate an image of a lake"])
def test_missing_keys(turn,line,paid_opt_in):
    assert "HF_API_KEY_ID" in turn(presence.Conversation(text=line))["reply"]


@pytest.mark.parametrize("decision",[True,False,"bad","cancel"])
def test_paid_request(turn,monkeypatch,decision,paid_opt_in):
    calls=[]
    request_id=str(uuid4())
    monkeypatch.setenv("HF_API_KEY_ID","test-id")
    monkeypatch.setenv("HF_API_KEY_SECRET","test-secret")
    def send(request):
        assert request.url.host=="api.higgsfield.ai"
        assert request.headers["Authorization"]=="Key test-id:test-secret"
        calls.append(request.url.path)
        if request.method=="POST":
            assert "lake" in json.loads(request.content)["prompt"] and b"history" not in request.content
        if calls==["/estimate/"+hf.MODEL]:
            return httpx.Response(200,json={"usd":"NaN" if decision=="bad" else "0.05"})
        assert decision is True
        if request.method=="POST":
            assert request.headers["Idempotency-Key"]
            return httpx.Response(200,json={"request_id":request_id})
        assert request.url.path==f"/requests/{request_id}/status"
        return httpx.Response(200,json=dict(status="completed",request_id=request_id,images=[dict(url="mock")]))
    client=httpx.Client
    monkeypatch.setattr(httpx,"Client",lambda **kw:client(transport=httpx.MockTransport(send),**kw))
    def approve(source,label):
        assert "0.05" in label and decision!="bad"
        if decision=="cancel":
            art._active.cancelled=True
        return bool(decision)
    monkeypatch.setattr(presence,"confirm",approve)
    buf=io.BytesIO()
    Image.linear_gradient("L").save(buf,"PNG")
    monkeypatch.setattr(hf,"download",lambda url:buf.getvalue())
    result=turn(presence.Conversation(text="Generate an image of a lake using Higgsfield",history=[dict(role="user",content="history")]))
    assert result["verified"] is (decision is True)
    assert len(calls)==(3 if decision is True else 1)
    assert art._active is None and not art._slot.locked()
    if decision is True:
        assert hf.LABEL in result["artwork"]["label"]


@pytest.mark.parametrize("words",["Kai, pause.","Kai, paws.","Kai, open Chrome.","Kai, don't open Chrome.",""])
def test_base_only_accepts_controls(tmp_path,monkeypatch,words):
    from backend import model_budget
    monkeypatch.setattr(model_budget,"remaining",lambda:model_budget.Budget(8192,8192))
    (tmp_path/"model.bin").touch()
    monkeypatch.setattr(listen,"BASE_MODEL",tmp_path)
    monkeypatch.setattr(listen,"decode",lambda audio,lang,short,loader,**kw:loader())
    result=listen.recognize([], "auto",True,lambda path=None:words if path else "rechecked")
    assert result==(words if words=="Kai, pause." else "rechecked")
    assert listen.recognize(range(48000),"auto",True,lambda path=None:words if path else "rechecked")=="rechecked"
    monkeypatch.setattr(model_budget,"remaining",lambda:model_budget.Budget(8192,2600))
    cache=listen.CpuModels()
    monkeypatch.setattr(listen,"_cpu",cache)
    assert listen.recognize([], "auto",True,lambda path=None:words if path else "rechecked")==result
    cache.entries[listen.MODEL]=(object(),0)
    assert listen.recognize([], "auto",True,lambda path=None:words if path else "rechecked")=="rechecked"
    cache.entries.clear()
    monkeypatch.setattr(model_budget,"remaining",lambda:model_budget.Budget(512,510))
    assert not cache.can_try_base()


@pytest.mark.parametrize("words",["மீரா, குரோம் open, பண்ணு.","மீரா, குரும் ஓபன் பண்ணு."])
def test_mixed_speech(words):
    assert listen.interruption_result(words,commands=True)["action"]=="command"
    assert not listen.interruption_result(words+" don't.",commands=True)["action"]
