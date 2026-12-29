"""Read-only Windows connectivity checks. Never return interface IDs or addresses."""
import asyncio
import ipaddress
import socket


def connectivity():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        flags = win32com.client.Dispatch("{DCB00C01-570F-4A9B-8D69-199FDBA5723B}").GetConnectivity()
        if flags & (0x40 | 0x400):
            return "internet"
        return "local" if flags else "offline"
    except pythoncom.com_error:
        return "unknown"
    finally:
        pythoncom.CoUninitialize()


def addresses():
    import psutil
    stats = psutil.net_if_stats()
    for name, entries in psutil.net_if_addrs().items():
        if name not in stats or not stats[name].isup:
            continue
        for entry in entries:
            if entry.family in (socket.AF_INET, socket.AF_INET6):
                ip = ipaddress.ip_address(entry.address.split("%")[0])
                if not (ip.is_loopback or ip.is_unspecified):
                    yield ip


async def cloud_dns():
    # Query only the configured Aeris service. No device data is sent to it.
    from urllib.parse import urlsplit
    from aeris_cloud import URL
    import threading
    from concurrent.futures import Future
    result = Future()
    hostname = urlsplit(URL).hostname

    def lookup():
        try:
            result.set_result(bool(socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)))
        except OSError as exc:
            result.set_exception(exc)

    threading.Thread(target=lookup, name="aeris-dns", daemon=True).start()
    return await asyncio.wrap_future(result)


def diagnosis(state, ips, dns, *, local_only=False):
    result = [{
        "internet": "Windows reports internet access.",
        "offline": "Windows reports no network connection.",
        "local": "Windows detects a network without confirmed internet access.",
        "unknown": "Windows could not verify internet access.",
    }[state]]
    if dns is not None:
        result.append("Aeris cloud name resolved." if dns else "Aeris cloud name lookup failed.")
    if state == "offline":
        result.append("Check airplane mode, join Wi-Fi or reconnect the network cable.")
    elif ips and all(ip.is_link_local for ip in ips):
        result.append("Only link-local addresses are available. Rejoin the network and check DHCP on the router.")
    elif not ips:
        result.append("No active non-loopback address found. Check the network adapter.")
    elif dns is False:
        result.append("Check your DNS or VPN settings and retry. Other sites may still work.")
    elif state != "internet":
        result.append("Check for a sign-in page and test another device on the same router.")
    elif dns:
        result.append("If only Aeris is offline, check its cloud connection in the Windows tray.")
    elif not local_only:
        result.append("Cloud name lookup unavailable.")
    return " ".join(result)


async def network(stop):
    state = connectivity()
    ips = list(addresses())
    stop()
    dns = None
    if state != "offline":
        try:
            dns = await asyncio.wait_for(cloud_dns(), 4)
        except (OSError, asyncio.TimeoutError):
            dns = False
        except (ImportError, AttributeError):
            pass
    stop()
    return diagnosis(state, ips, dns)


def displays():
    import win32api
    rows = []
    for monitor, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(monitor)
        mode = win32api.EnumDisplaySettings(info["Device"], -1)
        hz = f" at {mode.DisplayFrequency} Hz" if mode.DisplayFrequency > 1 else ""
        label = "Primary" if info["Flags"] & 1 else "Extended"
        rows.append(f"{label}: {mode.PelsWidth} x {mode.PelsHeight}{hz}.")
    count = len(rows)
    return f"{count} active desktop display{'s' if count != 1 else ''}. " + " ".join(rows) + (
        " If another screen is missing, check its input and cable, then open display settings and select Detect."
        if count == 1 else "")
