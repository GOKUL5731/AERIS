"""Live, opt-in QA only. Uses cloud inference, a disposable pairing and one temporary Desktop report."""

if not __debug__:
    raise RuntimeError("This test requires Python assertions.")
import asyncio
import secrets
import time
import uuid
import base64
import subprocess
import imageio_ffmpeg
import aeris_cloud as c
import aeris_devices as d
import aeris_reports as reports
import httpx


async def run():
    key = secrets.token_urlsafe(24)

    async def start():
        event = asyncio.Event()
        t = asyncio.create_task(c.serve(key, event))
        await asyncio.wait_for(event.wait(), 15)
        return t

    async def stop(t):
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        await asyncio.sleep(1)

    before = set(d.registered())
    assert len(before) < 24
    async with httpx.AsyncClient(base_url=c.URL, timeout=10) as probe:
        check = await probe.post(
            "/turn", headers={"Authorization": "Bearer " + key}, json={"text": "test"}
        )
        if check.status_code != 503 or "offline" not in check.text.lower():
            raise RuntimeError("Stop the Windows connector before running this test.")
    t = await start()
    async with httpx.AsyncClient(base_url=c.URL, timeout=25) as client:

        async def post(path, data={}, **kwargs):
            r = await client.post("/" + path, json=data, **kwargs)
            print(path, r.status_code, flush=True)
            return r.json()

        owner = None
        ident = str(int(time.time() * 1000)) + "-" + uuid.uuid4().hex
        text = "Aeris verification sample " + ident
        file = reports.desktop_path() / "Aeris Reports" / ("Aeris-" + ident + ".txt")
        assert not file.exists()
        try:
            assert (await post("pair", headers={"Authorization": "Bearer " + key})).get(
                "paired"
            )
            token = client.cookies.get("__Host-aeris")
            owner = d.fingerprint(token)
            assert owner not in before and owner in d.registered()
            await stop(t)
            assert (await post("session")).get("cloud")
            data = {
                "text": "Add cloud task test radio",
                "requestId": str(int(time.time() * 1000)) + "-" + str(uuid.uuid4()),
            }
            await post("cloud/turn", data)
            assert (await post("cloud/turn", data)).get("duplicate")
            assert (await post("cloud/turn", {"text": "List cloud tasks"}))[
                "reply"
            ].count("test radio") == 1
            answer = await post(
                "cloud/turn", {"text": "What is 7 plus 8? Answer with the number only."}
            )
            print("offline AI", answer.get("model"), str(answer.get("reply"))[:75])
            assert answer.get("reply", "").strip() == "15"
            answer2 = await post(
                "cloud/turn",
                {"text": "In one short sentence, what color is a clear daytime sky?"},
            )
            print("sentence", answer2.get("model"), str(answer2.get("reply"))[:95])
            assert "blue" in answer2.get("reply", "").lower()
            audio = await post(
                "cloud/speak", {"text": "The weather today is warm and sunny."}
            )
            assert audio.get("mp3")
            if audio.get("mp3"):
                pcm = subprocess.run(
                    [
                        imageio_ffmpeg.get_ffmpeg_exe(),
                        "-loglevel",
                        "error",
                        "-i",
                        "pipe:0",
                        "-ar",
                        "16000",
                        "-ac",
                        "1",
                        "-f",
                        "s16le",
                        "pipe:1",
                    ],
                    input=base64.b64decode(audio["mp3"]),
                    stdout=subprocess.PIPE,
                    timeout=10,
                    check=True,
                ).stdout
                transcript = (
                    await post(
                        "cloud/dictate",
                        {"pcm": base64.b64encode(pcm).decode(), "language": "english"},
                    )
                ).get("text", "")
                assert "warm and sunny" in transcript.lower()
            save = {"action": "save", "text": text, "id": ident}
            assert (await post("cloud/reports", save))["reports"][0][
                "status"
            ] == "queued"
            assert not file.exists()
            t = await start()
            for i in range(10):
                await asyncio.sleep(0.5)
                row = (await post("cloud/reports", {"action": "list"}))["reports"][0]
                if row["status"] == "saved":
                    break
            print("receipt", row["status"])
            assert row["status"] == "saved" and file.read_bytes() == text.encode()
            stamp = file.stat().st_mtime_ns
            assert (await post("cloud/reports", save))["reports"][0][
                "status"
            ] == "saved"
            assert file.stat().st_mtime_ns == stamp
        finally:
            if owner and owner not in before:
                try:
                    if t.done():
                        t = await start()
                    await post("forget")
                    denial = await client.post(
                        "/cloud/reports",
                        json={"action": "list"},
                        headers={"Cookie": "__Host-aeris=" + token},
                    )
                    assert denial.status_code == 401
                finally:
                    if owner in d.registered():
                        d.revoke(owner)
            await stop(t)
            if (
                file.exists()
                and reports.plain(file)
                and file.read_bytes() == text.encode()
            ):
                file.unlink()
            assert before == set(d.registered())


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    asyncio.run(run())
