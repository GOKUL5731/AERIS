"""Local aggregate measurements shared by the dashboard and paired device."""
from pathlib import Path
import subprocess


def graphics():
    tool = Path(r"C:\Windows\System32\nvidia-smi.exe")
    if not tool.is_file():
        return []
    try:
        result = subprocess.run(
            [str(tool), "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, timeout=4, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (subprocess.SubprocessError, OSError):
        return []
    return parse_graphics(result.stdout.decode("ascii", "replace"))


def parse_graphics(output):
    rows = []
    for line in output.splitlines():
        values = [s.strip() for s in line.split(",")]
        if len(values) != 4:
            continue
        busy, used, total, temp = (int(s) if s.isdecimal() and len(s) <= 9 else None for s in values)
        if busy is not None and busy > 100:
            busy = None
        if not total or used is None or used > total:
            used = total = None
        if temp is not None and temp > 150:
            temp = None
        if any(v is not None for v in (busy, used, temp)):
            rows.append(dict(busy=busy, used=used, total=total, temp=temp))
    return rows


def transfer_rates(before, after, elapsed):
    if before is None or after is None or elapsed <= 0:
        return None
    rx = after.bytes_recv - before.bytes_recv
    tx = after.bytes_sent - before.bytes_sent
    if min(rx, tx) < 0:
        return None
    return dict(received=round(rx / elapsed), sent=round(tx / elapsed))
