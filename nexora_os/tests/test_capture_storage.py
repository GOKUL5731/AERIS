"""All camera and desktop inputs are synthetic."""
import asyncio
from types import SimpleNamespace as NS

import numpy as np
from PIL import Image
import pytest

from backend.computer.agent import ComputerUseAgent
from backend.vision import engine


@pytest.fixture
def vision(tmp_path,monkeypatch):
    obj=object.__new__(engine.VisionEngine)
    obj.captures=tmp_path
    obj._sync=lambda _:None
    obj._ocr=lambda _:"test"
    obj._objects=obj._faces=lambda _:[]
    obj.camera=NS(read=lambda:(True,np.zeros((8,8,3),dtype=np.uint8)))
    class Screen:
        monitors=[None,{}]
        def __enter__(self):return self
        def __exit__(self,*_):pass
        def grab(self,monitor):return NS(size=(8,8),bgra=bytes(256))
    monkeypatch.setattr(engine.mss,"mss",Screen)
    monkeypatch.setattr(engine,"time",NS(time=lambda:1000))
    return obj


@pytest.mark.parametrize("kind",["screen","webcam"])
def test_same_second_never_overwrites(vision,kind):
    save=vision._capture if kind=="webcam" else lambda:vision._screen(False)
    first,second=save(),save()
    assert first["ok"] and second["ok"]
    assert first["path"]!=second["path"]
    for item in (first,second):
        with Image.open(item["path"]) as im:
            assert im.size==(8,8)
            im.verify()


def test_agent_observes_without_persisting(vision,tmp_path):
    agent=ComputerUseAgent(None,vision=vision)
    asyncio.run(agent.observe(include_screen=True))
    assert agent.world.last_observation["screen"]["ocr_text"]=="test"
    assert not list(tmp_path.iterdir())


def test_failed_observation_is_not_evidence(vision,monkeypatch):
    monkeypatch.setattr(engine.mss,"mss",lambda:1/0)
    agent=ComputerUseAgent(None,vision=vision)
    asyncio.run(agent.observe(include_screen=True))
    assert "screen_ocr" not in agent.world.last_observation["channels"]
    assert agent.world.last_observation.get("screen_error")


def test_camera_failed_save(vision):
    vision.captures=vision.captures/"missing"
    result=vision._capture()
    assert not result["ok"] and "path" not in result
