"""Android TV Remote pairing and local control. Certificates are sealed per Windows user."""
import asyncio
import ipaddress
import json
import os
import re
import tempfile
from pathlib import Path


def folder():
    return Path(os.environ["LOCALAPPDATA"]) / "Aeris" / "home"


def store(name, data):
    import win32crypt
    path = folder() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    sealed = win32crypt.CryptProtectData(json.dumps(data).encode(), "Aeris home", None, None, None, 1)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(sealed)
    os.replace(f.name, path)


def load(name):
    import win32crypt
    raw = (folder() / name).read_bytes()
    return json.loads(win32crypt.CryptUnprotectData(raw, None, None, None, 1)[1])


def resolve(name):
    from zeroconf import Zeroconf, IPVersion
    service = "_androidtvremote2._tcp.local."
    with Zeroconf(ip_version=IPVersion.V4Only) as zc:
        info = zc.get_service_info(service, name + "." + service, timeout=4000)
        if info and info.port == 6466:
            for value in info.parsed_addresses():
                ip = ipaddress.ip_address(value)
                if ip.is_private and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified):
                    return value
    raise ConnectionError("TV not found")


def client(root, host, app_status=False):
    from androidtvremote2 import AndroidTVRemote
    return AndroidTVRemote("Aeris", str(root/"tv.pem"), str(root/"tv.key"), host,
                           enable_ime=app_status, enable_voice=False)


async def pair(name, ask):
    host = await asyncio.to_thread(resolve, name)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tv = client(root, host)
        try:
            await tv.async_generate_cert_if_missing()
            await asyncio.wait_for(tv.async_start_pairing(), 12)
            code = await asyncio.wait_for(ask(), 110)
            if not code:
                return False
            await asyncio.wait_for(tv.async_finish_pairing(code), 12)
            await asyncio.wait_for(tv.async_connect(), 10)
            store("tv.dat", dict(name=name, host=host, cert=(root/"tv.pem").read_text(),
                                 key=(root/"tv.key").read_text()))
            return True
        finally:
            tv.disconnect()


async def pairing_window(name):
    import tkinter as tk
    from tkinter import ttk
    win = tk.Tk()
    win.title("Aeris  •  Connect TV")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    body = ttk.Frame(win, padding=24)
    body.pack()
    ttk.Label(body, text="Pair " + name, font=("Segoe UI", 15, "bold")).pack(anchor="w")
    status = tk.StringVar(value="Connecting to your TV…")
    ttk.Label(body, textvariable=status, wraplength=370, width=52).pack(pady=12, anchor="w")
    entry = ttk.Entry(body, font=("Consolas", 16), width=12, justify="center", show="•")
    entry.pack()
    event = asyncio.Event()
    button = ttk.Button(body, text="Pair TV", command=event.set, state="disabled")
    button.pack(pady=(16,0))
    closed = False
    def close():
        nonlocal closed
        closed = True
    win.protocol("WM_DELETE_WINDOW", close)
    async def ask():
        button.configure(state="normal")
        entry.focus_force()
        win.bind("<Return>", lambda _: event.set())
        status.set("Enter the six characters shown on your TV here. Keep the code out of chat.")
        while True:
            await event.wait()
            event.clear()
            code = entry.get().strip().upper()
            if re.fullmatch("[0-9A-F]{6}", code):
                entry.delete(0, "end")
                button.configure(state="disabled")
                status.set("Verifying the TV connection…")
                return code
            status.set("Use six characters, 0–9 or A–F.")
    job = asyncio.create_task(pair(name, ask))
    try:
        while not closed and not job.done():
            win.update()
            await asyncio.sleep(.04)
        if closed:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            return
        try:
            await job
            status.set("TV paired. Try “TV status” in Aeris.")
            print("TV paired", flush=True)
        except Exception as exc:
            print("Pairing failed", type(exc).__name__, flush=True)
            status.set("Pairing failed. Check the TV is on the same Wi-Fi and choose Pair TV again.")
        entry.pack_forget()
        button.configure(text="Close", state="normal", command=close)
        for _ in range(200):
            if closed:
                break
            win.update()
            await asyncio.sleep(.05)
    finally:
        win.destroy()


KEYS = {
    "home":"HOME", "back":"BACK", "select":"DPAD_CENTER", "ok":"DPAD_CENTER",
    "up":"DPAD_UP", "down":"DPAD_DOWN", "left":"DPAD_LEFT", "right":"DPAD_RIGHT",
    "volume up":"VOLUME_UP", "volume down":"VOLUME_DOWN", "pause":"MEDIA_PAUSE",
    "play":"MEDIA_PLAY", "resume":"MEDIA_PLAY", "next channel":"CHANNEL_UP",
    "previous channel":"CHANNEL_DOWN", "channel up":"CHANNEL_UP", "channel down":"CHANNEL_DOWN",
    "next":"MEDIA_NEXT", "previous":"MEDIA_PREVIOUS", "rewind":"MEDIA_REWIND",
    "fast forward":"MEDIA_FAST_FORWARD", "off":"SLEEP", "on":"WAKEUP",
    "mute":"VOLUME_MUTE", "unmute":"VOLUME_MUTE",
    "play pause":"MEDIA_PLAY_PAUSE", "stop":"MEDIA_STOP", "live tv":"TV",
    "input":"TV_INPUT", "settings":"SETTINGS", "menu":"MENU", "guide":"GUIDE",
    "info":"INFO", "search":"SEARCH", "apps":"ALL_APPS", "recent apps":"APP_SWITCH",
    "last channel":"LAST_CHANNEL", "subtitles":"CAPTIONS", "audio track":"MEDIA_AUDIO_TRACK",
    "page up":"PAGE_UP", "page down":"PAGE_DOWN", "delete letter":"DEL",
    "red":"PROG_RED", "green":"PROG_GREEN", "yellow":"PROG_YELLOW", "blue":"PROG_BLUE",
    **{str(i):str(i) for i in range(10)},
}
APPS = {"youtube":"https://www.youtube.com", "netflix":"netflix://",
        "prime video":"com.amazon.amazonvideo.livingroom", "spotify":"com.spotify.tv.android",
        "jiohotstar":"in.startv.hotstar", "sonyliv":"com.sonyliv", "zee5":"com.graymatrix.did",
        "youtube music":"com.google.android.youtube.tvmusic"}


def app_active(action, current):
    if action == "youtube":
        return current == "com.google.android.youtube.tv"
    if action == "netflix":
        return current.startswith("com.netflix.")
    return APPS[action] == current


async def set_level(tv, target, stop):
    volume = tv.volume_info or {}
    limit = volume.get("max")
    current = volume.get("level")
    if not isinstance(limit,int) or limit <= 0 or not isinstance(current,int):
        return "No Xstream volume reading. I left the volume unchanged.", False
    if target > limit or (target > current and target > limit * .7):
        return f"Xstream volume is {current}/{limit}. For louder playback, use individual volume steps.", False
    for _ in range(min(abs(target-current),30)):
        stop()
        if current == target:
            break
        direction = 1 if target > current else -1
        tv.send_key_command("VOLUME_UP" if direction==1 else "VOLUME_DOWN")
        for _ in range(10):
            await asyncio.sleep(.08)
            stop()
            new = (tv.volume_info or {}).get("level")
            if new != current:
                break
        if new != current + direction:
            return "Volume feedback changed unexpectedly. Stopped adjusting.", False
        current = new
    return status(tv), current == target


def status(tv):
    power = {True:"on", False:"standby"}.get(tv.is_on, "power unknown")
    volume = tv.volume_info or {}
    level = volume.get("level")
    details = [f"Xstream box connected, {power}"]
    if level is not None:
        details.append(f"volume {level}/{volume.get('max','?')}")
    if volume.get("muted"):
        details.append("muted")
    return ", ".join(details) + "."


async def execute(tv, action, stop):
    stop()
    if action == "status":
        return status(tv), True
    if m := re.fullmatch(r"channel ([0-9]{1,4})", action):
        for digit in m[1]:
            stop()
            tv.send_key_command(digit)
            await asyncio.sleep(.18)
        return f"Sent channel {m[1]}. Xstream does not report the tuned channel.", False
    if m := re.fullmatch(r"volume ([0-9]{1,3})", action):
        return await set_level(tv, int(m[1]), stop)
    if action.startswith("type ") and 0 < len(action[5:]) <= 160 and action[5:].isprintable():
        tv.send_text(action[5:])
        await asyncio.sleep(.2)
        return "Text sent to the focused TV field. Check it before pressing OK.", False
    if action not in KEYS and action not in APPS:
        raise ValueError("Unknown remote control")
    if action in ("on","off") and tv.is_on is (action=="on"):
        return status(tv), True
    volume = tv.volume_info or {}
    if action in ("mute","unmute"):
        if type(volume.get("muted")) is not bool:
            return "Xstream did not report mute status. I left it unchanged.", False
        if volume["muted"] == (action == "mute"):
            return status(tv), True
    if action in APPS:
        tv.send_launch_app_command(APPS[action])
    else:
        tv.send_key_command(KEYS[action])
    if action not in APPS and action not in ("on","off","mute","unmute","volume up","volume down"):
        await asyncio.sleep(.09)
        return f"Sent {action}. Check the TV for the result.", False
    for _ in range(8 if action in APPS else 4):
        await asyncio.sleep(.2)
        stop()
        after = tv.volume_info or {}
        if action in APPS and app_active(action, tv.current_app or ""):
            return f"Xstream reports {action.title()} is open.", True
        if action in ("mute","unmute") and after.get("muted") is (action == "mute"):
            return status(tv), True
        if action in ("on","off") and tv.is_on is (action == "on"):
            return status(tv), True
        if action in ("volume up","volume down") and "level" in volume and "level" in after:
            delta = after["level"] - volume["level"]
            if delta * (1 if action=="volume up" else -1) > 0:
                return status(tv), True
    return f"Sent {action} to Xstream. The box did not confirm the result.", False


async def control(action, stop):
    saved = load("tv.dat")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"tv.pem").write_text(saved["cert"])
        (root/"tv.key").write_text(saved["key"])
        for attempt in range(2):
            stop()
            host = saved["host"] if not attempt else await asyncio.to_thread(resolve, saved["name"])
            tv = client(root, host, action in APPS or action.startswith("type "))
            try:
                try:
                    await asyncio.wait_for(tv.async_connect(), 5)
                except Exception:
                    if not attempt:
                        continue
                    raise
                if attempt:
                    store("tv.dat", dict(saved, host=host))
                if tv.volume_info is None and (action in ("status","mute","unmute") or action.startswith("volume ")):
                    await asyncio.sleep(.35)
                # A command must never be replayed after a lost acknowledgement.
                return await execute(tv, action, stop)
            finally:
                tv.disconnect()


if __name__ == "__main__":
    import sys
    asyncio.run(pairing_window(sys.argv[1]))
