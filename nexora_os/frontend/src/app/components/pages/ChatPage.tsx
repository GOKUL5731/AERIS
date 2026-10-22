import React, { useEffect, useRef, useState } from "react";
import { Bot, Check, Copy, Loader2, Mic, Send, User, Workflow } from "lucide-react";
import { useAERIS } from "../../../context/AERISContext";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  verified?: boolean;
};

export function ChatPage() {
  const { sendCommand, busy, connected, voiceState, startVoice, agentSteps, brainState } = useAERIS();
  const [input, setInput] = useState("");
  const [workflowMode, setWorkflowMode] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "init",
      role: "assistant",
      content: "Hello — I am AERIS. Ask me to reason, build, inspect, or open a page.",
      timestamp: new Date().toLocaleTimeString(),
      verified: true,
    },
  ]);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, agentSteps.length]);

  async function handleSend() {
    const value = input.trim();
    if (!value || busy) return;
    setInput("");
    setMessages((items) => [
      ...items,
      { id: `u-${Date.now()}`, role: "user", content: value, timestamp: new Date().toLocaleTimeString() },
    ]);

    try {
      const result = await sendCommand(value, { workflow_enabled: workflowMode, speak: true });
      setMessages((items) => [
        ...items,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: result?.message || "Done.",
          timestamp: new Date().toLocaleTimeString(),
          verified: result?.ok,
        },
      ]);
    } catch (error) {
      setMessages((items) => [
        ...items,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content: error instanceof Error ? error.message : String(error),
          timestamp: new Date().toLocaleTimeString(),
          verified: false,
        },
      ]);
    }
  }

  async function copyMessage(message: ChatMessage) {
    await navigator.clipboard.writeText(message.content);
    setCopiedId(message.id);
    window.setTimeout(() => setCopiedId(null), 1400);
  }

  return (
    <main className="aeris-chat-page" aria-label="AERIS talk workspace">
      <header className="aeris-page-header">
        <div>
          <span className="aeris-kicker">Talk</span>
          <h1>AERIS conversation</h1>
        </div>
        <button
          className={workflowMode ? "is-active" : ""}
          onClick={() => setWorkflowMode((value) => !value)}
          aria-pressed={workflowMode}
        >
          <Workflow aria-hidden="true" />
          Workflow
        </button>
      </header>

      <section className="aeris-chat-stream">
        {messages.map((message) => {
          const isUser = message.role === "user";
          return (
            <article key={message.id} className={`aeris-message ${isUser ? "from-user" : "from-aeris"}`}>
              <div className="aeris-message-avatar" aria-hidden="true">
                {isUser ? <User /> : <Bot />}
              </div>
              <div className="aeris-message-body">
                <div>
                  <strong>{isUser ? "You" : "AERIS"}</strong>
                  <span>{message.timestamp}</span>
                  <button onClick={() => copyMessage(message)} aria-label="Copy message">
                    {copiedId === message.id ? <Check /> : <Copy />}
                  </button>
                </div>
                <p>{message.content}</p>
              </div>
            </article>
          );
        })}
        <div ref={endRef} />
      </section>

      {busy && (
        <div className="aeris-busy">
          <Loader2 aria-hidden="true" />
          <span>{brainState?.stage || "Processing"}</span>
          <small>{agentSteps.length} steps</small>
        </div>
      )}

      <footer className="aeris-chat-input">
        <button
          type="button"
          onClick={startVoice}
          disabled={!connected || busy}
          className={voiceState === "listening" ? "is-listening" : ""}
          aria-label="Voice input"
        >
          <Mic aria-hidden="true" />
        </button>
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") handleSend();
          }}
          placeholder={connected ? "Ask AERIS anything..." : "Backend offline"}
          disabled={!connected || busy}
        />
        <button type="button" onClick={handleSend} disabled={!connected || busy || !input.trim()} aria-label="Send">
          {busy ? <Loader2 aria-hidden="true" /> : <Send aria-hidden="true" />}
        </button>
      </footer>
    </main>
  );
}
