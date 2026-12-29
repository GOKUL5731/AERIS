import subprocess
import sys
import time
import webbrowser
import os

import socket
import shutil

if __package__:
    from .backend.runtime_revision import probe_running_revision
else:
    from backend.runtime_revision import probe_running_revision


def wait_until_ready(process, port, *, timeout=30, probe=None):
    probe = probe or probe_running_revision
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        code = process.poll()
        if code is not None:
            raise RuntimeError(f"Backend exited before becoming ready (exit code {code}).")
        status = probe(port)
        if (status.get("status") == "MATCHES_IMPORT_SNAPSHOT"
            and owns_server_process(process.pid, status.get("process_id"))):
            if process.poll() is None:
                return
        time.sleep(0.25)
    raise RuntimeError("Backend readiness timed out; no matching child-process version response was received.")


def owns_server_process(launcher_pid, server_pid):
    if not isinstance(server_pid, int) or isinstance(server_pid, bool):
        return False
    if server_pid == launcher_pid:
        return True
    try:
        import psutil
        return any(parent.pid == launcher_pid for parent in psutil.Process(server_pid).parents())
    except (ImportError, OSError):
        return False
    except Exception:
        return False


def stop_owned_backend(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        # On Windows a refused loopback connect can cost two seconds.
        # An exclusive bind checks the actual address without contacting a service.
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            connection.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:
            connection.bind(("127.0.0.1",port))
        except OSError:
            return False
        return True

def start_local_model():
    if os.environ.get("AERIS_START_OLLAMA", "true").lower() in {"1", "true", "yes"}:
        executable = shutil.which("ollama")
        if executable and port_available(11434):
            try:
                subprocess.Popen([executable, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as exc:
                print(f"Optional Ollama startup failed ({type(exc).__name__}). Continuing with the dashboard.")
        elif not executable:
            print("Optional Ollama runtime was not found; other configured providers remain available.")


def main():
    print("=============================================")

    # The desktop launcher is the local-first entry point. Remote providers
    # remain opt-in through an explicit environment override.
    os.environ.setdefault("AERIS_LOCAL_ONLY", "1")
    os.environ.setdefault("AERIS_PRIVACY_MODE", "LOCAL_ONLY")
    print("   AERIS Cognitive OS — Python Launcher")
    print("=============================================")

    print("\n[1/3] Using configured model providers...")
    start_local_model()

    port = 8000
    if not port_available(port):
        revision = probe_running_revision(port)
        print(f"[INFO] Existing runtime version check: {revision['status']}")
        if revision.get("restart_required") is True:
            print("[WARNING] Python source changed since this backend started. Restart its owning launcher to load the fixes.")
        elif revision["status"] == "VERSION_UNVERIFIED":
            print("[WARNING] This service does not provide a verified runtime version contract; it may be an older backend or another application.")
        print("[ERROR] Port 8000 is in use. Stop the existing service before launching local AERIS.")
        sys.exit(1)
        
    print(f"\n[2/3] Found free port: {port}")
    
    # Start Backend
    print("\n[3/3] Starting FastAPI Backend...")
    backend_cmd = [sys.executable, "-m", "uvicorn", "backend.server:app", "--host", "127.0.0.1", "--port", str(port)]
    
    process = None
    try:
        process = subprocess.Popen(backend_cmd, cwd=os.path.dirname(__file__))
        wait_until_ready(process, port)
        print(f"\nAERIS backend is ready at http://127.0.0.1:{port}")
        print("Keep this window open to keep AERIS running.\n")
        webbrowser.open(f"http://127.0.0.1:{port}")
        return process.wait()
    except KeyboardInterrupt:
        print("\nShutting down AERIS...")
        return 0
    except (OSError, RuntimeError) as exc:
        print(f"[ERROR] {exc}")
        return 1
    finally:
        if process is not None:
            stop_owned_backend(process)

if __name__ == "__main__":
    raise SystemExit(main())
