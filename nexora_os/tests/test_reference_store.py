import io
from concurrent.futures import ThreadPoolExecutor
import pytest
from PIL import Image
from backend.computer import reference_store as refs
from backend.computer.native_drawing import load_local_reference_image


def sample(color="orange",compression=1):
    buf=io.BytesIO()
    Image.new("RGB",(80,64),color).save(buf,"PNG",compress_level=compression)
    return buf.getvalue()


def test_repeated_uploads_share_one_verified_copy(tmp_path):
    with ThreadPoolExecutor(max_workers=4) as workers:
        paths=list(workers.map(lambda i:refs.store_reference(tmp_path,sample(compression=i)),range(8)))
    assert len(set(paths))==1 and list(tmp_path.iterdir())==[paths[0]]
    assert load_local_reference_image(paths[0])["mime"]=="image/png"
    assert refs.store_reference(tmp_path,sample("blue"))!=paths[0]


def test_existing_reference_reused_without_renaming(tmp_path):
    path=refs.store_reference(tmp_path,sample())
    legacy=path.rename(tmp_path/("a"*32+".png"))
    assert refs.store_reference(tmp_path,sample())==legacy
    assert list(tmp_path.iterdir())==[legacy]


@pytest.mark.parametrize("change",["replace","link"])
def test_changed_reference_is_not_reused_or_overwritten(tmp_path,change):
    import os
    path=refs.store_reference(tmp_path,sample())
    if change=="replace":
        path.write_bytes(b"x"*path.stat().st_size)
    else:
        os.link(path,tmp_path/"another.png")
    before=path.read_bytes()
    with pytest.raises(OSError):
        refs.store_reference(tmp_path,sample())
    assert path.read_bytes()==before
    assert not any(p.is_dir() for p in tmp_path.iterdir())


def test_normalized_size_checked_before_save(tmp_path,monkeypatch):
    raw=sample(compression=9)
    monkeypatch.setattr(refs,"LIMIT",len(raw))
    original=Image.Image.save
    def expand(self,dest,fmt,**kw):
        original(self,dest,fmt,compress_level=0)
    monkeypatch.setattr(Image.Image,"save",expand)
    with pytest.raises(ValueError,match="Normalized"):
        refs.store_reference(tmp_path,raw)
    assert not list(tmp_path.iterdir())
