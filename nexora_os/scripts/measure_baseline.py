"""Measure running Windows Aeris without storing prompts, window names or other user data."""
import json
import math
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import tempfile

import httpx
import psutil

OUT = Path(tempfile.gettempdir()) / "Aeris-QA"
ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"


def sample():
    observations = []
    with httpx.Client(base_url=BASE, trust_env=False, timeout=6) as client:
        version = client.get("/api/runtime/version").raise_for_status().json()
        if version["status"] != "MATCHES_IMPORT_SNAPSHOT":
            raise RuntimeError("The app needs a restart before measuring the current source.")
        app = psutil.Process(version["process_id"])
        if Path(app.cwd()) != ROOT or "aeris_windows.py" not in " ".join(app.cmdline()):
            raise RuntimeError("Expected the installed Windows app.")
        app.cpu_percent()
        for _ in range(12):
            time.sleep(.5)
            start = time.perf_counter()
            metrics = client.get("/api/diagnostics").raise_for_status().json()["metrics"]
            observations.append(dict(ms=round(1000*(time.perf_counter()-start),2),
                cpu=round(app.cpu_percent()/psutil.cpu_count(),2),rss=metrics["process_memory_mb"],
                gpu=metrics["gpu"]))
        end = client.get("/api/runtime/version").raise_for_status().json()
        if end != version:
            raise RuntimeError("Runtime changed during measurement.")
    latency = sorted(r["ms"] for r in observations)
    gpus = {r["gpu"]["sampled_at"]:r["gpu"] for r in observations}
    return dict(measured_utc=datetime.now(timezone.utc).isoformat(),
        runtime=version["status"], requests=len(latency),
        diagnostics_median_ms=round(statistics.median(latency),2),
        diagnostics_p95_ms=latency[math.ceil(.95*len(latency))-1],
        host_mean_cpu_percent=round(statistics.mean(r["cpu"] for r in observations),2),
        host_peak_rss_mib=max(r["rss"] for r in observations),
        system_gpu_samples=list(gpus.values()),
        scope="Windows host process only. Excludes child renderers and model services. GPU is system-wide.")


def audit():
    data = json.loads((OUT/"ui-audit-local.json").read_text(encoding="utf8"))
    expected = {p for p in data["source"]["App.tsx"]["routes"] if p!="*"} | {"/?view=overview"}
    coverage = []
    for w in (390,1440):
        pages = [p for p in data["pages"] if p["width"]==w]
        counts = Counter(c.get("trial","unclassified") for p in pages for c in p["controls"])
        missing = expected - {p["route"] for p in pages}
        coverage.append(dict(width=w,pages=len(pages),missing=sorted(missing),trial=counts,
            activations=sum(c.get("activation")=="clicked" for p in pages for c in p["controls"]),
            issues=[dict(route=p["route"],overflow=p.get("overflow"),errors=len(p["errors"]),
                        blocked=sum(c.get("trial")=="blocked" for c in p["controls"]))
                    for p in pages if p["errors"] or p.get("overflow") or not p.get("content")
                    or any(c.get("trial")=="blocked" for c in p["controls"])]))
    return coverage


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    mode="audit" if "--audit" in sys.argv else "runtime"
    report=audit() if mode=="audit" else sample()
    text=json.dumps(report,indent=2)
    (OUT/("baseline-"+mode+".json")).write_text(text,encoding="utf8")
    print(text)

