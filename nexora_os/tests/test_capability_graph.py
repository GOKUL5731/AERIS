from backend.brain.capability_gap_detector import CapabilityGapDetector
from backend.brain.capability_graph import CapabilityGraph


def test_video_editing_resolves_installed_provider():
    graph = CapabilityGraph()
    result = graph.resolve("video_editing", installed_names=["FFmpeg"])
    assert result["available"] is True
    assert result["selected"]["name"] == "FFmpeg"


def test_gap_detector_requires_approval_when_provider_missing():
    detector = CapabilityGapDetector()
    result = detector.detect("edit this video and export it", installed_names=[])
    assert result["capability"] == "video_editing"
    assert result["gap"] is True
    assert result["approval_required"] is True


def test_gap_detector_no_gap_for_installed_video_tool():
    detector = CapabilityGapDetector()
    result = detector.detect("trim my latest video", installed_names=["Shotcut"])
    assert result["capability"] == "video_editing"
    assert result["gap"] is False


def test_export_audio_does_not_select_video_editor():
    result = CapabilityGapDetector().detect("export this audio", ["Audacity"])
    assert result["capability"] == "audio_editing"
    assert result["gap"] is False


def test_partial_name_is_not_installation_evidence():
    graph = CapabilityGraph()
    assert graph.resolve("code_editing", ["Code"])["available"] is False
    assert graph.resolve("code_editing", ["Visual Studio Code"])["available"] is True
    assert graph.providers_for("code_editing")[0]["installed"] is False


def test_multiple_media_types_require_clarification():
    result = CapabilityGapDetector().detect("edit audio and video")
    assert result["needs_clarification"] is True
