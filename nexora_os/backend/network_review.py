"""Local diagnostics and narrowly scoped, owner-approved repairs."""
import asyncio
import json
import re
import subprocess
import time

from backend import device_health


class DnsRecovery:
    """Local, opt-in Windows recovery. Guest telemetry never triggers host changes."""
    def __init__(self):
        self.failures=0
        self.retry_at=0

    def tick(self,allowed,windows,log):
        if not allowed() or device_health.connectivity()!="internet":
            self.failures=0
            return
        if asyncio.run(lookup()) is not False:
            self.failures=0
            return
        self.failures+=1
        if self.failures<2 or time.monotonic()<self.retry_at or not allowed():
            return
        self.retry_at=time.monotonic()+1800
        self.failures=0
        log("attempt")
        if not allowed():
            return
        try:
            windows("$ErrorActionPreference='Stop'; Clear-DnsClientCache")
        except (OSError,subprocess.SubprocessError):
            log("failed")
            return
        log("verified" if asyncio.run(lookup()) is True else "unverified")


def monitor_dns(quit_event,flag,stop):
    from backend import live_watch, presence
    from fastapi import HTTPException
    recovery=DnsRecovery()
    def allowed():
        stop()
        return not quit_event.is_set() and flag.is_file() and live_watch.enabled()
    while not quit_event.wait(120):
        try:
            recovery.tick(allowed,presence.windows,lambda outcome:presence.audit("local automation","dns_recovery",outcome))
        except (OSError,HTTPException,ImportError,RuntimeError):
            recovery.failures=0


CHECKS = r"""
$ErrorActionPreference='Stop'
$out=@{}
try {
 $net=[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
 $p=$net::GetInternetConnectionProfile()
 if($null -ne $p){
  $out.wlan=[bool]$p.IsWlanConnectionProfile
  if($out.wlan){
    $out.signal=$p.GetSignalBars()
    $out.auth=$p.NetworkSecuritySettings.NetworkAuthenticationType.ToString()
    $out.encryption=$p.NetworkSecuritySettings.NetworkEncryptionType.ToString()
  }
 }
} catch {}
try {
 $f=New-Object -ComObject HNetCfg.FwPolicy2
 $out.active=[int]$f.CurrentProfileTypes
 $out.firewall=@{}
 foreach($i in @(1,2,4)){$out.firewall[[string]$i]=[bool]$f.FirewallEnabled($i)}
} catch {}
try {
 $routes=@(Get-NetRoute -PolicyStore ActiveStore | Where-Object {$_.DestinationPrefix -in @('0.0.0.0/0','::/0')})
 $out.route=($routes.Count -gt 0)
 if($out.route){
   $dns=@(Get-DnsClientServerAddress | Where-Object {$_.InterfaceIndex -in $routes.InterfaceIndex -and $_.ServerAddresses.Count -gt 0})
   $out.dns=($dns.Count -gt 0)
 }
} catch {}
try {
 $mp=Get-MpComputerStatus
 if($null -ne $mp.RealTimeProtectionEnabled){$out.realtime=[bool]$mp.RealTimeProtectionEnabled}
 if($null -ne $mp.DefenderSignaturesOutOfDate){$out.outdated=[bool]$mp.DefenderSignaturesOutOfDate}
} catch {}
try {
 $out.otherProvider=@(Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName AntiVirusProduct | Where-Object {$_.displayName -notmatch '^(Windows|Microsoft) Defender'}).Count -gt 0
} catch {}
$out | ConvertTo-Json -Compress
"""


def intent(text):
    words=" ".join(text.lower().strip(" .!?").split())
    words=re.sub(r"wi[ -]?fi","wifi",words)
    if re.fullmatch(r"(?:fix|repair|troubleshoot) (?:(?:my |the )?(?:pc |computer |laptop )?)"
                    r"(?:network|internet|wifi|dns)(?: connection| connectivity| issues?| problems?)?"
                    r"(?: on (?:my |the )?(?:pc|laptop|computer))?",words):
        return "repair"
    if words in ("enable windows firewall","turn on windows firewall","enable firewall on my pc"):
        return "firewall"
    if words in ("check my pc network","check network security on my pc","check my pc network security"):
        return "audit"
    if re.fullmatch(r"(?:(?:check|review|audit|test|diagnose|troubleshoot|run)(?: my| the| a)? )?"
                    r"(?:network security|network safety|wifi security|internet security|security audit|"
                    r"network audit|network health|dns|network expert)(?: check| review| audit| status)?"
                    r"|is (?:my |this )?(?:wifi|network|internet connection) (?:safe|secure)"
                    r"|(?:my )?wifi (?:connected but no internet|safe ah|security check pannu)",words):
        return "audit"
    if re.fullmatch(r"(?:remote (?:help|support|assistance)|(?:connect to|access|control|help with|enter|remote into) "
                    r"(?:my other|another|the other|other|any|my second) (?:pc|computer|system|device|laptop))",words):
        return "choose"
    if words in ("remote help for windows","help another windows user","quick assist","open quick assist","start quick assist"):
        return "windows"
    if words=="remote help for a phone":
        return "phone"
    if words in ("remote help for mac or linux","remote help for mac","remote help for linux"):
        return "other"


def assess(data,connection):
    lines=[connection]
    attention=[]
    missing=[]
    if data.get("route") is False:
        attention.append("No default route detected. Check the router or VPN connection.")
    elif data.get("route") is True:
        lines.append("Windows has a default network route.")
        if data.get("dns") is False:
            attention.append("No DNS server listed on the default interfaces. Check DNS settings.")
        elif data.get("dns") is True:
            lines.append("A default interface has a DNS server configured.")
        else:
            missing.append("DNS configuration")
    else:
        missing.append("routing")
    if data.get("wlan") is True:
        bars=data.get("signal")
        if type(bars) is int and 0<=bars<=5:
            lines.append(f"Wi-Fi signal · {bars}/5")
            if bars<3:
                attention.append("Weak Wi-Fi signal. Move closer to the access point and retest.")
        auth,cipher=data.get("auth"),data.get("encryption")
        if cipher in ("None","Wep","Wep40","Wep104","Tkip") or auth=="Open80211":
            attention.append("Windows reports an open or legacy Wi-Fi connection. Use a trusted protected network.")
        elif auth in ("Rsna","RsnaPsk","Wpa3","Wpa3Sae","Wpa3Enterprise","Wpa3Enterprise192Bits","Owe") and cipher in ("Ccmp","Gcmp","Gcmp256","Ccmp256"):
            lines.append("Wi-Fi protection reported · "+auth+" / "+cipher)
        else:
            missing.append("Wi-Fi protection")
    elif data.get("wlan") is False:
        lines.append("The default connection is not Wi-Fi.")
    else:
        missing.append("connection type")
    firewall=data.get("firewall",{})
    for bit,name in ((1,"Domain"),(2,"Private"),(4,"Public")):
        enabled=firewall.get(str(bit))
        if type(enabled) is not bool:
            missing.append(name+" firewall")
            continue
        active=" (active)" if data.get("active",0)&bit else ""
        lines.append(name+" firewall"+active+" · "+("on" if enabled else "off"))
        if not enabled:
            attention.append("Review the "+name+" firewall in Windows Security.")
    if data.get("realtime") is False:
        attention.append("Defender real-time protection is off. Check the active antivirus provider in Windows Security.")
        if data.get("otherProvider") is True:
            lines.append("Another antivirus provider is registered. Its live protection was not verified.")
    elif data.get("realtime") is True:
        lines.append("Defender real-time protection · on")
    else:
        missing.append("Defender status")
    if data.get("outdated") is True:
        attention.append("Defender reports outdated signatures. Check protection updates.")
    elif data.get("outdated") is not False:
        missing.append("Defender updates")
    if missing:
        lines.append("Unavailable · "+", ".join(missing))
    if attention:
        lines.extend(["","Review these items",*attention])
    lines.append("\nLocal checks only. No settings changed.")
    return "\n".join(lines),attention,missing


def handle(action,stop,windows):
    result=dict(kind="system",private=True,input_kind="diagnostics",verified=False)
    stop()
    if action=="choose":
        return dict(result,reply="Which device are you authorized to help with? Windows support uses Quick Assist. The other person chooses whether to share and allow control.",network_options="platform")
    if action=="phone":
        return dict(result,reply="Ask the phone owner to share a redacted screenshot of the issue. Hide notifications, passwords and codes. I can guide them through settings on Android or iPhone.")
    if action=="other":
        return dict(result,reply="I don't have a verified remote control connection for that device. Use the owner's approved support app. I can troubleshoot from a shared screenshot with sensitive details removed.")
    if action=="windows":
        return dict(result,reply="Open Quick Assist with Ctrl + Windows + Q. Select Help someone and share the code directly with the person expecting your help. They approve screen sharing and any request for control separately. No connection has been started.")
    if action in ("repair","firewall"):
        return repair(action,stop,windows,result)
    try:
        data=json.loads(windows(CHECKS))
        if not isinstance(data,dict):
            data={}
    except (ValueError,TypeError,OSError,subprocess.SubprocessError):
        data={}
    stop()
    state=device_health.connectivity()
    message,issues,missing=assess(data,device_health.diagnosis(state,list(device_health.addresses()),None,local_only=True))
    stop()
    speech="I finished the local network review. "+(issues[0] if issues else "See the results in chat.")
    return dict(result,reply=message,verified=not missing,spoken_summary=speech,network_options="audit")


REQUESTS={
    "audit":"Share connection, Wi-Fi signal and protection, firewall and Defender status",
    "repair":"Check connectivity and Aeris DNS, clear the Windows DNS cache once if lookup fails, then retest",
    "firewall":"Enable Windows Firewall for all profiles, which may block incoming connections",
}


async def lookup():
    try:
        return await asyncio.wait_for(device_health.cloud_dns(),4)
    except (OSError,asyncio.TimeoutError):
        return False
    except (ImportError,AttributeError):
        return None


def repair(action,stop,windows,result):
    errors=(OSError,subprocess.SubprocessError)
    if action=="firewall":
        read="$ErrorActionPreference='Stop'; $f=New-Object -ComObject HNetCfg.FwPolicy2; foreach($i in 1,2,4){$f.FirewallEnabled($i)}"
        def enabled():
            values=windows(read).split()
            if len(values)!=3 or not set(values)<= {"True","False"}:
                raise OSError("Unknown firewall state")
            return all(value=="True" for value in values)
        try:
            if enabled():
                return dict(result,verified=True,reply="All three Windows firewall profiles are already on. No settings changed.")
            stop()
            windows("$ErrorActionPreference='Stop'; Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True")
            stop()
            if enabled():
                return dict(result,verified=True,reply="Verified that all three Windows firewall profiles are now on.")
        except errors:
            pass
        return dict(result,reply="I couldn't confirm all profiles are on. Check Windows Security for administrator or organization restrictions.")
    state=device_health.connectivity()
    ips=list(device_health.addresses())
    stop()
    if state=="offline" or not ips or all(ip.is_link_local for ip in ips):
        return dict(result,reply=device_health.diagnosis(state,ips,None,local_only=True)+" No settings changed.")
    before=asyncio.run(lookup())
    stop()
    if before is not False:
        return dict(result,reply=device_health.diagnosis(state,ips,before)+" No settings changed. I couldn't confirm the cause of the problem.")
    try:
        windows("$ErrorActionPreference='Stop'; Clear-DnsClientCache")
    except errors:
        return dict(result,reply="The Aeris DNS lookup failed and Windows couldn't confirm a cache reset. Check DNS settings.")
    stop()
    after=asyncio.run(lookup())
    stop()
    if after is True:
        return dict(result,verified=True,reply="I cleared the DNS cache and verified that the Aeris hostname now resolves. Other sites were not tested.")
    return dict(result,reply="I cleared the DNS cache but couldn't verify recovery. Check the DNS service, VPN or router.")
