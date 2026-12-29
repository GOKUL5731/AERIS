"""Read-only local performance questions and evidence from repeated Windows readings."""
import re
import secrets
import threading
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import psutil

PC=r"(?:(?:my|the|this) )?(?:computer|pc|laptop|system)"
APP=r"([a-z0-9][a-z0-9.+_-]*(?: [a-z0-9][a-z0-9.+_-]*){0,2}?)"
ALIASES={"google chrome":"chrome","microsoft edge":"msedge","edge":"msedge","vs code":"code",
         "visual studio code":"code","word":"winword","microsoft word":"winword","powerpoint":"powerpnt",
         "file explorer":"explorer","task manager":"taskmgr"}


def request(command):
    text=" ".join(command.casefold().replace("’","'").split()).rstrip("?.!")
    text=re.sub(r"^(?:(?:can|could|would) you )?(?:please )?(?:(?:find out|check|tell me) )?","",text)
    if re.search(r"\b(?:then|and|or|never|not|don't|stop|close|kill|remove|delete|open|disable|restart|avoid|without)\b",text):
        return None
    if re.fullmatch(
        rf"(?:(?:why (?:is|does)|how come) )?{PC} (?:is |feels? |seems? |keeps? |has been )?"
        r"(?:running |getting |acting )?(?:(?:really|so|very|too|quite|super) )?"
        r"(?:slow(?:ly)?|sluggish|laggy|lagging|freezing|hanging|stuttering|freeze|lag)"
        r"(?: (?:today|now|lately|again|all the time|right now|suddenly))?"
        rf"|(?:what(?:'s| is) (?:slowing (?:down {PC}|{PC} down)|(?:using|eating|hogging|taking up) "
        r"(?:(?:all|most of|so much|the most) )?(?:my |the )?(?:cpu|ram|memory)))"
        r"|(?:en )?(?:pc|laptop|system) (?:yen |romba )?(?:slow|lag)(?: ah? irukku| a iruku)?",text):
        return ""
    for pattern in (rf"(?:is|if|whether|could) {APP} (?:(?:be|is) )?(?:slowing (?:down {PC}|{PC} down)|(?:using|eating|hogging) (?:too much|all my|a lot of) (?:cpu|memory|ram))",
                    rf"how much (?:cpu|ram|memory) (?:is {APP} using|does {APP} use)"):
        match=re.fullmatch(pattern,text)
        if match:
            name=next(v for v in match.groups() if v).removesuffix(".exe")
            return ALIASES.get(name,name) or None


@dataclass
class Reading:
    cpu: float
    memory: float
    usage: Counter
    ram: Counter


def snapshot():
    # Read only processes available with limited query rights. Match by birth
    # time as well as PID, since Windows recycles IDs between readings.
    import ctypes
    import win32api, win32process, pywintypes
    from ctypes import wintypes
    query=ctypes.WinDLL("kernel32").QueryFullProcessImageNameW
    query.argtypes=(wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD))
    query.restype=wintypes.BOOL
    path=ctypes.create_unicode_buffer(32768)
    result={}
    try:
        pids=win32process.EnumProcesses()
    except pywintypes.error:
        return result
    for pid in pids:
        if not pid:
            continue
        try:
            handle=win32api.OpenProcess(0x1000,False,pid)
            try:
                length=wintypes.DWORD(len(path))
                if not query(int(handle),0,path,ctypes.byref(length)):
                    continue
                name=Path(path.value).name.casefold()
                times=win32process.GetProcessTimes(handle)
                rss=win32process.GetProcessMemoryInfo(handle)["WorkingSetSize"]
                result[pid,times["CreationTime"],name]=(times["KernelTime"]+times["UserTime"],rss)
            finally:
                handle.Close()
        except pywintypes.error:
            continue
    return result


def counters(previous,current,seconds,cpus):
    usage,ram=Counter(),Counter()
    for key,(ticks,rss) in current.items():
        name=key[2]
        ram[name]+=rss
        if key in previous:
            # Windows process times use units of 100 nanoseconds.
            usage[name]+=max(0,ticks-previous[key][0])/(100000*seconds*cpus)
    return usage,ram


def sample(stop, rounds=3):
    stop()
    before=psutil.net_io_counters()
    cpus=psutil.cpu_count() or 1
    previous=snapshot()
    last=time.monotonic()
    psutil.cpu_percent()
    start=time.monotonic()
    readings=[]
    for _ in range(rounds):
        for _ in range(5):
            stop()
            time.sleep(.1)
        cpu=psutil.cpu_percent()
        memory=psutil.virtual_memory().percent
        current=snapshot()
        now=time.monotonic()
        usage,ram=counters(previous,current,now-last,cpus)
        previous,last=current,now
        readings.append(Reading(cpu,memory,usage,ram))
    stop()
    elapsed=time.monotonic()-start
    after=psutil.net_io_counters()
    net=""
    if before and after:
        net=(f"Network received {max(0,after.bytes_recv-before.bytes_recv)/elapsed/1024:.1f} KiB/s"
             f" · sent {max(0,after.bytes_sent-before.bytes_sent)/elapsed/1024:.1f} KiB/s")
    return readings,psutil.disk_usage(str(Path.home().anchor)),net


def explain(readings,disk,net,graphics,alerts,app="",*,slowdown=False):
    n=len(readings)
    high_cpu=sum(r.cpu>=85 for r in readings)
    high_ram=sum(r.memory>=85 for r in readings)
    usage=Counter()
    for r in readings:
        usage.update(r.usage)
    for name in usage:
        usage[name]/=n
    ram=readings[-1].ram
    findings=[]
    if app:
        average,mib=app_metrics(readings,app)
        if any(k.removesuffix(".exe")==app for r in readings for k in r.ram):
            findings.append((f"{app} averaged {average:.1f}% of total CPU across {n} readings. " if average is not None
                             else f"I couldn't get a complete CPU sample for {app}. ")+
                            (f"Its latest combined working set was {mib:.0f} MiB."
                             if mib is not None else "It wasn't visible in the last reading."))
            if average is not None and high_cpu>=2 and average>=20:
                findings.append("That CPU load could be contributing to the slowdown.")
        else:
            findings.append(f"I couldn't match {app} to a readable process. It may run under a different name.")
    if high_cpu>=2:
        lead=usage.most_common(1)
        detail=f" {lead[0][0]} averaged {lead[0][1]:.1f}% of total CPU." if lead and lead[0][1]>=10 else ""
        findings.append(f"CPU reached 85% or more in {high_cpu} of {n} readings.{detail} Check the CPU column in Task Manager while the lag continues.")
    elif high_cpu:
        findings.append("CPU reached 85% in just one reading. Check again if it stays high.")
    if high_ram>=2:
        findings.append(f"Memory reached 85% or more in {high_ram} of {n} readings. Save your work and close unused tabs.")
    elif high_ram:
        findings.append("Memory reached 85% in one reading. Watch for sustained memory use.")
    if disk.percent>=90:
        findings.append("Your drive is nearly full. Review large files in Storage settings.")
    findings.extend(alerts)
    if not (high_cpu or high_ram or disk.percent>=90 or alerts):
        findings.append("I found no clear resource bottleneck in this short check."
                        + (" Does the lag happen in one app or across Windows?" if slowdown and not app else ""))
    details=[f"CPU {' / '.join(f'{r.cpu:.0f}%' for r in readings)} · memory {' / '.join(f'{r.memory:.0f}%' for r in readings)} · drive {disk.percent:.0f}% full ({disk.free/2**30:.1f} GiB free)"]
    if usage:
        details.append("Top readable processes by CPU · "+", ".join(f"{k} {v:.1f}%" for k,v in usage.most_common(3)))
    if ram:
        details.append("Largest working sets · "+", ".join(f"{k} {v/2**20:.0f} MiB" for k,v in ram.most_common(3)))
    else:
        details.append("Process readings unavailable.")
    if net:
        details.append(net)
    return "\n".join(findings+[""]+details+graphics)


@dataclass(frozen=True)
class Baseline:
    cpu: float
    memory: float
    names: frozenset
    app: str
    expires: float
    app_cpu: float | None
    app_mib: float | None


def app_metrics(readings,app):
    if not app:
        return None,None
    names={name for r in readings for name in r.ram if name.removesuffix(".exe")==app}
    # A process that starts or exits midway is not a zero-usage sample.
    cpu=None
    if names and all(names<=r.usage.keys() for r in readings):
        cpu=sum(r.usage[name] for r in readings for name in names)/len(readings)
    last=readings[-1].ram
    mib=sum(last[name] for name in names)/2**20 if names.intersection(last) else None
    return cpu,mib


def comparison(before,after):
    """Compare like quantities and avoid treating normal jitter as a fix."""
    if after.app and after.app!=before.app:
        return "",""
    app=after.app
    if app:
        cpu=(before.app_cpu,after.app_cpu)
        memory=(before.app_mib,after.app_mib)
    else:
        cpu=(before.cpu,after.cpu)
        memory=(before.memory,after.memory)
    changes=[]
    detail=[]
    for label,pair,unit,threshold in (
        ("CPU",cpu,"%",3 if app else 5),
        ("working set" if app else "memory",memory," MiB" if app else "%",64 if app else 2),
    ):
        old,new=pair
        if old is None or new is None:
            changes.append(f"I couldn't compare {label} across both checks")
            continue
        detail.append(f"{label} {old:.1f}{unit} → {new:.1f}{unit}")
        delta=new-old
        if abs(delta)<threshold:
            changes.append(f"{label} was about the same")
        else:
            amount=f"{abs(delta)*2**20/10**6:.0f} megabytes" if unit==" MiB" else f"{abs(delta):.1f} percentage points"
            changes.append(f"{label} {'fell' if delta<0 else 'rose'} by {amount}")
    subject=f"For {app}" if app else "Across Windows"
    spoken=f"{subject}, {changes[0]}. {changes[1][0].upper()+changes[1][1:]}."
    return spoken,(app+" · "+" · ".join(detail)+"\n" if app and detail else "")


_sessions={}
_lock=threading.Lock()


class Report(str):
    """Only the opaque reference travels with the next turn. No window titles."""
    def __new__(cls,text,readings,app,previous=None):
        baseline=Baseline(sum(r.cpu for r in readings)/len(readings),
                          sum(r.memory for r in readings)/len(readings),
                          frozenset(k.removesuffix(".exe") for r in readings for k in r.ram),
                          app,time.monotonic()+120,*app_metrics(readings,app))
        spoken=""
        if previous:
            spoken,app_detail=comparison(previous,baseline)
            summary,_,details=text.partition("\n\n")
            text=((spoken+"\n" if spoken else "")+summary+
                  f"\n\nPrevious and current averages · CPU {previous.cpu:.0f}% → {baseline.cpu:.0f}%"
                  f" · memory {previous.memory:.0f}% → {baseline.memory:.0f}%\n"+app_detail+details)
        result=super().__new__(cls,text)
        result.baseline=baseline
        result.speech=text.split("\n\n",1)[0]
        if spoken:
            # Keep changes and actionable warnings in speech. Raw numbers remain on screen.
            warnings=[line for line in summary.splitlines() if line.startswith((
                "Windows marked","CPU reached","Memory reached","Your drive","Heavy GPU","That CPU load"))]
            result.speech=" ".join([spoken]+warnings)
        return result

    def remember(self):
        token=secrets.token_hex(16)
        with _lock:
            now=time.monotonic()
            for key in tuple(_sessions):
                if _sessions[key].expires<=now:
                    del _sessions[key]
            if len(_sessions)>=32:
                del _sessions[next(iter(_sessions))]
            _sessions[token]=self.baseline
        return token


def follow(token,command):
    """Resolve a short answer only in the context of the preceding PC check."""
    text=" ".join(command.casefold().replace("’","'").split()).rstrip(".?!")
    with _lock:
        prior=_sessions.get(token)
        if not prior or prior.expires<=time.monotonic():
            _sessions.pop(token,None)
            return
        if text in {"all apps","everything","everywhere","across windows","all of windows",
                    "the whole system","the entire pc","system wide","all programs","windows"}:
            app=""
        elif re.fullmatch(r"(?:again|(?:check|test|try)(?: it)? again|recheck(?: it)?|how about now|"
                          r"is it (?:any )?(?:better|worse)(?: now)?|did (?:it|that) help|"
                          r"what changed|has (?:it|anything) (?:changed|improved)|compare (?:it )?with (?:before|last time))",text):
            app=prior.app
        elif text in {"one app","only one app","just one app","a single app"}:
            return None,prior
        else:
            match=re.fullmatch(r"(?:(?:it's|it is) )?(?:(?:just|only|mostly|in|when using|what about|how about|check) ){0,2}"+APP,text)
            if not match:
                return
            name=match[1].removesuffix(".exe")
            app=ALIASES.get(name,name)
            if (app not in prior.names and name not in ALIASES and app not in ALIASES.values()
                    and not (text.startswith(("only in ","just in ","just ","only ")) or text.endswith(".exe"))):
                return
            if re.search(r"\b(?:start|open|launch|stop|close|kill|delete|disable|and|then|cancel|quit|don't|not)\b",text):
                return
        del _sessions[token]
        return app,prior


def window_status(app):
    """Query the Windows hung-window flag without sending messages or reading titles."""
    import ctypes
    from ctypes import wintypes
    import win32gui,win32process,pywintypes
    check=ctypes.WinDLL("user32").IsHungAppWindow
    check.argtypes=(wintypes.HWND,)
    check.restype=wintypes.BOOL
    processes={pid:name.removesuffix(".exe") for pid,_,name in snapshot()}
    visible=set()
    stalled=set()
    def inspect(hwnd,_):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return
            name=processes.get(win32process.GetWindowThreadProcessId(hwnd)[1])
            if name and (not app or app==name):
                visible.add(name)
                if check(hwnd):
                    stalled.add(name)
        except pywintypes.error:
            pass
    try:
        win32gui.EnumWindows(inspect,None)
    except pywintypes.error:
        return "I couldn't check window responsiveness."
    if stalled:
        return ("Windows marked a window as unresponsive in "+", ".join(sorted(stalled)[:4])+
                ". Give it time to finish before closing it. Unsaved changes could be lost.")
    if not visible:
        return "I couldn't find a visible window to check for responsiveness."
    return "Windows didn't mark any of the checked windows as unresponsive."
