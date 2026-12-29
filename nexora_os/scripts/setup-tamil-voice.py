from pathlib import Path
import hashlib, requests

REV = "17681b67fe591d4594a9d2da2efe116ce49575fd"
ID = "sulabhkatiyar/indic-tiny-tts-tamil"
base = f"https://huggingface.co/{ID}"
root = Path(__file__).resolve().parents[1] / "models/speech/indic-tamil"
manifest = requests.get(f"https://huggingface.co/api/models/{ID}/revision/{REV}?blobs=true", timeout=20)
manifest.raise_for_status()
for f in manifest.json()["siblings"]:
    name = f["rfilename"]
    if name not in {
        "indic_tiny_tts/textnorm/_translit/lexicon/ta.tsv.gz",
        "config.json",
        "LICENSE.md",
        "README.md",
        "onnx/onnx_manifest.json",
        "onnx/flow_decoder.onnx",
        "onnx/text_encoder.onnx",
        "onnx/vocoder.onnx",
    }:
        continue
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if (
        path.is_file()
        and path.stat().st_size == f["size"]
        and ("lfs" not in f or hashlib.sha256(path.read_bytes()).hexdigest() == f["lfs"]["sha256"])
    ):
        continue
    r = requests.get(f"{base}/resolve/{REV}/{name}", timeout=120)
    if (
        r.status_code != 200
        or len(r.content) != f["size"]
        or ("lfs" in f and hashlib.sha256(r.content).hexdigest() != f["lfs"]["sha256"])
    ):
        raise RuntimeError(f"Failed verification for {name} ({r.status_code})")
    path.write_bytes(r.content)
    print(name, len(r.content), flush=True)
