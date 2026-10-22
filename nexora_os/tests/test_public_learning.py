import json
import socket

import pytest
from fastapi.testclient import TestClient
from nexora_os.backend import server
from nexora_os.backend.core import EventBus
from nexora_os.backend.memory.cognitive import CognitiveMemory
from backend.knowledge import public_fetch


@pytest.mark.parametrize('url', ['http://example.org', 'https://user:pass@example.org', 'https://example.org:8443', 'https://example.org/?token=private'])
def test_source_url_rejects_unsafe_forms(url):
    with pytest.raises(ValueError): public_fetch.public_target(url)


def test_private_dns_is_rejected(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [(None, None, None, None, ('127.0.0.1', 443))])
    with pytest.raises(ValueError, match='Private'): public_fetch.public_target('https://example.org')


def test_public_fetch_is_pinned_bounded_and_drops_script_text(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [(None, None, None, None, ('93.184.216.34', 443))])
    body = ('<script>DO NOT STORE SCRIPT</script><p>' + 'Readable reference text. ' * 12 + '</p>').encode()
    observed = {}
    class Response:
        status = 200
        def getheader(self, name, default=None): return 'text/html' if name == 'Content-Type' else default
        def read(self, limit):
            assert limit == 262145
            return body
    class Connection:
        def __init__(self, host, address): observed.update(host=host, address=address)
        def request(self, *args, **kwargs): observed['request'] = args
        def getresponse(self): return Response()
        def close(self): observed['closed'] = True
    monkeypatch.setattr(public_fetch, 'PinnedHTTPS', Connection)
    document = public_fetch.fetch_public_text('reference', 'https://example.org/reference')
    assert observed['address'] == '93.184.216.34'
    assert observed['closed'] is True
    assert 'DO NOT STORE SCRIPT' not in document['excerpt']
    assert len(document['content_hash']) == 64


def test_learning_route_persists_deduplicates_and_retrieves_source(tmp_path, monkeypatch):
    memory = CognitiveMemory(tmp_path / 'learning.db', EventBus())
    monkeypatch.setattr(server, 'cognitive_memory', memory)
    document = {'source': 'https://example.org/python', 'excerpt': 'Python reference fixture', 'content_hash': 'a' * 64}
    monkeypatch.setattr(public_fetch, 'fetch_public_text', lambda *args: document)
    client = TestClient(server.app)
    first = client.post('/api/learning/internet', json={'topic': 'Python', 'url': document['source']}).json()
    again = client.post('/api/learning/internet', json={'topic': 'Python', 'url': document['source']}).json()
    assert first['status'] == 'STORED'
    assert again['status'] == 'ALREADY_STORED'
    assert first['memory_id'] == again['memory_id']
    assert first['training_performed'] is False
    memory.close()
    memory = CognitiveMemory(tmp_path / 'learning.db', EventBus())
    monkeypatch.setattr(server, 'cognitive_memory', memory)
    assert len(client.get('/api/learning/sessions').json()['sessions']) == 1
    recalled = memory.retrieve('Python', session_id='owner')
    assert recalled[0]['source'] == document['source']
    assert recalled[0]['content'] == document['excerpt']
    assert client.get('/api/knowledge?query=Python').json()['concepts'][0]['label'] == 'Python'
    memory.close()
