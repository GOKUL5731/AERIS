export type TranscriptionResult = {
  text: string;
  language?: string;
  duration_ms?: number;
  provider: string;
  model: string;
};

export type VoiceCapability = {
  id: "STT" | "TTS_ENGLISH" | "TTS_TAMIL" | string;
  status: "AVAILABLE" | "UNCONFIGURED" | "UNSUPPORTED" | "DEGRADED";
  provider?: string;
  model?: string;
  reason?: string;
};

