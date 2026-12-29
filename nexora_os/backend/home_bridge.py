"""Optional Home Assistant bridge with explicitly selected devices and fixed services."""
import json
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request

from backend import home_tv

DOMAINS = {"sony":"media_player", "ac":"climate", "light":"light", "fan":"fan"}
SERVICES = {"on":"turn_on", "off":"turn_off", "volume up":"volume_up",
            "volume down":"volume_down", "mute":"volume_mute", "unmute":"volume_mute",
            "play":"media_play", "pause":"media_pause", "resume":"media_play"}


def request(config, path, data=None):
    from backend.gpu_runtime import local_opener
    base = config["url"].rstrip("/")
    url = urlsplit(base)
    if (not url.hostname or url.username or url.password or url.path or url.query or url.fragment
            or not (url.scheme == "https" or
                    (url.scheme == "http" and url.hostname in {"127.0.0.1","localhost","::1"}))):
        raise ValueError("Use HTTPS or localhost.")
    req = Request(base + "/api/" + path, None if data is None else json.dumps(data).encode(),
                  {"Authorization":"Bearer " + config["token"], "Content-Type":"application/json"})
    with local_opener().open(req, timeout=5) as r:
        return json.load(r)


def validate(config):
    if not config["token"].strip() or not config["devices"]:
        raise ValueError
    for device, entity in config["devices"].items():
        if not re.fullmatch(DOMAINS[device] + r"\.[a-z0-9_]+", entity):
            raise ValueError
        if request(config, "states/" + entity)["entity_id"] != entity:
            raise ValueError


def control(device, action, stop):
    cfg = home_tv.load("bridge.dat")
    entity = cfg["devices"].get(device)
    if not entity:
        return f"No {device} selected. Use Set up smart home on Windows.", False
    domain = DOMAINS[device]
    if not re.fullmatch(domain + r"\.[a-z0-9_]+", entity):
        raise ValueError
    stop()
    before = request(cfg, "states/" + entity)
    state = before["state"]
    attrs = before.get("attributes", {})
    if state in ("unknown", "unavailable"):
        return f"{device} is unavailable in Home Assistant.", False
    if action == "status":
        extra = ""
        if device == "ac" and attrs.get("temperature") is not None:
            unit = request(cfg, "config")["unit_system"]["temperature"]
            extra = f", target {attrs['temperature']} {unit}"
        return f"{device.title()} reports {state}{extra}.", True
    data = {"entity_id":entity}
    if isinstance(action, int) and device == "ac":
        if request(cfg, "config")["unit_system"]["temperature"] != "°C":
            return "Set Home Assistant to Celsius before using AC temperature commands.", False
        if not max(16, attrs.get("min_temp",16)) <= action <= min(30, attrs.get("max_temp",30)):
            return "That temperature is outside the configured AC range.", False
        service = "set_temperature"
        data["temperature"] = action
    else:
        service = SERVICES[action]
        if action in ("mute","unmute"):
            data["is_volume_muted"] = action == "mute"
    stop()
    request(cfg, "services/" + domain + "/" + service, data)
    for delay in (.25,.5,1):
        time.sleep(delay)
        stop()
        now = request(cfg, "states/" + entity)
        a = now.get("attributes", {})
        value = now["state"]
        if value in ("unknown","unavailable"):
            continue
        if isinstance(action,int):
            ok = a.get("temperature") == action
        elif action in ("volume up","volume down"):
            old, new = attrs.get("volume_level"), a.get("volume_level")
            ok = None not in (old,new) and (new-old)*(1 if action=="volume up" else -1)>0
        elif action in ("mute","unmute"):
            ok = a.get("is_volume_muted") is (action=="mute")
        elif action == "on":
            ok = value not in ("off","standby")
        else:
            ok = value == {"play":"playing","resume":"playing","pause":"paused","off":"off"}[action]
        if ok:
            return f"Home Assistant confirmed {device} {action}" + (" °C." if isinstance(action,int) else "."), True
    return f"Sent to {device}. Home Assistant has not confirmed the change.", False


def setup():
    import tkinter as tk
    from tkinter import ttk, messagebox
    window = tk.Tk()
    window.title("Aeris  •  Home Assistant")
    box = ttk.Frame(window, padding=22)
    box.pack()
    ttk.Label(box, text="Connect your devices", font=("Segoe UI",16,"bold")).pack(anchor="w")
    ttk.Label(box, wraplength=420, text="Add devices to Home Assistant first. Enter only the entities you want Aeris to control. Leave other fields blank. Saving replaces the previous bridge settings.").pack(anchor="w", pady=10)
    fields = {}
    for key, label in [("url","Home Assistant URL · HTTPS or local loopback"),
                       ("token","Long-lived access token · stored with Windows encryption"),
                       *[(k,f"{k.title()}   ·   {v}.…") for k,v in DOMAINS.items()]]:
        ttk.Label(box,text=label).pack(anchor="w")
        fields[key] = ttk.Entry(box, width=58, show="*" if key=="token" else "")
        fields[key].pack(pady=(2,9))
    def save():
        cfg = dict(url=fields["url"].get().strip(),token=fields["token"].get().strip(),
                   devices={k:fields[k].get().strip() for k in DOMAINS if fields[k].get().strip()})
        try:
            validate(cfg)
            home_tv.store("bridge.dat",cfg)
        except Exception:
            messagebox.showerror("Connection failed","Check the URL, token and entity IDs. No settings changed.")
            return
        messagebox.showinfo("Aeris","Device selection verified and saved.")
        window.destroy()
    ttk.Button(box,text="Check connection and save",command=save).pack()
    window.mainloop()


if __name__ == "__main__":
    setup()
