from __future__ import annotations

import platform
import shutil
import subprocess
from typing import Any

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None


def hardware_snapshot() -> dict[str, Any]:
    memory = psutil.virtual_memory() if psutil else None
    cpu_count = psutil.cpu_count(logical=True) if psutil else None
    gpu = _nvidia_snapshot()
    return {
        "ok": True,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu": {
            "logical_cores": cpu_count,
            "physical_cores": psutil.cpu_count(logical=False) if psutil else None,
            "percent": psutil.cpu_percent(interval=0.1) if psutil else None,
        },
        "memory": {
            "total_gb": round(memory.total / 1e9, 2) if memory else None,
            "available_gb": round(memory.available / 1e9, 2) if memory else None,
            "percent": memory.percent if memory else None,
        },
        "gpu": gpu,
        "model_policy": _recommended_policy(memory.total if memory else 0, gpu),
    }


def _nvidia_snapshot() -> dict[str, Any]:
    if not shutil.which("nvidia-smi"):
        return {"available": False, "provider": "nvidia", "reason": "nvidia-smi not found"}
    try:
        completed = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if completed.returncode != 0:
            return {"available": False, "provider": "nvidia", "reason": completed.stderr.strip()}
        gpus = []
        for line in completed.stdout.splitlines():
            name, total, free, util = [part.strip() for part in line.split(",", 3)]
            gpus.append({
                "name": name,
                "memory_total_mb": int(float(total)),
                "memory_free_mb": int(float(free)),
                "utilization_percent": int(float(util)),
            })
        return {"available": bool(gpus), "provider": "nvidia", "devices": gpus}
    except Exception as exc:
        return {"available": False, "provider": "nvidia", "reason": str(exc)}


def _recommended_policy(total_ram_bytes: int, gpu: dict[str, Any]) -> dict[str, Any]:
    total_gb = total_ram_bytes / 1e9 if total_ram_bytes else 0
    vram_mb = 0
    if gpu.get("available"):
        vram_mb = max((int(device.get("memory_free_mb") or 0) for device in gpu.get("devices", [])), default=0)
    return {
        "default_mode": "PREFER_LOCAL",
        "max_fast_model_b": 1.5 if total_gb < 12 else 3,
        "max_main_model_b": 4 if total_gb < 16 else 7,
        "gpu_usable": vram_mb >= 4096,
        "notes": "Cloud inference remains optional; local privacy mode should avoid remote screenshots/documents.",
    }
