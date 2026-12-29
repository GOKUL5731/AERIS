from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from backend import local_vm as vm, presence


@pytest.fixture
def local(tmp_path,monkeypatch):
    monkeypatch.setattr(vm,"index_path",lambda:tmp_path/"VirtualBox.xml")
    monkeypatch.setattr(vm,"manager_path",lambda:tmp_path/"VBoxManage.exe")
    identity=str(uuid4())
    vm.index_path().write_text(f'<VirtualBox xmlns="http://www.virtualbox.org/"><Global><MachineRegistry>'
                        f'<MachineEntry uuid="{{{identity}}}" src="kali-linux.vbox"/>'
                        '</MachineRegistry></Global></VirtualBox>')
    return identity


@pytest.mark.parametrize("state,label",[("running","running"),("poweroff","powered off"),("paused","paused")])
def test_state(local,tmp_path,monkeypatch,state,label):
    vm.manager_path().touch()
    (tmp_path/"kali-linux.vbox").touch()
    def inspect(args,**kwargs):
        assert args==[str(vm.manager_path()),"showvminfo",local,"--machinereadable"]
        return SimpleNamespace(stdout=f'name="private"\r\nVMState="{state}"\r\n'.encode())
    monkeypatch.setattr(vm.subprocess,"run",inspect)
    result=vm.status(lambda:None)
    assert result["private"] and result["verified"] and label in result["reply"]
    assert "private" not in result["reply"] and local not in result["reply"]


def test_missing_and_remote(local):
    assert "missing" in vm.status(lambda:None)["reply"]
    with pytest.raises(HTTPException) as exc:
        presence.routes(remote=True,registered=True).routes[0].endpoint(presence.Conversation(text="Check Kali Linux VM status"))
    assert exc.value.status_code==403
    assert not vm.matches("Kali VM status and change settings")
    vm.index_path().write_text("<!DOCTYPE x><VirtualBox/>")
    assert not vm.status(lambda:None)["verified"]


def test_registration_unavailable(local,monkeypatch):
    monkeypatch.setattr(vm,"manager_path",lambda:None)
    response=vm.status(lambda:None)
    assert not response["verified"] and "registry" in response["reply"] and ".vbox" in response["reply"]
    assert vm.local_path(r"\\another-pc\share\settings") is None
    assert vm.local_path(r"C:\local\..\outside") is None
