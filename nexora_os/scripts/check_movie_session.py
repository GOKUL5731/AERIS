"""Play a generated, muted clip through Windows and verify session transitions."""
import asyncio
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

import imageio_ffmpeg
from winrt.windows.foundation import Uri
from winrt.windows.media import MediaPlaybackType
from winrt.windows.media.core import MediaSource
from winrt.windows.media.playback import MediaPlayer
from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.movie_session import Video, decode, video_session


async def check(path):
    manager = await Manager.request_async()
    source = Path(sys.executable).name
    assert all(s.source_app_user_model_id.casefold() != source.casefold()
               for s in manager.get_sessions()), "Existing Python media session"

    # Use the fixture's Windows session ID only in this child process.
    code = (
        "import asyncio,sys;sys.path.insert(0,sys.argv[1]);"
        "from backend import movie_session as m;"
        "m.MEDIA_PLAYER=sys.argv[2];asyncio.run(m.worker())"
    )
    child = subprocess.Popen(
        [sys.executable, "-I", "-c", code, str(Path(__file__).resolve().parents[1]), source],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
    )

    async def expect(label, expected):
        for _ in range(40):
            child.stdin.write(b"?\n")
            child.stdin.flush()
            packet = await asyncio.wait_for(asyncio.to_thread(child.stdout.readline, 80), 4)
            if decode(packet) == expected and await video_session(manager, source) == expected:
                print("PASS", label)
                return
            await asyncio.sleep(0.1)
        raise AssertionError(label)

    player = MediaPlayer()
    try:
        player.is_muted = True
        player.source = MediaSource.create_from_uri(Uri(path.as_uri()))
        player.play()
        await asyncio.sleep(1)
        display = player.system_media_transport_controls.display_updater
        display.type = MediaPlaybackType.VIDEO
        display.video_properties.title = "Aeris silent test"
        display.update()
        first = sha256(b"Aeris silent test").digest()
        await expect("playing", Video(first, True))
        assert await video_session(manager, "Aeris.Unrelated.Test") is None
        player.pause()
        await expect("paused", Video(first, False))
        player.play()
        await expect("resumed", Video(first, True))
        display.video_properties.title = "Aeris next title"
        display.update()
        await expect("title changed", Video(sha256(b"Aeris next title").digest(), True))
    finally:
        player.close()
        try:
            await expect("closed", None)
        finally:
            child.stdin.close()
            child.wait(timeout=5)
            child.stdout.close()
            assert child.returncode == 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "AerisSilentTest.mp4"
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi",
                        "-i", "testsrc2=size=640x360:rate=12", "-t", "24", "-c:v",
                        "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
        asyncio.run(check(path))
