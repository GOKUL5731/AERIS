"""Samsung Smart Remote. Pair on the TV, keep the pairing secret on Windows."""
import base64
import hashlib
import ipaddress
import json
import re
import ssl
import socket
import time
from urllib.parse import urlencode

from backend import home_tv

NAME = "Samsung 7 Series (43)"
KEYS = {
    "home":"HOME", "menu":"MENU", "back":"RETURN", "exit":"EXIT", "ok":"ENTER",
    "up":"UP", "down":"DOWN", "left":"LEFT", "right":"RIGHT", "input":"SOURCE",
    "volume up":"VOLUP", "volume down":"VOLDOWN", "toggle mute":"MUTE",
    "channel up":"CHUP", "channel down":"CHDOWN", "last channel":"PRECH",
    "play":"PLAY", "pause":"PAUSE", "stop":"STOP", "rewind":"REWIND",
    "fast forward":"FF", "guide":"GUIDE", "info":"INFO", "live tv":"TV",
    "subtitles":"CAPTION", "red":"RED", "green":"GREEN", "yellow":"YELLOW","blue":"BLUE",
    "off":"POWEROFF", "tools":"TOOLS", "channel list":"CH_LIST",
    **{str(i):str(i) for i in range(10)},
}


def locate():
    from zeroconf import Zeroconf, IPVersion
    service="_airplay._tcp.local."
    with Zeroconf(ip_version=IPVersion.V4Only) as z:
        info=z.get_service_info(service, NAME+"."+service, timeout=4000)
        if info:
            for addr in info.parsed_addresses():
                ip=ipaddress.ip_address(addr)
                if ip.is_private and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified):
                    return addr
    raise ConnectionError("Turn on the Samsung TV and check Wi-Fi.")


class TVContext(ssl.SSLContext):
    """Pin the TV's self-signed certificate before sending a paired WebSocket request."""
    expected = ""
    fingerprint = ""

    def wrap_socket(self,*args,**kwargs):
        sock = super().wrap_socket(*args,**kwargs)
        self.fingerprint = hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest()
        if self.expected and self.fingerprint != self.expected:
            sock.close()
            raise ssl.SSLError("TV certificate changed. Pair again from the laptop.")
        return sock


def remember_wake(cfg):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        device=session.get("http://"+cfg["host"]+":8001/api/v2/",timeout=3,allow_redirects=False).json()["device"]
    mac=device.get("wifiMac","").replace(":","").replace("-","")
    if device.get("modelName")=="UA43NU7100" and re.fullmatch("[a-fA-F0-9]{12}",mac) and int(mac,16):
        home_tv.store("samsung.dat",dict(cfg,mac=mac))


def wake(cfg,stop):
    if not cfg.get("mac"):
        return "Turn on Samsung with its remote and refresh its status first.",False
    stop()
    # Target only the enrolled TV. Some TVs disable network wake in standby.
    packet=b"\xff"*6+bytes.fromhex(cfg["mac"])*16
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.sendto(packet,(cfg["host"],9))
    return "Sent a wake request. Check Samsung status in a few seconds.",False


def control(action, stop):
    from websockets.sync.client import connect
    pairing = action == "pair"
    cfg = {} if pairing else home_tv.load("samsung.dat")
    if action=="on":
        return wake(cfg,stop)
    host = locate() if pairing else cfg["host"]
    context=TVContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname=False
    context.verify_mode=ssl.CERT_NONE
    params={"name":base64.b64encode(b"Aeris").decode()}
    if not pairing:
        context.expected=cfg["pin"]
        if not context.expected or not cfg["token"]:
            raise ValueError("Missing pairing")
        params["token"]=cfg["token"]
    stop()
    url=f"wss://{host}:8002/api/v2/channels/samsung.remote.control?"+urlencode(params)
    with connect(url,ssl=context,proxy=None,open_timeout=5,close_timeout=1) as ws:
        deadline=time.monotonic()+(45 if pairing else 6)
        while True:
            stop()
            msg=json.loads(ws.recv(timeout=max(.1,deadline-time.monotonic())))
            event=msg.get("event")
            if event=="ms.channel.connect":
                break
            if event in ("ms.channel.unauthorized","ms.channel.timeOut","ms.error") or time.monotonic()>deadline:
                raise PermissionError("TV did not authorize Aeris.")
        if pairing:
            token=msg["data"].get("token")
            if not token or not context.fingerprint:
                raise PermissionError("No saved permission returned by TV.")
            home_tv.store("samsung.dat",dict(host=host,token=token,pin=context.fingerprint))
            return "Samsung granted remote access.", True
        if action=="status":
            if not cfg.get("mac"):
                try:
                    remember_wake(cfg)
                except Exception:
                    pass
            return "Samsung remote connected.",True
        channel=re.fullmatch(r"channel ([0-9]{1,4})", action)
        codes=list(channel[1]) if channel else [KEYS[action]]
        for code in codes:
            stop()
            ws.send(json.dumps({"method":"ms.remote.control","params":{"Cmd":"Click",
                "DataOfCmd":"KEY_"+code,"Option":"false","TypeOfRemote":"SendRemoteKey"}}))
            time.sleep(.17)
        return f"Sent {action} to Samsung. Check the TV for the result.",False
