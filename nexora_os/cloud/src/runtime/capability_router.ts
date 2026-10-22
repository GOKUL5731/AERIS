import type { IntentResult } from "../../../shared/contracts/command";

const EDGE_KEYWORDS = /\b(open|launch|start|focus|click|type|write|press|move|mouse|pointer|maximize|minimize|restore|close|manage|window|screenshot|screen|camera|webcam|vision|see|seeing|watch|gesture|hand|microphone|notepad|note\s*pad|calculator|chrome|edge|cursor|vscode|gmail|whatsapp|apps?|tasks?|task\s*manager|sleep|hibernate|shutdown|shut\s*down|restart|reboot|log\s*out|sign\s*out|edit|trim|cut|export|convert|compress|caption|subtitle|enhance|record|mix|render|design|draw|paint|photo\s*shop|photoshop|gimp|blender|davinci|resolve|kdenlive|shotcut|ffmpeg|obs|audacity|video|audio|image|photo|document|presentation|spreadsheet|pdf|file)\b/i;
const MEDIA_KEYWORDS = /\b(generate|create|make)\b.*\b(image|picture|photo|art|video|clip|movie)\b|\b(image|video)\s+generation\b/i;

export function classifyCommand(input: string, context: { lastTarget?: string } = {}): IntentResult {
  const text = input.trim();
  // Mentioning a device or application in a question is not an instruction to control it.
  const informational = /^(?:what|why|when|where|who|how\s+(?:do|does|can|to|is)|explain|describe|teach|tell\s+me\s+about|write\s+about|learn\s+about)\b/i.test(text);
  const livePerception = /^(?:what\s+(?:do\s+you|can\s+you)\s+see|can\s+you\s+see|describe\s+(?:my|the)\s+(?:screen|desktop|system|window|camera))\b/i.test(text);
  if (informational && !(context.lastTarget && /^write\s+about\b/i.test(text)) && !livePerception) {
    return { intent: "cloud.reasoning", confidence: 0.85, requires_edge: false,
      required_capabilities: ["GENERATION"], risk: "low" };
  }
  if (MEDIA_KEYWORDS.test(text) && !/\b(edit|trim|cut|export|convert|compress|caption|subtitle|open|use)\b/i.test(text)) {
    return {
      intent: "cloud.media_generation",
      confidence: 0.74,
      requires_edge: false,
      required_capabilities: ["MEDIA_GENERATION"],
      risk: "low",
    };
  }
  const requiresEdge = EDGE_KEYWORDS.test(text) || /^(?:inspect controls|fill ")/i.test(text)
    || Boolean(context.lastTarget && /\bmake\s+(?:it|that|this)\s+bigger\b/i.test(text));
  if (requiresEdge) {
    return {
      intent: "edge.control",
      confidence: 0.78,
      requires_edge: true,
      required_capabilities: ["WINDOWS_EDGE"],
      risk: /\b(delete|send|purchase|payment|credential|password|shutdown|shut\s*down|restart|reboot|hibernate|sleep|end\s+all|kill|taskkill)\b/i.test(text) ? "high" : "medium",
    };
  }
  return {
    intent: "cloud.reasoning",
    confidence: 0.62,
    requires_edge: false,
    required_capabilities: ["GENERATION"],
    risk: "low",
  };
}
