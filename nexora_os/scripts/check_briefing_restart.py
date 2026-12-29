"""Exercise schedule persistence across real Python processes using only a temporary database."""

from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timedelta
import subprocess
import sys
import asyncio

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))


def phase(directory, stage):
    from backend import briefing_schedule as schedules, live_graphs
    from backend.core.event_bus import EventBus

    bus = EventBus()
    engine = live_graphs.engine(directory, bus, lambda: False)
    now = datetime.now().replace(hour=11, minute=30, second=0, microsecond=0)
    if stage == "create":
        engine.save(
            {
                "name": "PC review",
                "graph": {
                    "nodes": [
                        {"id": "system_health", "type": "system_health"},
                        {
                            "id": "summary",
                            "type": "llm",
                            "data": {"prompt": "Explain PC health in one sentence."},
                        },
                    ],
                    "edges": [{"source": "system_health", "target": "summary"}],
                },
            }
        )
        schedules.configure(
            directory,
            "PC review",
            "daily at 11:30",
            (now - timedelta(minutes=1)).timestamp(),
        )
        assert not asyncio.run(
            schedules.tick(directory, bus, lambda: None, now.timestamp() - 1)
        )
        return
    message = asyncio.run(schedules.tick(directory, bus, lambda: None, now.timestamp()))
    if stage == "run":
        assert message and "ready" in message, message
    else:
        assert message is None
    records = schedules.reports(directory, "PC review")
    assert len(records) == 1
    result = records[0]["result"]
    assert result["ok"] and "Disk space:" in result["outputs"]["system_health"]["text"]
    assert result["outputs"]["summary"]["text"]
    assert len(engine.trace("PC review", result["run_id"])) == 2
    print(stage, result["run_id"], result["outputs"]["summary"]["model"])


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as folder:
            for step in ("create", "run", "reload"):
                subprocess.run(
                    [
                        sys.executable,
                        "-E",
                        "-s",
                        str(Path(__file__).resolve()),
                        folder,
                        step,
                    ],
                    check=True,
                    timeout=220,
                    cwd=root,
                )
        print("PASS three separate processes, one scheduled run")
    else:
        phase(Path(sys.argv[1]), sys.argv[2])
