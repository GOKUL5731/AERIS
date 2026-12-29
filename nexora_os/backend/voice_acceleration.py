"""One local Whisper subprocess. Keep CUDA libraries and driver failures out of the Windows host."""
import atexit
from contextlib import suppress
import json
import os
from pathlib import Path
import queue
import struct
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
HEADER = struct.Struct("<IB?")
LANGUAGES = ("auto", "english", "tanglish")
MAX_FRAMES = 16_000 * 20
IDLE_SECONDS = 180
# On the 6 GiB RTX 4050, Whisper small INT8/FP16 takes about 380 MiB.
# Leave room for decoding longer speech and the desktop compositor.
MIN_FREE_MIB = 1152


def available():
    if os.name != "nt" or os.getenv("AERIS_ASR_DEVICE", "auto").lower() == "cpu":
        return False
    lib = Path(sys.prefix) / "Lib/site-packages/torch/lib"
    if not all((lib/file).is_file() for file in ("cudnn64_9.dll", "cublas64_12.dll")):
        return False
    return free_mib() >= MIN_FREE_MIB


def free_mib():
    smi = Path(os.environ["SystemRoot"])/"System32/nvidia-smi.exe"
    status = subprocess.run([str(smi), "--id=0", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=2,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return int(status.stdout.strip())


class VoiceWorker:
    def __init__(self):
        self.lock = threading.Lock()
        self.child = None
        self.retry_after = 0
        self.timer = None

    def _close(self, failed=False):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        child, self.child = self.child, None
        if child:
            # A stalled reader can hold the stdin lock. Kill it before closing
            # the pipe so a timeout cannot hang the fallback to CPU.
            if failed and child.poll() is None:
                with suppress(OSError):
                    child.kill()
            with suppress(OSError):
                child.stdin.close()
            try:
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                with suppress(OSError, subprocess.TimeoutExpired):
                    child.kill()
                    child.wait(timeout=2)
            with suppress(OSError):
                child.stdout.close()

    def close(self):
        with self.lock:
            self._close()

    def _expire(self):
        with self.lock:
            if self.timer is threading.current_thread():
                self._close()

    def _exchange(self, packet, *, limit=32768, timeout=10):
        child = self.child
        result = queue.Queue(maxsize=1)

        def transfer():
            try:
                child.stdin.write(packet)
                child.stdin.flush()
                result.put(child.stdout.readline(limit))
            except (OSError,ValueError):
                result.put(b"")

        threading.Thread(target=transfer,daemon=True,name="aeris-asr-io").start()
        reply = json.loads(result.get(timeout=timeout))
        if type(reply) is not str:
            raise ValueError("No transcript")
        return reply

    def _arm(self):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(getattr(self,"idle_seconds",IDLE_SECONDS),self._expire)
        self.timer.daemon = True
        self.timer.start()

    def _ensure(self):
        if self.child is None:
            from backend import model_budget
            if time.monotonic() < self.retry_after:
                return False
            if not model_budget.room(2304) or not available():
                # Chat models may release VRAM between two voice turns.
                self.retry_after = time.monotonic()+8
                return False
            self.child = subprocess.Popen(
                [sys.executable, "-I", "-u", str(Path(__file__).resolve())],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
        return True

    def prepare(self):
        if self.child is not None or time.monotonic() < self.retry_after:
            return
        with self.lock:
            try:
                if self._ensure():
                    self._arm()
            except (OSError,ValueError,subprocess.SubprocessError):
                self.retry_after = time.monotonic()+60
                self._close(failed=True)

    def decode(self, audio, language, short):
        if language not in LANGUAGES or getattr(audio, "ndim", 0) != 1 or not 0 < len(audio) <= MAX_FRAMES:
            return None
        if time.monotonic() < self.retry_after or not self.lock.acquire(blocking=False):
            return None
        try:
            if not self._ensure():
                return None
            raw = audio.astype("<f4",copy=False).tobytes()
            if len(raw) != len(audio)*4:
                raise ValueError("Expected mono audio")
            reply = self._exchange(HEADER.pack(len(audio), LANGUAGES.index(language), short)+raw)
            self._arm()
            return reply
        except (OSError,ValueError,subprocess.SubprocessError,queue.Empty):
            self.retry_after = time.monotonic()+60
            self._close(failed=True)
            return None
        finally:
            self.lock.release()


def run():
    lib = Path(sys.prefix)/"Lib/site-packages/torch/lib"
    os.environ["PATH"] = str(lib)+os.pathsep+os.environ["PATH"]
    sys.path.insert(0,str(ROOT))
    with os.add_dll_directory(str(lib)):
        import numpy as np
        from functools import lru_cache
        from faster_whisper import WhisperModel
        from backend import live_listen

        @lru_cache(maxsize=2)
        def gpu(model=live_listen.MODEL):
            return WhisperModel(str(model), device="cuda", device_index=0, compute_type="int8_float16",
                                local_files_only=True)

        # Load while the user is speaking. On this GPU the tiny model lost
        # wake words on short utterances, so reuse the full multilingual one.
        gpu()
        if (live_listen.BASE_MODEL / "model.bin").is_file():
            with suppress(RuntimeError, OSError, ValueError):
                gpu(live_listen.BASE_MODEL)
        while header := sys.stdin.buffer.read(HEADER.size):
            frames, index, short = HEADER.unpack(header)
            if not 0 < frames <= MAX_FRAMES or index >= len(LANGUAGES):
                break
            raw = sys.stdin.buffer.read(4*frames)
            if len(raw) != 4*frames:
                break
            audio = np.frombuffer(raw,dtype="<f4").copy()
            text = live_listen.recognize(audio,LANGUAGES[index],short,gpu,gpu=True)
            print(json.dumps(text,ensure_ascii=True),flush=True)
            del raw, audio, text


if __name__ == "__main__":
    run()
else:
    worker = VoiceWorker()
    atexit.register(worker.close)
