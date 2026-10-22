"""Stable OpenCV camera diagnostics.

This module deliberately tests only camera open/read/FPS first. Face detection,
object detection, and OCR should be layered after this reports stable frames.
"""

from __future__ import annotations

import time
from typing import Any

from ..core import DebugLogger, EventBus


class CameraRuntime:
    """Small camera module for one-thing-at-a-time debugging."""

    def __init__(self, bus: EventBus, camera_index: int = 0) -> None:
        self.bus = bus
        self.camera_index = camera_index
        self.log = DebugLogger("camera")
        self.events_processed = 0
        self.log.started(camera_index=camera_index)
        self.bus.publish("camera.started", {"camera_index": camera_index}, source="camera")

    def probe(self, frames: int = 30, warmup: int = 5) -> dict[str, Any]:
        started = time.perf_counter()
        capture = None
        try:
            import cv2

            self.log.running(task="camera_probe", camera_index=self.camera_index, frames=frames)
            capture = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
            if not capture.isOpened():
                capture.release()
                capture = cv2.VideoCapture(self.camera_index)
            if not capture.isOpened():
                result = {
                    "ok": False,
                    "camera_index": self.camera_index,
                    "error": "cv2.VideoCapture did not open",
                    "latency_ms": self._elapsed_ms(started),
                }
                self.bus.publish("camera.open.failed", result, source="camera")
                self.log.error(result["error"])
                return result

            received = 0
            failed_reads = 0
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            fps_reported = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
            read_started = time.perf_counter()
            for index in range(frames + warmup):
                ok, frame = capture.read()
                if not ok or frame is None:
                    failed_reads += 1
                    continue
                if index >= warmup:
                    received += 1
                    if not width or not height:
                        height, width = frame.shape[:2]
            read_seconds = max(0.001, time.perf_counter() - read_started)
            measured_fps = round((received + warmup) / read_seconds, 2)
            result = {
                "ok": received > 0,
                "camera_index": self.camera_index,
                "frames_requested": frames,
                "frames_received": received,
                "failed_reads": failed_reads,
                "width": width,
                "height": height,
                "fps_reported": round(fps_reported, 2),
                "fps_measured": measured_fps,
                "latency_ms": self._elapsed_ms(started),
            }
            self.events_processed += received
            self.bus.publish("camera.frames.sampled", result, source="camera")
            self.log.response(**result)
            return result
        except Exception as exc:
            result = {"ok": False, "camera_index": self.camera_index, "error": str(exc), "latency_ms": self._elapsed_ms(started)}
            self.bus.publish("camera.error", result, source="camera")
            self.log.error(exc)
            return result
        finally:
            if capture is not None:
                capture.release()
                self.bus.publish("camera.released", {"camera_index": self.camera_index}, source="camera")

    def health(self) -> dict[str, Any]:
        return {
            "module": "camera",
            "alive": True,
            "latency": 0,
            "memory": 0,
            "events_processed": self.events_processed,
        }

    @staticmethod
    def _elapsed_ms(started: float) -> float:
        return round((time.perf_counter() - started) * 1000, 3)


__all__ = ["CameraRuntime"]
