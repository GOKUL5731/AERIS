"""Session-local, streaming Silero voice detection for the desktop microphone."""
from collections import deque
from math import pi, sqrt, tan

import numpy as np

RATE = 16000
FRAME = 512
BLOCK = FRAME * 3  # 96 ms per read
CONTEXT = 64


class RumbleFilter:
    """Second-order Butterworth high-pass, preserving state across microphone reads."""

    def __init__(self, cutoff=85):
        k = tan(pi * cutoff / RATE)
        self.b = 1 / (1 + sqrt(2) * k + k*k)
        self.a1 = 2 * (k*k - 1) * self.b
        self.a2 = (1 - sqrt(2)*k + k*k) * self.b
        self.z1 = self.z2 = 0.0

    def process(self, samples):
        z1, z2 = self.z1, self.z2
        b, a1, a2 = self.b, self.a1, self.a2
        output = np.empty_like(samples)
        for i, value in enumerate(samples.tolist()):
            x = b * value
            y = x + z1
            z1, z2 = z2 - 2*x - a1*y, x - a2*y
            output[i] = y
        self.z1, self.z2 = z1, z2
        return output


class SpeechGate:
    """Share the pinned faster-whisper ONNX weights, never a caller's recurrent state."""

    def __init__(self, short=False):
        from faster_whisper.vad import get_vad_model

        self.session = get_vad_model().session
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros_like(self.h)
        self.context = np.zeros(CONTEXT, dtype=np.float32)
        # Cascade two high-pass stages to attenuate persistent mains hum.
        self.filters = (RumbleFilter(), RumbleFilter())
        self.recent = deque(maxlen=8)
        self.blocks = deque(maxlen=10)
        self.started = False
        self.tail = 0
        self.silence_frames = 12 if short else 28
        self.finished = False

    def probabilities(self, audio):
        # Silero v6 expects each 32 ms frame prefixed with the preceding 4 ms.
        frames = audio.reshape(-1, FRAME)
        batch = np.empty((len(frames), FRAME + CONTEXT), dtype=np.float32)
        batch[0, :CONTEXT] = self.context
        batch[1:, :CONTEXT] = frames[:-1, -CONTEXT:]
        batch[:, CONTEXT:] = frames
        self.context[:] = frames[-1, -CONTEXT:]
        scores, self.h, self.c = self.session.run(None, {"input": batch, "h": self.h, "c": self.c})
        return scores.ravel()

    def feed(self, block):
        if self.finished or block.shape != (BLOCK,) or not np.isfinite(block).all():
            raise ValueError("Invalid speech block")
        clean = block
        for stage in self.filters:
            clean = stage.process(clean)
        self.blocks.append(clean)
        # Bring quiet headset speech into the detector's working range.
        # Limit gain, retain original dynamics for transcription and keep
        # the same speech confidence and duration requirements.
        gain = min(16.0, max(1.0, .055 / max(.001, float(np.max(np.abs(clean))))))
        for score in self.probabilities(clean * gain):
            self.recent.append(float(score))
            if not self.started and sum(p >= .5 for p in self.recent) >= 5:
                self.started = True
                self.blocks = deque(self.blocks)
            if self.started:
                self.tail = self.tail + 1 if score < .35 else 0
        self.finished = self.tail >= self.silence_frames
        return self.finished

    @property
    def pending(self):
        # A tentative onset can extend standby, but cannot authorize decoding.
        return not self.started and max(self.recent, default=0) >= .15

    def result(self):
        # Never interpret a partial utterance at timeout as a complete command.
        if not self.finished:
            return ""
        audio = np.concatenate(self.blocks)
        peak = float(np.max(np.abs(audio)))
        if peak < .0005:
            return ""
        return audio * min(48.0, max(1.0, .4/peak))
