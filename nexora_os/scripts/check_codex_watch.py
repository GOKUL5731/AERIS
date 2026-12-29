"""Exercise the Windows observer under Codex with real, disposable checks."""
from pathlib import Path
import os
import sys
import tempfile
import subprocess
import time
import shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import build_watch, live_skills, presence


def exercise():
    with tempfile.TemporaryDirectory() as d:
        scratch = Path(d)
        presence.DATA = scratch
        live_skills.DB = scratch / "temp.db"
        presence.confirm = lambda *_: False
        turn = presence.routes().routes[0].endpoint
        def say(command):
            return turn(presence.Conversation(text=command))["reply"]
        assert "watching" in say("Watch Codex Aeris built and report")
        observer = build_watch.Observer()
        def poll():
            message = observer.poll(presence.check_stop)
            if message:
                print(message, flush=True)
        poll()
        def run(args, folder, expected):
            with subprocess.Popen(args, cwd=folder, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW) as child:
                deadline = time.monotonic() + 100
                while child.poll() is None:
                    poll()
                    if time.monotonic() > deadline:
                        child.kill()
                        raise TimeoutError()
                    time.sleep(.25)
                assert child.returncode == expected, child.returncode
            poll()
        try:
            sample = scratch / "test_temporary.py"
            sample.write_text("import time\ndef test_sample():\n    time.sleep(1)\n    assert False\n")
            run([sys.executable, "-m", "pytest", "-q", str(sample)], ROOT, 1)
            assert say("Aeris build status").count("Python tests failed") == 1
            sample.write_text("import time\ndef test_sample():\n    time.sleep(1)\n")
            run([sys.executable, "-m", "pytest", "-q", str(sample)], ROOT, 0)
            assert say("Aeris build status").count("Python tests passed") == 1
            for stage, label in [("check","TypeScript check"), ("build","UI build")]:
                run([shutil.which("npm.cmd"),"run",stage], ROOT/"frontend", 0)
                assert label + " passed" in say("Aeris build status")
            print("Build report after restart", flush=True)
            observer.clear()
            print(say("Report Codex progress"), flush=True)
            assert "Stopped" in say("Stop watching Codex")
            assert "off" in say("Aeris build status")
        finally:
            observer.clear()


if __name__ == "__main__":
    exercise()
