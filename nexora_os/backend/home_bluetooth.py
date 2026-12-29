"""Local discovery only. Never pair automatically or change audio routing."""
import asyncio
import re


def candidate(name):
    return bool(re.search(r"\b(?:HT[- ]|BDV-|DAV-|MHC-|STR-|SA-|SOUNDBAR|HOME THEAT(?:ER|RE)|BRAVIA|SONY\b)",name,re.I))


async def discover(stop, seconds=15):
    from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    from winrt.windows.devices.radios import Radio, RadioKind, RadioState
    radios = await Radio.get_radios_async()
    if not any(r.kind == RadioKind.BLUETOOTH and r.state == RadioState.ON for r in radios):
        return "Windows Bluetooth is off or unavailable."
    found = set()
    watchers = []
    def added(sender, item):
        name = " ".join(item.name.split())[:80]
        if candidate(name):
            found.add(name)
    try:
        for kind in (BluetoothDevice, BluetoothLEDevice):
            for paired in (True,False):
                stop()
                selector = kind.get_device_selector_from_pairing_state(paired)
                w = DeviceInformation.create_watcher_aqs_filter(selector)
                w.add_added(added)
                w.add_updated(lambda *args:None)
                w.add_removed(lambda *args:None)
                w.start()
                watchers.append(w)
        for _ in range(seconds):
            await asyncio.sleep(1)
            stop()
    finally:
        for w in watchers:
            w.stop()
    if found:
        return "Possible audio devices from Windows (including remembered devices): " + ", ".join(sorted(found)) + ". No pairing or output changes made."
    return "No matching Sony theater found. Put it in Bluetooth pairing mode, then say Find my Sony home theater."
