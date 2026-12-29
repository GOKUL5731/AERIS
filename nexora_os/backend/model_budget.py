"""Windows model admission checks. Available RAM alone misses commit exhaustion."""
import ctypes
import sys
from typing import NamedTuple

MIB = 1024**2
# Reserved for local frame analysis. Never promote it to a tool planner by size.
COMPACT_VISION_MODEL = "qwen3.5:2b"
STORY_MODEL = "hf.co/tvall43/Qwen3.5-2B-heretic-gguf:Q6_K"


def story_only(name):
    # Hugging Face imports are reserved for single-turn entertainment.
    lower = str(name).casefold()
    return (lower.startswith(("hf.co/", "huggingface.co/")) or
            lower.split("/")[-1].split(":")[0] == STORY_MODEL.casefold().split("/")[-1].split(":")[0])


class Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
        (name, ctypes.c_uint64) for name in
        ("total_ram", "available_ram", "total_commit", "available_commit",
         "total_virtual", "available_virtual", "extended")
    ]


class Budget(NamedTuple):
    ram: int
    commit: int


def remaining():
    if sys.platform != "win32":
        return None
    info = Memory()
    info.length = ctypes.sizeof(info)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        return Budget(info.available_ram // MIB, info.available_commit // MIB)
    return None


def room(commit, ram=512):
    available = remaining()
    return available is None or (available.commit >= commit and available.ram >= ram)


def retention(payload):
    """Let Ollama release the model sooner after a turn under pressure."""
    if not room(4096, 1536):
        payload["keep_alive"] = "30s"
    return payload
