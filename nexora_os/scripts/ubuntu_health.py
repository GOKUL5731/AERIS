"""Guest-only Ubuntu diagnostics. The serial port is output only."""
import json
import os
from pathlib import Path
import subprocess
import time


def check(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=6, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def probe():
    route = check("ip", "-4", "route", "show", "default")
    dns = check("getent", "ahostsv4", "archive.ubuntu.com") if route else None
    return bool(route), bool(dns)


def measure(last_failure, next_repair):
    route, dns = probe()
    issue = "route" if not route else "dns" if not dns else ""
    action = "none"
    if issue and issue == last_failure and time.monotonic() >= next_repair:
        next_repair = time.monotonic() + 900
        if issue == "dns":
            ok = check("resolvectl", "flush-caches")
        else:
            ok = check("networkctl", "renew", "aeris0")
        if ok is not None:
            time.sleep(3)
            action = issue
        else:
            action = "failed"
        route, dns = probe()
    security = Path("/sys/module/apparmor/parameters/enabled")
    report = dict(route=route, dns=dns, action=action,
                  apparmor=security.exists() and security.read_text().strip()=="Y",
                  ssh=any(check("systemctl","is-active",unit)=="active" for unit in ("ssh.socket","ssh.service")),
                  updates=check("systemctl","is-active","apt-daily-upgrade.timer")=="active",
                  reboot=Path("/run/reboot-required").exists())
    return report, issue if not dns else "", next_repair


def main():
    import tty
    port = os.open("/dev/ttyS1",os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    tty.setraw(port)
    failure, retry = "", 0
    while True:
        report, failure, retry = measure(failure, retry)
        for _ in range(15):
            packet = dict(report, timestamp=int(time.time()))
            try:
                os.write(port,b"AERIS1 "+json.dumps(packet,separators=(",",":")).encode()+b"\n")
            except BlockingIOError:
                pass
            time.sleep(2)


if __name__=="__main__":
    main()
