from pathlib import Path
import os
import pytest
from backend import dashboard_build as build


def fake_compile(frontend, output):
    value = (frontend / "src/main.ts").read_text()
    scripts = output / "assets"
    (scripts / "scan").mkdir(parents=True)
    for page in build.PAGES:
        (output / page).write_text(f'<script src="/assets/app.js"></script>{value}')
    (scripts / "app.js").write_text(value)
    for name in build.SCAN:
        (scripts / "scan" / name).write_text(value)


@pytest.fixture
def ui(tmp_path, monkeypatch):
    root = tmp_path / "frontend"
    (root / "src").mkdir(parents=True)
    (root / "src/main.ts").write_text("original")
    monkeypatch.setattr(build, "compile_ui", fake_compile)
    assert build.ensure_dashboard(root) == "updated"
    return root


def test_preserved_source_time_does_not_hide_update(ui):
    path = ui / "src/main.ts"
    stamp = path.stat().st_mtime
    path.write_text("new")
    os.utime(path, (stamp, stamp))
    assert build.ensure_dashboard(ui) == "updated"
    assert build.current(ui)
    assert build.ensure_dashboard(ui) == "current"


@pytest.mark.parametrize("relative", ["index.html", "assets/app.js", "assets/scan/pdf-worker.js"])
def test_missing_outputs_trigger_repair(ui, relative):
    path = ui / "dist" / relative
    path.unlink()
    assert build.ensure_dashboard(ui) == "updated"
    assert path.is_file() and build.current(ui)


@pytest.mark.parametrize("failure", ["source changed", "compiler", "missing dependency", "locked page"])
def test_interrupted_build_preserves_installed_files(ui, monkeypatch, failure):
    dist = ui / "dist"
    (dist / "untouched.txt").write_text("private")
    baseline = build.inventory(dist)
    (ui / "src/main.ts").write_text("next")

    def compile_ui(frontend, output):
        fake_compile(frontend, output)
        if failure == "source changed":
            (frontend / "src/main.ts").write_text("changed again")
        if failure == "compiler":
            raise RuntimeError("compiler failed")
        if failure == "missing dependency":
            (output / "assets/app.js").unlink()

    replace = Path.replace
    def locked(path, target):
        if failure == "locked page" and target == dist / "index.html":
            raise PermissionError("in use")
        return replace(path, target)

    monkeypatch.setattr(build, "compile_ui", compile_ui)
    monkeypatch.setattr(Path, "replace", locked)
    with pytest.raises((RuntimeError, OSError)):
        build.ensure_dashboard(ui)
    assert baseline == build.inventory(dist)
    assert not list(ui.glob(".aeris-stage-*"))
    assert not build.current(ui)


def test_prune_only_unchanged_chunks_after_grace_build(ui, monkeypatch):
    def with_chunks(frontend, output):
        fake_compile(frontend, output)
        if (frontend / "src/main.ts").read_text() == "first":
            for name in ("stale-abcdefgh.js", "edited-abcdefgh.css", "keep.txt"):
                (output / "assets" / name).write_text("compiled")

    monkeypatch.setattr(build, "compile_ui", with_chunks)
    source = ui / "src/main.ts"
    assets = ui / "dist/assets"
    source.write_text("first")
    build.ensure_dashboard(ui)
    source.write_text("second")
    build.ensure_dashboard(ui)
    assert (assets / "stale-abcdefgh.js").is_file()
    (assets / "edited-abcdefgh.css").write_text("changed")
    (assets / "unknown-abcdefgh.js").write_text("unrelated")
    source.write_text("third")
    build.ensure_dashboard(ui)
    assert not (assets / "stale-abcdefgh.js").exists()
    assert (assets / "edited-abcdefgh.css").read_text() == "changed"
    assert (assets / "unknown-abcdefgh.js").read_text() == "unrelated"
    assert (assets / "keep.txt").read_text() == "compiled"
    assert build.current(ui)
