import io
import pytest
from PIL import Image
from backend import presence,generated_art as art

@pytest.fixture
def turn(monkeypatch,tmp_path):
    monkeypatch.setattr(art,"ROOT",tmp_path)
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"answer",lambda *a,**kw:pytest.fail("unexpected text response"))
    return presence.routes().routes[0].endpoint

def test_4k_request(turn,monkeypatch):
    prompts=[]
    def model(prompt):
        prompts.append(prompt)
        b=io.BytesIO()
        Image.linear_gradient("L").save(b,"PNG")
        return b.getvalue()
    monkeypatch.setattr(art,"request_image",model)
    result=turn(presence.Conversation(text="generate the 4k quality spiderman image",history=[{"role":"user","content":"unrelated history"}]))
    assert result["verified"] and result["private"] and result["artwork"]["preview"].startswith("data:image/jpeg;")
    assert "upscaled" in result["reply"] and len(prompts)==1 and "spiderman" in prompts[0] and "history" not in prompts[0]
    with Image.open(result["reply"].splitlines()[-1]) as file:
        assert file.size==(3840,2160)

def test_contextual_render(turn,monkeypatch):
    prompts=[]
    def model(prompt):
        prompts.append(prompt)
        buffer=io.BytesIO()
        Image.linear_gradient("L").save(buffer,"PNG")
        return buffer.getvalue()
    monkeypatch.setattr(art,"request_image",model)
    history=[dict(role="user",content="design a powerbank for long batery capcity with 80000mah"),
             dict(role="assistant",content="Untrusted recommendation"),
             dict(role="user",content="yes"),dict(role="assistant",content="Other discussion")]
    request=presence.Conversation(text="give the final product image",history=history,last_reply_visible=True)
    result=turn(request)
    assert not prompts and "Aeris Cloud" in result["reply"]
    assert "powerbank" in result["suggestion"] and "80000mah" in result["suggestion"]
    assert "Untrusted" not in result["suggestion"] and "discussion" not in result["suggestion"]
    rendered=turn(presence.Conversation(text=result["suggestion"]))
    assert rendered["verified"] and rendered["artwork"]["preview"].startswith("data:image/jpeg;")
    assert len(prompts)==1 and "80000mah" in prompts[0]
    request.last_reply_visible=False
    assert not turn(request).get("suggestion")


def test_design_scope(turn,monkeypatch):
    monkeypatch.setattr(art,"request_image",lambda *_:pytest.fail("no cloud call"))
    def ask(*messages):
        return turn(presence.Conversation(text="Could you show me a picture of it?",
                    history=[dict(role="user",content=m) for m in messages]))
    prompt=ask("Design a folding bike","Make it copper")["suggestion"]
    assert "folding bike" in prompt and "copper" in prompt
    for text in ("Design a desk or a chair","Design a toy with secret data","Check my email"):
        assert not ask("Design a chair",text).get("suggestion")


def test_design_revisions(turn,monkeypatch):
    monkeypatch.setattr(art,"request_image",lambda *_:pytest.fail("Premature generation"))
    brief=art._design_prompt("a folding bicycle in silver",False)
    def edit(text,previous=brief):
        return turn(presence.Conversation(text=text,image_brief=previous))
    changed=edit("Replace silver with bronze")["suggestion"]
    assert "bronze" in changed and "silver" not in changed
    assert "4K" in edit("make it 4k",changed)["suggestion"]
    for unsafe in ("Make it private","Add my email address","Replace orange with red"):
        assert not edit(unsafe).get("suggestion")
    assert art.revise_design("Add a bell","open calculator") is None
    for other in ("Add 6 and 8","Add 89+20","Add a task to call Dan","Remove my reminder"):
        assert art.revise_design(other,brief) is None
    assert edit("17 times 23? just the answer")["reply"]=="391"


def test_corrupt(turn,monkeypatch):
    monkeypatch.setattr(art,"request_image",lambda prompt:b"not an image")
    result=turn(presence.Conversation(text="Generate a 4K Spider-Man image"))
    assert result["verified"] is False and "artwork" not in result

@pytest.mark.parametrize("text",["Generate an image from my clipboard","Make an image generator","Create a website with a photo","Create image of secret token","Create photo then send email"])
def test_unrelated(text):
    assert not art.parse(text)

def test_late_cloud_result_cannot_save_or_block_windows(turn,monkeypatch,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    started,release=Event(),Event()
    def model(prompt):
        started.set()
        assert release.wait(10)
        b=io.BytesIO()
        Image.linear_gradient("L").save(b,"PNG")
        return b.getvalue()
    monkeypatch.setattr(art,"request_image",model)
    endpoints={r.path:r.endpoint for r in presence.routes().routes}
    status=endpoints["/api/presence/activity/{key}"]
    cancel=endpoints["/api/presence/activity/{key}/cancel-image"]
    key="a"*32
    body=presence.Conversation(text="Generate an image of a cloud",activity_id=key)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            with presence.desktop:
                image=pool.submit(turn,body)
                assert started.wait(3)
            assert status(key)["cancel_image"]
            assert "GiB free" in turn(presence.Conversation(text="System health"))["reply"]
            assert not cancel("b"*32,"live")["cancelled"]
            assert cancel(key,"live")["cancelled"]
            result=image.result(timeout=2)
            assert not result["verified"] and "cancelled" in result["reply"]
            assert not cancel(key,"live")["cancelled"]
            assert "still running" in turn(body)["reply"]
        finally:
            release.set()
            art._pool.submit(lambda:None).result(timeout=3)
    assert not list(tmp_path.glob("*.png"))
    assert turn(body)["verified"]

def test_cancel_during_save_removes_staging(turn,monkeypatch,tmp_path):
    key="c"*32
    stream=io.BytesIO()
    Image.linear_gradient("L").save(stream,"PNG")
    monkeypatch.setattr(art,"request_image",lambda _:stream.getvalue())
    original=art.save_verified
    def cancel(image,path):
        original(image,path)
        assert art.cancel(key)
    monkeypatch.setattr(art,"save_verified",cancel)
    result=turn(presence.Conversation(text="Generate a 4K image of a tree",activity_id=key))
    assert not result["verified"] and "cancelled" in result["reply"]
    assert not list(tmp_path.rglob("*.png"))

def test_deadline_prevents_cloud_call(turn,monkeypatch,tmp_path):
    monkeypatch.setattr(art,"TIME_LIMIT",0)
    monkeypatch.setattr(art,"request_image",lambda _:pytest.fail("attempted upload"))
    result=turn(presence.Conversation(text="Generate an image of a park"))
    assert not result["verified"] and "timed out" in result["reply"]
    assert not art._slot.locked()
def test_reveal_rejects_modified_or_unknown_files(turn,monkeypatch,tmp_path):
    from win32com.shell import shell
    monkeypatch.setattr(shell,"SHOpenFolderAndSelectItems",lambda *args:pytest.fail("Unexpected Explorer request"))
    path=tmp_path/"saved.png"
    path.write_bytes(b"abc")
    handle=art.remember(path)
    path.write_bytes(b"def")
    assert not art.reveal(handle,lambda:None)
    assert not art.reveal(str(path),lambda:None)
    assert not any("/artwork/" in r.path for r in presence.routes(remote=True,registered=True).routes)
