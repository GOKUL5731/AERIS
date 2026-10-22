import json
import io
import base64
import pytest
from PIL import Image

from nexora_os.screen_planner import propose_control, validate_proposal
from nexora_os.backend.providers.base import ProviderResponse
from nexora_os.screen_planner import masked_control_image


def test_control_image_masks_editor_and_secret_regions():
    frame = Image.new('RGB', (100, 100), 'white')
    controls = [{'name': 'File', 'role': 'MenuItemControl', 'left': 0, 'top': 0, 'right': 10, 'bottom': 10},
                {'name': 'Document', 'role': 'EditControl', 'left': 20, 'top': 20, 'right': 40, 'bottom': 40},
                {'name': 'gsk_abcdefghijklmnopqrstuv', 'role': 'TextControl', 'left': 50, 'top': 50, 'right': 60, 'bottom': 60}]
    encoded = masked_control_image(frame, {'left': 0, 'top': 0}, controls)
    decoded = Image.open(io.BytesIO(base64.b64decode(encoded.split(',')[1])))
    assert decoded.getpixel((4, 4))[0] > 220
    assert decoded.getpixel((30, 30))[0] < 20
    assert decoded.getpixel((55, 55))[0] < 20


@pytest.mark.asyncio
async def test_image_grounding_stays_local_without_explicit_cloud_approval(tmp_path, monkeypatch):
    monkeypatch.setenv('AERIS_SCREEN_VISION', 'true')
    monkeypatch.delenv('AERIS_APPROVED_SCREEN_APPS', raising=False)
    monkeypatch.delenv('AERIS_APPROVED_SCREEN_PROVIDERS', raising=False)
    class Model:
        async def generate(self, request):
            self.request = request
            return ProviderResponse('TEST', 'fixture', output='{"control_id":0,"method":"pointer"}')
    model = Model()
    controls = [{**CONTROLS[0], 'left': 0, 'top': 0, 'right': 10, 'bottom': 10}]
    result = await propose_control('show document commands', 'editor', 'frame', controls, tmp_path, model,
        frame=Image.new('RGB', (100, 100), 'white'), frame_bounds={'left': 0, 'top': 0})
    assert result['input_mode'] == 'LOCAL_WINDOW_IMAGE'
    assert model.request.privacy == 'LOCAL_ONLY'
    assert model.request.approved_cloud_vision_providers == []
    assert model.request.role == 'VISION'
    assert model.request.messages[-1]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,')
    monkeypatch.setenv('AERIS_APPROVED_SCREEN_APPS', 'editor')
    monkeypatch.setenv('AERIS_APPROVED_SCREEN_PROVIDERS', 'OPENROUTER')
    await propose_control('show document commands', 'editor', 'frame', controls, tmp_path, model,
        frame=Image.new('RGB', (100, 100), 'white'), frame_bounds={'left': 0, 'top': 0})
    assert model.request.approved_cloud_vision_providers == ['OPENROUTER']
    assert model.request.privacy == 'NORMAL'


def test_ocr_proposal_preserves_observed_source():
    result = validate_proposal({'control_id': 0, 'method': 'pointer'}, [{**CONTROLS[0], 'source': 'ocr'}])
    assert result['control']['source'] == 'ocr'


def test_value_postcondition_must_reference_unique_observed_uia_control():
    controls = [{"name": "Evaluate", "role": "ButtonControl"}, {"name": "Result", "role": "EditControl"}]
    proposal = {"control_id": 0, "expect_value": {"control_id": 1, "value": "12"}}
    assert validate_proposal(proposal, controls)["control"]["expect_value"] == {"name": "Result", "value": "12"}
    for changed in ([controls[0]], controls + [controls[1]],
                    [controls[0], {**controls[1], "source": "ocr"}],
                    [controls[0], {**controls[1], "is_password": True}]):
        assert validate_proposal(proposal, changed)["status"] == "INVALID_POSTCONDITION"
    assert validate_proposal({**proposal, "expect_visible": "Done"}, controls)["status"] == "INVALID_POSTCONDITION"


def test_label_proposal_requires_unique_observed_accessibility_id():
    controls = [{"name": "Evaluate"}, {"name": "Display is 0", "automation_id": "results"}]
    proposal = {"control_id": 0, "expect_label": {"control_id": 1, "name": "Display is 12"}}
    assert validate_proposal(proposal, controls)["control"]["expect_label"] == {"automation_id": "results", "name": "Display is 12"}
    for changed in (controls + [controls[1]], [controls[0], {"name": "Display is 0"}],
                    [controls[0], {**controls[1], "source": "ocr"}]):
        assert validate_proposal(proposal, changed)["status"] == "INVALID_POSTCONDITION"

CONTROLS = [{"name": "File", "role": "MenuItemControl", "enabled": True},
            {"name": "Delete", "role": "ButtonControl", "enabled": True}]


@pytest.mark.parametrize("proposal, expected", [
    ({"control_id": 30}, "UNGROUNDED_TARGET"),
    ({"control_id": True}, "INVALID_PROPOSAL"),
    ({"control_id": 1}, "CONFIRMATION_REQUIRED"),
    ({"control_id": 0, "method": "shell"}, "UNSUPPORTED_METHOD"),
    ({"control_id": 0, "expect_visible": {}}, "INVALID_POSTCONDITION"),
])
def test_proposals_cannot_invent_targets_or_bypass_control_gates(proposal, expected):
    assert validate_proposal(proposal, CONTROLS)["status"] == expected


@pytest.mark.asyncio
async def test_screen_context_is_local_unless_application_and_provider_are_approved(tmp_path, monkeypatch):
    class Model:
        async def generate(self, request):
            self.request = request
            return ProviderResponse("LOCAL_COMPATIBLE", "fixture", output=json.dumps({"control_id": 0, "expect_visible": "Open"}))
    model = Model()
    result = await propose_control("show document commands", "editor", "frame_1", CONTROLS, tmp_path, model)
    assert result["control"]["name"] == "File"
    assert result["control"]["expect_visible"] == "Open"
    assert model.request.privacy == "LOCAL_ONLY"
    assert model.request.allowed_providers == ["LOCAL_HF_VISION", "LOCAL_COMPATIBLE", "LOCAL_OLLAMA"]
    monkeypatch.setenv("AERIS_APPROVED_SCREEN_APPS", "editor")
    monkeypatch.setenv("AERIS_APPROVED_SCREEN_PROVIDERS", "OPENROUTER")
    await propose_control("show document commands", "editor", "frame_2", CONTROLS, tmp_path, model)
    assert model.request.allowed_providers == ["LOCAL_HF_VISION", "LOCAL_COMPATIBLE", "LOCAL_OLLAMA", "OPENROUTER"]
    assert model.request.free_only is True


@pytest.mark.asyncio
async def test_no_model_call_for_missing_observation_or_protected_command(tmp_path):
    class Model:
        async def generate(self, request):
            pytest.fail("No model call should occur")
    assert (await propose_control("delete account", "editor", "frame", CONTROLS, tmp_path, Model()))["status"] == "CONFIRMATION_REQUIRED"
    assert (await propose_control("open menu", "editor", "", CONTROLS, tmp_path, Model()))["status"] == "OBSERVATION_UNAVAILABLE"
