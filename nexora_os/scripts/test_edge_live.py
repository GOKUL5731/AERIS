"""Opt-in real Notepad acceptance; only writes a newly created test document."""
from __future__ import annotations

import json
import argparse
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nexora_os import edge_agent
from nexora_os.visible_controls import VisibleControls


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cloud", default="")
    args = parser.parse_args()
    directory = Path(tempfile.mkdtemp(prefix="aeris-acceptance-"))
    target = f"AERIS Acceptance {uuid.uuid4().hex[:8]}"
    document = directory / f"{target}.txt"
    document.write_text("", encoding="utf-8")
    subprocess.Popen(["notepad.exe", str(document)])
    runtime = VisibleControls()
    deadline = time.monotonic() + 15
    while True:
        try:
            runtime.window(target)
            break
        except ValueError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.5)
    results = []
    if args.cloud:
        session = f"acceptance-{uuid.uuid4()}"
        for command in [f"focus {target}", 'type "AERIS CLOUD LIVE TEST"', "make it bigger", "move the mouse to File and click it"]:
            queued = edge_agent.post_json(args.cloud, "/api/commands", {"input": command, "session_id": session})
            task_id = queued["task_id"]
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                result = edge_agent.get_json(args.cloud, f"/api/tasks/{task_id}")["task"]
                if result["status"] in {"SUCCESS", "FAILED", "BLOCKED"}:
                    break
                time.sleep(1)
            results.append(result)
            print(json.dumps(result), flush=True)
            if result["status"] != "SUCCESS":
                break
        report = {"fixture": str(document), "results": results, "passed": len(results) == 4 and all(r["status"] == "SUCCESS" for r in results)}
        destination = Path(__file__).resolve().parents[1] / "data" / "edge_runtime" / "cloud_acceptance.json"
        destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 0 if report["passed"] else 1
    for command, actions in [
        ("write AERIS LIVE TEST", [{"type": "keyboard.type", "target": target, "text": "AERIS LIVE TEST"}]),
        ("make it bigger", [{"type": "window.maximize", "target": target}]),
        ("move the mouse to File and click it", [{"type": "visual.autonomous", "target": target,
                                                "command": "move the mouse to File and click it"}]),
    ]:
        result = edge_agent.execute_task({"task_id": f"acceptance-{uuid.uuid4()}", "command": command, "actions": actions})
        results.append(result)
        print(json.dumps({"command": command, "ok": result["ok"], "results": result["results"]}), flush=True)
        if not result["ok"]:
            break
    report = {"fixture": str(document), "results": results, "passed": len(results) == 3 and all(r["ok"] for r in results)}
    destination = Path(__file__).resolve().parents[1] / "data" / "edge_runtime" / "live_acceptance.json"
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Acceptance report: {destination}", flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
