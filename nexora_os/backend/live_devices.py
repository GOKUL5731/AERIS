"""Local Windows radios. Pairing and network credentials remain with Windows."""
import asyncio
import os
import re

from backend.live_skills import Step


def parse_device(name):
    text=re.sub(r"wi[\s‐‑-]?fi", "wifi",name)
    text=re.sub(r"\b(?:my|the|windows)\s+", "",text)
    if re.fullmatch(r"(?:(?:check|diagnose|troubleshoot|test|fix|repair|show) )?(?:network|internet|wifi)(?: connection| connectivity| access| issues?| problems?)?(?: status| diagnostics)?",text) and text not in {"wifi","wifi status","check wifi","show wifi","show wifi status","check wifi status"}:
        return Step("radio_status","network")
    if re.fullmatch(r"(?:why is |is )?(?:wifi|internet|network) (?:down|offline|slow|not working|connected|working)",text):
        return Step("radio_status","network")
    if re.fullmatch(r"(?:(?:show|check|list|detect|find) )?(?:connected |active )?(?:monitors|displays|screens|monitor status|display status)",text):
        return Step("radio_status","displays")
    if text in ("connect monitor","connect a monitor","connect second monitor","open display settings","open monitor settings","extend display"):
        return Step("radio_settings","display")
    if text in ("open network settings","open internet settings","open network troubleshooter"):
        return Step("radio_settings","network")
    if re.fullmatch(r"(?:(?:show|list|check) )?(?:paired )?bluetooth devices",text):
        return Step("radio_status","paired")
    if re.fullmatch(r"(?:(?:show|check) )?(?:wifi and bluetooth|bluetooth and wifi|wireless|radio)(?: status)?",text):
        return Step("radio_status","all")
    status=re.fullmatch(r"(?:(?:check|show|is) )?(wifi|bluetooth)(?: status| on| off)?",text)
    if status:
        return Step("radio_status",status[1])
    match=re.fullmatch(r"(?:(?:open|manage|show) )?(wifi|bluetooth)(?: settings| pairing)",text)
    if match:
        return Step("radio_settings",match[1])
    if text in ("pair bluetooth device","pair a bluetooth device","connect bluetooth device"):
        return Step("radio_settings","bluetooth")
    if text in ("connect to wifi","join wifi network","change wifi network","open wifi"):
        return Step("radio_settings","wifi")
    if text=="open bluetooth":
        return Step("radio_settings","bluetooth")
    match=re.fullmatch(r"(enable|disable|turn on|turn off|switch on|switch off) (wifi|bluetooth)",text)
    if match:
        return Step("radio_change",match[2]+(" on" if match[1] in ("enable","turn on","switch on") else " off"))
    match=re.fullmatch(r"(?:turn|switch) (wifi|bluetooth) (on|off)",text)
    if match:
        return Step("radio_change",match[1]+" "+match[2])


async def query(step,stop):
    if step.kind=="radio_status" and step.value in ("network","displays"):
        from backend.device_health import network, displays
        return displays() if step.value=="displays" else await network(stop)
    from winrt.windows.devices.radios import Radio,RadioKind,RadioState,RadioAccessStatus
    if step.value=="paired":
        from winrt.windows.devices.bluetooth import BluetoothDevice,BluetoothLEDevice
        from winrt.windows.devices.enumeration import DeviceInformation
        names=set()
        for device in (BluetoothDevice,BluetoothLEDevice):
            stop()
            selector=device.get_device_selector_from_pairing_state(True)
            for item in await DeviceInformation.find_all_async_aqs_filter(selector):
                if item.pairing.is_paired and item.name:
                    names.add(" ".join(item.name.split())[:100])
        return "Paired Bluetooth devices\n"+("\n".join(sorted(names)) or "None visible to Windows.")
    name,_,state=step.value.partition(" ")
    types={RadioKind.WI_FI:"wifi",RadioKind.BLUETOOTH:"bluetooth"}
    labels={"wifi":"Wi-Fi","bluetooth":"Bluetooth"}
    radios=[r for r in await Radio.get_radios_async() if r.kind in types and name in ("all",types[r.kind])]
    if not radios:
        raise OSError("No matching Windows radio")
    if step.kind=="radio_change":
        if len(radios)!=1 or state not in ("on","off"):
            raise OSError("Select a single radio in Windows Settings")
        target=RadioState.ON if state=="on" else RadioState.OFF
        radio=radios[0]
        if radio.state!=target:
            stop()
            if await Radio.request_access_async()!=RadioAccessStatus.ALLOWED:
                raise PermissionError("Windows radio access denied")
            stop()
            if await radio.set_state_async(target)!=RadioAccessStatus.ALLOWED:
                raise PermissionError("Windows declined the change")
            for _ in range(30):
                stop()
                if radio.state==target:
                    break
                await asyncio.sleep(.1)
            if radio.state!=target:
                raise OSError("Could not verify radio state")
    return "\n".join(f"{labels[types[r.kind]]} radio is {r.state.name.lower()}." for r in radios)


def perform_device(step,stop):
    stop()
    if step.kind=="radio_settings":
        if step.value in ("display","network"):
            if step.value=="display":
                os.startfile("ms-settings:display")
                return "Requested Display settings. Use Multiple displays to detect a monitor or choose Extend."
            os.startfile("ms-settings:network-status")
            return "Requested Network settings. Select the network troubleshooter to continue."
        url={"wifi":"ms-settings:network-wifi","bluetooth":"ms-settings:bluetooth"}[step.value]
        os.startfile(url)
        return "Asked Windows to open wireless settings. Choose the device or network there to finish connecting."
    try:
        return asyncio.run(asyncio.wait_for(query(step,stop),20))
    except (ImportError,RuntimeError,TypeError) as exc:
        raise OSError("Windows radio API unavailable") from exc

