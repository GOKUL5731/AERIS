from pathlib import Path
import hashlib,requests
ROOT=Path(__file__).resolve().parents[1]/'models/speech/whisper-base'
REVISION="ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
FILES={"config.json":2309,"tokenizer.json":2203239,"vocabulary.txt":459861,"model.bin":145217532}
HASHES={
    "config.json":"56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
    "tokenizer.json":"fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt":"34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
    "model.bin":"d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"
}


def fetch():
    ROOT.mkdir(exist_ok=True,parents=True)
    for name,size in FILES.items():
        dest=ROOT/name
        part=dest.with_suffix(dest.suffix+'.partial')
        if dest.exists():
            if dest.stat().st_size!=size or hashlib.sha256(dest.read_bytes()).hexdigest()!=HASHES[name]:
                raise ValueError("Existing model mismatch")
            continue
        with requests.get(f"https://huggingface.co/Systran/faster-whisper-base/resolve/{REVISION}/{name}",stream=True,timeout=60) as response:
            response.raise_for_status()
            digest=hashlib.sha256()
            with part.open("wb") as f:
                for chunk in response.iter_content(262144):
                    if f.tell()+len(chunk)>size:
                        raise ValueError("Unexpected model file length")
                    f.write(chunk)
                    digest.update(chunk)
        if part.stat().st_size!=size or digest.hexdigest()!=HASHES[name]:
            raise ValueError("Model download mismatch")
        part.rename(dest)
        print(name,digest.hexdigest(),flush=True)


if __name__=="__main__":
    fetch()

