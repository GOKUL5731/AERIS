from concurrent.futures import ThreadPoolExecutor
from backend.core import hardware
import pytest

@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(hardware, "_gpu_reading", None)
    monkeypatch.setattr(hardware, "_next_sample", 0)


def test_stable_sample(monkeypatch):
    seen=[]
    def read():
        seen.append(True)
        return {"devices":[{"name":"NVIDIA","memory_total_mb":6144,"memory_free_mb":256,
                            "utilization_percent":0}]}
    monkeypatch.setattr(hardware, "_nvidia_snapshot", read)
    with ThreadPoolExecutor(5) as pool:
        results=list(pool.map(lambda _: hardware.gpu_metrics(), range(10)))
    assert len(seen)==1
    assert all(r["available"] and r["utilization"]==0 and r["memory_free_mib"]==256 for r in results)
    results[0]["name"]="altered"
    assert hardware.gpu_metrics()["name"]=="NVIDIA"


def test_failed_refresh(monkeypatch):
    monkeypatch.setattr(hardware,"_nvidia_snapshot",lambda:{"available":False,"reason":"private"})
    sample=hardware.gpu_metrics()
    assert not sample["available"] and sample["utilization"] is None
    assert sample["name"] is None and "reason" not in sample

