import base64
import io

from PIL import Image

from nexora_os.backend.providers.base import ProviderRequest
from nexora_os.backend.providers.local_hf_vision import _extract_screen_payload, _point_to_control, _request_parts


def test_point_binds_only_to_nearby_observed_control():
    controls = [
        {"enabled": True, "screen_box": [0.1, 0.1, 0.3, 0.3]},
        {"enabled": True, "screen_box": [0.7, 0.7, 0.9, 0.9]},
    ]
    assert _point_to_control([0.2, 0.2], controls) == 0
    assert _point_to_control([0.8, 0.8], controls) == 1
    assert _point_to_control([0.5, 0.5], controls) is None


def test_request_parser_accepts_local_data_image_only():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 6), "red").save(buffer, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    text, image = _request_parts(ProviderRequest(messages=[{"role": "user", "content": [
        {"type": "text", "text": "inspect"},
        {"type": "image_url", "image_url": {"url": url}},
    ]}]))
    assert text == "inspect"
    assert image is not None and image.size == (8, 6)


def test_request_parser_does_not_fetch_remote_images():
    _, image = _request_parts(ProviderRequest(messages=[{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "https://example.com/private.png"}},
    ]}]))
    assert image is None


def test_screen_payload_ignores_json_examples_before_observation():
    text = 'Reply like {"control_id": 1}.\n' + '{"goal":"open view","controls":[{"screen_box":[0,0,1,1]}]}'
    assert _extract_screen_payload(text)["goal"] == "open view"
