"""Shared disposable records server for API and browser tests."""
from contextlib import contextmanager
import os
import subprocess
import sys
import tempfile
import time


@contextmanager
def running(folder):
    with tempfile.TemporaryFile() as log:
        process=subprocess.Popen([sys.executable,"-I","-S","-B","-u","app.py","--test"],cwd=folder,
            stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            for _ in range(150):
                time.sleep(.05)
                if process.poll() is not None:
                    raise RuntimeError("App exited before readiness")
                if os.fstat(log.fileno()).st_size:
                    log.seek(0)
                    url=log.readline().decode().strip()
                    if url.startswith("http://127.0.0.1:") and "/#" in url:
                        yield url.split("/#")
                        return
            raise TimeoutError("Local app did not become ready")
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=6)
