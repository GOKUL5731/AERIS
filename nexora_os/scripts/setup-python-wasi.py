import hashlib, requests, zipfile
from pathlib import Path

URL = "https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.15.3/python-3.15.3-wasi_sdk-33.zip"
DIGEST = "5c16423350e8ea3fc91d197ba17a3bff79e3ff17e4378c8e47f8f69be277ae09"
dest = Path(__file__).resolve().parents[1] / "models" / "python-wasi"
dest.mkdir(parents=True, exist_ok=True)
archive = dest / "python.zip"
if not archive.exists():
    r = requests.get(URL, timeout=90)
    r.raise_for_status()
    if hashlib.sha256(r.content).hexdigest() != DIGEST:
        raise ValueError("Unexpected archive")
    archive.write_bytes(r.content)
if hashlib.sha256(archive.read_bytes()).hexdigest() != DIGEST:
    raise ValueError("Invalid archive")
with zipfile.ZipFile(archive) as z:
    for item in z.namelist():
        if item.startswith("lib/") or item in ("LICENSE", "python.wasm"):
            z.extract(item, dest)
print("Installed local Python runtime", dest)
