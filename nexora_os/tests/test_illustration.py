import pytest
import json
import sys
from types import SimpleNamespace
from PIL import Image

from nexora_os.backend.computer.illustration import render_scene
from nexora_os.backend.computer.illustration import create_illustration
from nexora_os.backend.providers.base import ProviderResponse


def test_general_scene_roundtrip(tmp_path):
    destination = tmp_path / 'drawing.png'
    render_scene({'shapes': [
        {'type': 'ellipse', 'points': [[.2, .2], [.5, .5]], 'color': '#ff0000'},
        {'type': 'polygon', 'points': [[.5, .5], [.7, .7], [.4, .8]], 'color': '#008000'},
        {'type': 'line', 'points': [[.1, .1], [.8, .8]], 'color': '#000000', 'width': 4}]}, destination)
    with Image.open(destination) as image:
        assert image.size == (800, 600)
        assert len(image.getcolors(480000)) >= 4


@pytest.mark.parametrize('shape', [
    {'type': 'shell', 'points': [[0, 0], [1, 1]]},
    {'type': 'line', 'points': [[-1, 0], [1, 1]]},
    {'type': 'ellipse', 'points': [[1, 1], [0, 0]]},
    {'type': 'line', 'points': [[0, 0], [float('nan'), 1]]},
    {'type': 'line', 'points': [[0, 0], [1, 1]], 'width': 100000}])
def test_invalid_scene_does_not_write(tmp_path, shape):
    destination = tmp_path / 'drawing.png'
    with pytest.raises(ValueError):
        render_scene({'shapes': [shape]}, destination)
    assert not destination.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize('matches', [True, False])
async def test_paint_hidden_extension_and_verified_memory(tmp_path, monkeypatch, matches):
    scene = {'shapes': [
        {'type': 'ellipse', 'points': [[.1, .1], [.4, .4]], 'color': 'red'},
        {'type': 'ellipse', 'points': [[.5, .5], [.8, .8]], 'color': 'green'}]}
    class Model:
        async def generate(self, request):
            assert request.free_only
            if request.role == 'VISION':
                assert request.privacy == 'LOCAL_ONLY'
                return ProviderResponse('LOCAL_OLLAMA', 'fixture', output=json.dumps({'matches': matches, 'description': 'Observed canvas'}))
            return ProviderResponse('LOCAL_OLLAMA', 'fixture', output=json.dumps(scene))
    def snapshot(target):
        artifact = next(tmp_path.glob('*.png'))
        return {'ok': True, 'title': artifact.stem + ' - Paint'}
    monkeypatch.setitem(sys.modules, 'edge_agent', SimpleNamespace(window_snapshot=snapshot, focus_window=lambda *args: {'ok': True},
        _safe_perceive_window=lambda snapshot, ocr: ({'ok': True}, Image.new('RGB', (800, 600), 'white'))))
    monkeypatch.setattr('nexora_os.backend.computer.illustration.shutil.which', lambda name: sys.executable)
    monkeypatch.setattr('nexora_os.backend.computer.illustration.subprocess.Popen', lambda *args: None)
    result = await create_illustration('draw a subject in Paint', Model(), tmp_path)
    assert result['ok'] is matches
    assert bool(list(tmp_path.glob('*.verified.json'))) is matches
