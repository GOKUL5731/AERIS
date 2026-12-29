"""Windows-only outbound connector for the paired Aeris mobile page."""
import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import aeris_devices as devices
import httpx
import win32crypt
from websockets.asyncio.client import connect
from companion_bridge import create_bridge

ROOT = Path(__file__).resolve().parent
URL = "https://aeris-paired.antique-bagel.workers.dev"
SECRET = Path(os.environ["LOCALAPPDATA"]) / "Aeris" / "connector.bin"


def provision():
    credential = secrets.token_urlsafe(48)
    SECRET.parent.mkdir(exist_ok=True, parents=True)
    sealed = win32crypt.CryptProtectData(credential.encode(), "Aeris relay", None, None, None, 1)
    subprocess.run([str(ROOT / "cloud/node_modules/.bin/wrangler.cmd"), "secret", "put",
                    "CONNECTOR", "-c", "companion/wrangler.jsonc"], cwd=ROOT / "cloud",
                   input=credential.encode(), check=True)
    SECRET.write_bytes(sealed)


async def serve(key, ready=None):
    from backend.window_share import sharing
    sharing.stop()
    pairing_code = key
    secret = win32crypt.CryptUnprotectData(SECRET.read_bytes(), None, None, None, 1)[1].decode()
    headers = {"Authorization": "Bearer " + secret, "X-Pair": hashlib.sha256(key.encode()).hexdigest()}
    current_devices = devices.registered()
    headers["X-Devices"] = ",".join(current_devices)
    headers["X-Device-Expires"] = ",".join(str(int(row["expires"])) for row in current_devices.values())
    headers["X-Device-Version"] = "1"
    headers["X-Report-Version"] = "3"
    transport = httpx.ASGITransport(app=create_bridge(key), raise_app_exceptions=False)
    trusted = httpx.ASGITransport(app=create_bridge(key, registered=True), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=trusted, base_url="http://127.0.0.1") as registered, \
            httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as local, \
            connect("wss"+URL[5:]+"/connect", additional_headers=headers, proxy=None,
                    max_size=600000, ping_interval=25, close_timeout=3) as socket:
        if ready:
            ready.set()
        else:
            print("Open", URL, "on your other device.\nPrivate key for one hour:", key,
                  "\nKeep this window open. Ctrl+C disconnects the companion.", flush=True)
        async for raw in socket:
            msg = json.loads(raw)
            status, body = 400, {"detail": "Invalid request"}
            valid = secrets.compare_digest(str(msg.get("key", "")).encode(), pairing_code.encode())
            device = msg.get("device", "")
            op = msg.get("op", "turn")
            if op == "report":
                from aeris_reports import handle
                outcome = await asyncio.to_thread(handle, msg)
                await socket.send(json.dumps({"op":"report-result","id":msg["id"],
                    "owner":msg["owner"],"claim":msg["claim"],"body":outcome}))
                continue
            if op == "pair" and valid:
                try:
                    token = devices.register(msg.get("label", "Browser"))
                    pairing_code = secrets.token_urlsafe(24)
                    status, body = 200, {"token": token, "next": devices.fingerprint(pairing_code)}
                    if hasattr(ready, "rotate"):
                        ready.rotate(pairing_code)
                    elif ready is None:
                        print("Registered. Next private pairing code:", pairing_code, flush=True)
                except ValueError as exc:
                    status, body = 409, {"detail":str(exc)}
            elif op == "forget" and devices.accepts(device):
                devices.revoke(devices.fingerprint(device))
                status, body = 200, {"removed": True}
            elif op in ("dictate", "speak") and devices.accepts(device):
                from backend.mobile_voice import handle
                status, body = await asyncio.to_thread(handle, op, msg["body"])
            elif op == "devices" and devices.accepts(device):
                from backend.presence import check_stop, HTTPException
                try:
                    check_stop()
                    status, body = devices.sync(device, json.loads(msg["body"]))
                except HTTPException:
                    status, body = 423, {"detail":"Emergency stop is active."}
                except (ValueError, KeyError, TypeError):
                    status, body = 400, {"detail":"Invalid device request."}
            elif op == "table" and devices.accepts(device):
                from backend.table_questions import handle_phone
                status, body = await asyncio.to_thread(handle_phone, device, msg.get("body",""))
            elif op == "screen" and devices.accepts(device):
                from backend.window_share import handle
                status, body = await asyncio.to_thread(handle, device, msg.get("body",""))
            elif op == "monitor" and devices.accepts(device):
                from backend.presence import check_stop, HTTPException
                try:
                    check_stop()
                    status, body = 200, devices.monitor()
                except HTTPException:
                    status, body = 423, {"detail": "Monitoring paused by emergency stop."}
            elif op == "session" and devices.accepts(device):
                status, body = 200, {"paired": True}
            elif op == "turn" and (valid or devices.accepts(device)):
                from contextlib import nullcontext
                from backend.drawing_revision import phone_session
                client = local if valid else registered
                with nullcontext() if valid else phone_session(devices.fingerprint(device)):
                    response = await client.post("/api/presence/turn", content=msg["body"].encode(),
                        headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
                status = response.status_code
                body = response.json() if status==200 else {"detail": "PC declined or could not process this request"}
            else:
                status, body = 401, {"detail": "Pair this browser with your PC."}
            await socket.send(json.dumps({"id":msg["id"],"status":status,"body":body}))


if __name__ == "__main__":
    if sys.argv[1:] == ["--provision"]:
        provision()
    elif not SECRET.exists():
        sys.exit("Provision this Windows account first. See docs/AERIS_LIVE.md.")
    else:
        try:
            asyncio.run(asyncio.wait_for(serve(secrets.token_urlsafe(24)),3600))
        except (TimeoutError,KeyboardInterrupt):
            print("Session stopped.")
        except Exception as exc:
            sys.exit(f"Relay disconnected ({type(exc).__name__}). Restart Aeris Cloud to reconnect.")

