import io
import json
from email.message import Message

import pytest

from nexora_os.backend.computer.reference_images import find_google_reference_image, find_reference_image


class Response(io.BytesIO):
    def __init__(self, data, content_type='application/json'):
        super().__init__(data)
        self.headers = Message()
        self.headers['Content-Type'] = content_type


def test_commons_reference_is_bounded_and_attributed():
    payload = {'query': {'pages': {'1': {
        'title': 'File:Flower.jpg',
        'imageinfo': [{
            'mime': 'image/jpeg', 'width': 800, 'height': 600,
        'thumburl': 'https://thumb.wikimedia.org/example/flower.jpg',
            'descriptionurl': 'https://commons.wikimedia.org/wiki/File:Flower.jpg',
            'extmetadata': {'LicenseShortName': {'value': 'CC BY 4.0'}, 'Artist': {'value': 'Example'}},
        }],
    }}}}
    calls = []
    def opener(request, timeout):
        calls.append((request.full_url, timeout))
        if 'w/api.php' in request.full_url:
            return Response(json.dumps(payload).encode())
        return Response(b'jpeg-data', 'image/jpeg')
    result = find_reference_image('flower', opener=opener)
    assert result['bytes'] == b'jpeg-data'
    assert result['license'] == 'CC BY 4.0'
    assert result['source_page'].startswith('https://commons.wikimedia.org/')
    assert len(calls) == 2


@pytest.mark.parametrize('query', ['', 'x', 'https://example.test/image'])
def test_reference_query_rejects_unsafe_or_useless_input(query):
    with pytest.raises(ValueError):
        find_reference_image(query, opener=lambda *args, **kwargs: None)


def test_reference_rejects_untrusted_image_host():
    payload = {'query': {'pages': {'1': {'title': 'File:X.jpg', 'imageinfo': [{
        'mime': 'image/jpeg', 'width': 800, 'height': 600,
        'thumburl': 'https://example.test/image.jpg',
    }]}}}}
    with pytest.raises(ValueError, match='No suitable'):
        find_reference_image('flower', opener=lambda *args, **kwargs: Response(json.dumps(payload).encode()))


def test_google_reference_uses_safe_search_thumbnail():
    payload = {'items': [{'title': 'Sunflower', 'link': 'https://example.org/full.jpg',
        'displayLink': 'example.org', 'image': {
            'thumbnailLink': 'https://encrypted-tbn1.gstatic.com/images?q=test',
            'contextLink': 'https://example.org/sunflower'}}]}
    def opener(request, timeout):
        if request.full_url.startswith('https://customsearch.googleapis.com/'):
            return Response(json.dumps(payload).encode())
        return Response(b'google-thumb', 'image/jpeg')
    result = find_google_reference_image('sunflower', 'key', 'engine', opener)
    assert result['search_provider'] == 'google'
    assert result['bytes'] == b'google-thumb'
