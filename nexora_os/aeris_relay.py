"""One revocable Cloudflare session per hour, independent of the window."""
import asyncio
import secrets
import threading
import time


async def reconnect(connect, publish, lifetime=3600, retry=2):
    while True:
        key = secrets.token_urlsafe(24)
        expires = time.time() + lifetime

        class Ready:
            def rotate(self, new_key):
                nonlocal key
                key = new_key
                self.set()

            def set(self):
                publish("Connected", key, expires)

        delay = retry
        while time.time() < expires:
            publish("Connecting", "", 0)
            try:
                await asyncio.wait_for(connect(key, Ready()), expires - time.time())
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            publish("Reconnecting", "", 0)
            await asyncio.sleep(max(0, min(delay, expires - time.time())))
            delay = min(60, delay * 2)


class Relay:
    def __init__(self):
        self.state = ("Off", "", 0)
        self.stop = threading.Event()
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        try:
            from aeris_cloud import SECRET, serve
            if not SECRET.exists():
                self.state = ("Setup required", "", 0)
                return
            asyncio.run(self.monitor(serve))
        except Exception:
            self.state = ("Unavailable", "", 0)

    def publish(self, status, key, expires):
        if not self.stop.is_set():
            self.state = status, key, expires

    async def monitor(self, serve):
        task = asyncio.create_task(reconnect(serve, self.publish))
        while not self.stop.is_set() and not task.done():
            await asyncio.sleep(.15)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.state = ("Off", "", 0)

    def close(self):
        self.stop.set()
        self.state = ("Off", "", 0)
        if self.thread:
            self.thread.join(4)

