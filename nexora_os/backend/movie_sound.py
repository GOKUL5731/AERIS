"""Per-movie audio consent and bounded in-memory PCM. Never opens a microphone."""

from collections import deque
from pathlib import Path
import subprocess
import threading
import time

HELPER = Path(__file__).with_name("movie_audio.exe")
BYTES_PER_SECOND = 32000
WINDOW = 12


class MovieSound:
    def __init__(self):
        self.lock = threading.RLock()
        self.player = None
        self.child = None
        self.data = deque(maxlen=WINDOW * 10)
        self.generation = object()
        self.failed = False
        self.retry_after = 0

    def allow(self, player):
        with self.lock:
            self.clear()
            self.player = player

    def pause(self):
        with self.lock:
            process, self.child = self.child, None
            if process is not None and process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    pass

    def clear(self):
        with self.lock:
            self.pause()
            self.player = None
            self.data.clear()
            self.generation = object()
            self.failed = False
            self.retry_after = 0

    def refresh(self, player, foreground):
        with self.lock:
            if self.player is None:
                return
            if player != self.player:
                self.clear()
                return
            now = time.monotonic()
            while self.data and now - self.data[0][0] > WINDOW:
                self.data.popleft()
            if not foreground:
                self.pause()
                return
            if self.child is not None or now < self.retry_after or self.failed:
                return
            try:
                proc = subprocess.Popen(
                    [str(HELPER), str(player.pid), str(player.hwnd)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    bufsize=0,
                )
            except OSError:
                self.failed = True
                return
            self.child = proc
            threading.Thread(target=self._read, args=(proc,), daemon=True).start()

    def _read(self, proc):
        try:
            with proc.stdout as pipe:
                pending = bytearray()
                while True:
                    block = pipe.read(3200 - len(pending))
                    if not block:
                        break
                    pending.extend(block)
                    with self.lock:
                        if proc is not self.child:
                            return
                        if len(pending) == 3200:
                            self.data.append((time.monotonic(), bytes(pending)))
                            pending.clear()
        finally:
            if proc.poll() is None:
                try:
                    proc.wait(0.3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            with self.lock:
                if self.child is proc:
                    self.child = None
                    self.failed = proc.returncode not in (0, 6)
                    self.retry_after = time.monotonic() + 1

    def recently_audible(self):
        """Avoid reacting over ongoing dialogue or music in a visually still shot."""
        with self.lock:
            if not self.player:
                return False
            now = time.monotonic()
            chunks = [packet for stamp, packet in self.data if now - stamp < 1.4]
        return any(
            any(abs(value) > 550 for value in memoryview(packet).cast("h"))
            for packet in chunks
        )

    def latest(self, player, stop):
        from backend.live_listen import transcribe
        import numpy as np

        with self.lock:
            if self.player != player:
                return
            generation = self.generation
            now = time.monotonic()
            raw = b"".join(
                chunk for stamp, chunk in self.data if 0 <= now - stamp <= WINDOW
            )
        if len(raw) < BYTES_PER_SECOND:
            return
        stop()
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
        if np.max(np.abs(samples)) < 0.012:
            return
        try:
            text = transcribe(samples)
        except (OSError, RuntimeError, ValueError, ImportError):
            return
        stop()
        with self.lock:
            if self.generation is generation and text:
                return " ".join(text.split())[-360:]
