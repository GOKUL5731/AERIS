import type { Env } from "../types";
import type { ProviderDescriptor } from "../../../shared/contracts/provider";

export async function groqChat(env: Env, messages: Array<{role: string; content: string}>): Promise<string | null> {
  if (!env.GROQ_API_KEY) return null;
  try {
    const response = await fetch("https://api.groq.com/openai/v1/chat/completions", {
      method: "POST",
      headers: { Authorization: `Bearer ${env.GROQ_API_KEY}`, "Content-Type": "application/json" },
      body: JSON.stringify({ model: env.GROQ_MODEL || "openai/gpt-oss-20b", messages, max_completion_tokens: 1600 }),
      signal: AbortSignal.timeout(20000),
    });
    if (!response.ok) {
      console.warn("Groq request failed", response.status);
      return null;
    }
    const data = await response.json() as {choices?: Array<{message?: {content?: string}}>};
    return data.choices?.[0]?.message?.content?.trim() || null;
  } catch {
    console.warn("Groq network request failed");
    return null;
  }
}

export function groqProviderStatus(env: Env): ProviderDescriptor {
  if (!env.GROQ_API_KEY) {
    return {
      id: "groq",
      name: "Groq",
      health: "UNCONFIGURED",
      capabilities: ["chat", "reasoning", "structured_output", "tool_proposal", "stt"],
      reason: "GROQ_API_KEY is not configured as a Worker secret.",
    };
  }
  return {
    id: "groq",
    name: "Groq",
    health: "READY",
    capabilities: ["chat", "reasoning", "structured_output", "tool_proposal", "stt"],
  };
}
