"""Store normalized drawing references without duplicating an existing image."""
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
from PIL import Image

LIMIT=15*1024*1024
_lock=threading.Lock()


def _regular(info):
    return (stat.S_ISREG(info.st_mode) and info.st_nlink==1
            and not getattr(info,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _matches(path,content):
    try:
        info=path.lstat()
        if not _regular(info) or info.st_size!=len(content):
            return False
        with path.open("rb") as stream:
            if not os.path.samestat(info,os.fstat(stream.fileno())) or stream.read(len(content)+1)!=content:
                return False
        return os.path.samestat(info,path.lstat())
    except OSError:
        return False


def store_reference(directory:Path,raw:bytes)->Path:
    if not raw or len(raw)>LIMIT:
        raise ValueError("Invalid image size")
    with Image.open(io.BytesIO(raw),formats=("PNG","JPEG","WEBP")) as source:
        if source.width*source.height>24_000_000:
            raise ValueError("Image dimensions too large")
        source.verify()
    with Image.open(io.BytesIO(raw)) as source:
        normalized=source.convert("RGB")
        normalized.info.clear()
        buffer=io.BytesIO()
        normalized.save(buffer,"PNG",optimize=True)
    content=buffer.getvalue()
    if len(content)>LIMIT:
        raise ValueError("Normalized reference exceeds the drawing limit")
    destination=directory/(hashlib.sha256(content).hexdigest()+".png")
    with _lock:
        directory.mkdir(parents=True,exist_ok=True)
        if directory.resolve()!=directory.absolute():
            raise OSError("Redirected reference folder")
        if _matches(destination,content):
            return destination
        # Older releases used random identifiers. Preserve paths used by saved drawings.
        for path in directory.glob("*.png"):
            if re.fullmatch(r"[0-9a-f]{32}\.png",path.name) and _matches(path,content):
                return path
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            stage=Path(tmp)/destination.name
            if stage.write_bytes(content)!=len(content) or not _matches(stage,content):
                raise OSError("Incomplete reference")
            try:
                if os.name=="nt":
                    stage.rename(destination)  # Windows refuses replacement.
                else:
                    os.link(stage,destination)
            except FileExistsError:
                pass
        if not _matches(destination,content):
            raise OSError("The reference path changed or is unavailable")
        return destination
