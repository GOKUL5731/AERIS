"""Current-frame vision analysis pipeline with object and OCR adapters."""

from __future__ import annotations

import time
from typing import Any

from ..core import DebugLogger, EventBus


class VisionPipeline:
    """Analyzes live camera frames and returns structured visual observations."""

    def __init__(self, bus: EventBus, camera_index: int = 0) -> None:
        self.bus = bus
        self.camera_index = camera_index
        self.log = DebugLogger("vision")
        self.events_processed = 0
        self.log.started(camera_index=camera_index)
        self.bus.publish("vision.started", {"camera_index": camera_index}, source="vision")

    def analyze_current_view(
        self,
        *,
        frame: Any | None = None,
        intent_hint: str = "",
        enable_object_detection: bool = True,
        enable_ocr: bool = True,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        capture_source = "provided_frame"
        captured_at = time.time()
        if frame is None:
            self.bus.publish("vision.capture.requested", {"camera_index": self.camera_index}, source="vision")
            frame = self._capture_single_frame()
            capture_source = "camera"
            captured_at = time.time()

        frame_summary = self._summarize_frame(frame)
        objects = self._detect_objects(frame) if enable_object_detection else self._adapter_disabled("objects")
        ocr = self._run_ocr(frame) if enable_ocr else self._adapter_disabled("ocr")
        response = {
            "ok": True,
            "intent_hint": intent_hint,
            "capture_source": capture_source,
            "captured_at": captured_at,
            "used_current_visual_data": True,
            "frame": frame_summary,
            "objects": objects,
            "ocr": ocr,
            "scene": self._scene_summary(frame_summary, objects, ocr),
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
        self.events_processed += 1
        self.bus.publish("vision.analysis.completed", response, source="vision")
        self.log.response(capture_source=capture_source, object_status=objects["status"], ocr_status=ocr["status"])
        return response

    def health(self) -> dict[str, Any]:
        return {
            "module": "vision",
            "alive": True,
            "status": "running",
            "latency": 0,
            "memory": 0,
            "events_processed": self.events_processed,
        }

    def _capture_single_frame(self) -> Any:
        try:
            import cv2
        except ImportError as exc:
            self.bus.publish("vision.capture.error", {"error": str(exc), "error_type": "ImportError"}, source="vision")
            raise RuntimeError("OpenCV is required for live camera capture.") from exc
        capture = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(self.camera_index)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError("Unable to open camera for current-frame analysis.")
        try:
            ok, frame = capture.read()
            if not ok or frame is None:
                raise RuntimeError("Camera read returned no frame.")
            self.bus.publish("vision.capture.completed", {"camera_index": self.camera_index}, source="vision")
            return frame
        finally:
            capture.release()

    def _detect_objects(self, frame: Any) -> dict[str, Any]:
        try:
            import cv2
        except ImportError:
            return {
                "status": "unavailable",
                "provider": "opencv",
                "items": [],
                "error": "OpenCV not installed; object adapter unavailable.",
            }
        try:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            hog = cv2.HOGDescriptor()
            hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            detections, _weights = hog.detectMultiScale(gray, winStride=(8, 8), padding=(8, 8), scale=1.05)
            items = [
                {
                    "label": "person",
                    "confidence": 0.58,
                    "bbox": {"x": int(x), "y": int(y), "w": int(w), "h": int(h)},
                }
                for (x, y, w, h) in detections
            ]
            return {"status": "ok", "provider": "opencv_hog", "items": items}
        except Exception as exc:
            return {"status": "error", "provider": "opencv_hog", "items": [], "error": str(exc)}

    def _run_ocr(self, frame: Any) -> dict[str, Any]:
        try:
            import cv2
            import pytesseract
        except ImportError as exc:
            return {"status": "unavailable", "provider": "tesseract", "text": "", "lines": [], "error": str(exc)}
        try:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            text = pytesseract.image_to_string(gray).strip()
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            return {"status": "ok", "provider": "tesseract", "text": text, "lines": lines}
        except Exception as exc:
            return {"status": "error", "provider": "tesseract", "text": "", "lines": [], "error": str(exc)}

    @staticmethod
    def _summarize_frame(frame: Any) -> dict[str, Any]:
        shape = tuple(getattr(frame, "shape", (0, 0, 0)))
        height = int(shape[0]) if len(shape) > 0 else 0
        width = int(shape[1]) if len(shape) > 1 else 0
        channels = int(shape[2]) if len(shape) > 2 else 0
        brightness = None
        mean_callable = getattr(frame, "mean", None)
        if callable(mean_callable):
            try:
                brightness = round(float(mean_callable()), 3)
            except Exception:
                brightness = None
        return {"width": width, "height": height, "channels": channels, "brightness": brightness}

    @staticmethod
    def _scene_summary(frame: dict[str, Any], objects: dict[str, Any], ocr: dict[str, Any]) -> dict[str, Any]:
        object_count = len(objects.get("items", []))
        ocr_lines = len(ocr.get("lines", []))
        return {
            "object_count": object_count,
            "text_line_count": ocr_lines,
            "frame_quality": "valid" if frame.get("width", 0) > 0 and frame.get("height", 0) > 0 else "unknown",
            "observation_confidence": 0.65 if object_count or ocr_lines else 0.45,
        }

    @staticmethod
    def _adapter_disabled(name: str) -> dict[str, Any]:
        if name == "objects":
            return {"status": "disabled", "provider": "none", "items": []}
        return {"status": "disabled", "provider": "none", "text": "", "lines": []}


__all__ = ["VisionPipeline"]
