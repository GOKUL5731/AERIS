"""Read only the Windows video session associated with a supported player."""
import asyncio
from dataclasses import dataclass
from hashlib import sha256
import threading
import time

MEDIA_PLAYER = "Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic"


@dataclass(frozen=True)
class Video:
    key: bytes
    playing: bool


async def video_session(manager, app_id):
    # Windows MediaPlaybackType VIDEO=2, UNKNOWN=0. PlaybackStatus PLAYING=4, PAUSED=5.
    # Keep WinRT imports inside the media worker to avoid native speech DLL conflicts.
    PLAYING, PAUSED, VIDEO, UNKNOWN = 4, 5, 2, 0
    matches = [s for s in manager.get_sessions()
               if s.source_app_user_model_id.casefold() == app_id.casefold()]
    if len(matches) != 1:
        return
    session = matches[0]
    info = session.get_playback_info()
    if not info or info.playback_status not in (PLAYING, PAUSED):
        return
    props = await session.try_get_media_properties_async()
    if not props or not props.title.strip():
        return
    kinds = {info.playback_type, props.playback_type} - {None, UNKNOWN}
    if kinds != {VIDEO}:
        return
    return Video(sha256(props.title.strip().encode()).digest(), info.playback_status == PLAYING)


def packaged_player(pid):
    import ctypes
    import win32api

    process = win32api.OpenProcess(0x1000, False, pid)
    try:
        value = ctypes.create_unicode_buffer(256)
        length = ctypes.c_uint(len(value))
        code = ctypes.windll.kernel32.GetApplicationUserModelId(
            ctypes.c_void_p(int(process)), ctypes.byref(length), value
        )
        return code == 0 and value.value.casefold() == MEDIA_PLAYER.casefold()
    finally:
        process.Close()


class Monitor:
    """Keep WinRT calls off the Qt thread and expire readings after a missed poll."""

    def __init__(self):
        self.requested = None
        self.latest = None
        self.worker = None
        self.lock = threading.Lock()

    def lookup(self, target):
        now = time.monotonic()
        with self.lock:
            self.requested = target, now
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=self.run, daemon=True, name="movie-session")
                self.worker.start()
            if self.latest:
                source, stamp, video = self.latest
                if target == source and now - stamp < 1.5:
                    return video

    def run(self):
        import subprocess
        import sys
        from pathlib import Path
        from backend.presence import check_stop

        process = None
        try:
            while True:
                target, requested = self.requested
                if time.monotonic() - requested > 4:
                    return
                check_stop()
                if not packaged_player(target.pid):
                    return
                if process is None:
                    process = subprocess.Popen(
                        [sys.executable, "-I", str(Path(__file__).resolve()), "--poll"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                timeout = threading.Timer(3, process.kill)
                timeout.start()
                try:
                    process.stdin.write(b"?\n")
                    process.stdin.flush()
                    video = decode(process.stdout.readline(80))
                finally:
                    timeout.cancel()
                self.latest = target, time.monotonic(), video
                time.sleep(0.5)
        except Exception:
            return
        finally:
            self.latest = None
            if process:
                process.kill()
                process.wait()
                process.stdin.close()
                process.stdout.close()


def decode(line):
    if line == b"-\n":
        return
    if len(line) != 66 or line[:1] not in (b"0", b"1") or not line.endswith(b"\n"):
        raise ValueError("Invalid player response")
    key = bytes.fromhex(line[1:-1].decode("ascii"))
    if len(key) != 32:
        raise ValueError("Invalid media identifier")
    return Video(key, line.startswith(b"1"))


async def worker():
    import sys
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    manager = await asyncio.wait_for(Manager.request_async(), 2)
    while sys.stdin.buffer.readline(3) == b"?\n":
        video = await asyncio.wait_for(video_session(manager, MEDIA_PLAYER), 1)
        result = str(int(video.playing)) + video.key.hex() if video else "-"
        sys.stdout.buffer.write(result.encode("ascii") + b"\n")
        sys.stdout.buffer.flush()


monitor = Monitor()


if __name__ == "__main__":
    asyncio.run(worker())
