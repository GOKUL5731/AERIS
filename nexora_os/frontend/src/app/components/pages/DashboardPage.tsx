import React, { useMemo, useState } from "react";
import { Brain, Database, MessageSquare, Send, Sparkles, Zap } from "lucide-react";
import { useAERIS } from "../../../context/AERISContext";

const quickLenses = [
  { tab: "chat", label: "Talk", icon: MessageSquare },
  { tab: "brain", label: "Brain", icon: Brain },
  { tab: "memory", label: "Memory", icon: Database },
  { tab: "automation", label: "Actions", icon: Zap },
];

const routeAliases: Record<string, string[]> = {
  chat: ["chat", "talk", "message", "ask"],
  brain: ["brain", "reasoning", "cognitive"],
  memory: ["memory", "memories", "remember"],
  knowledge: ["knowledge", "facts"],
  projects: ["project", "projects", "files"],
  agents: ["agent", "agents", "workers"],
  workflows: ["workflow", "workflows", "flow", "flows"],
  automation: ["automation", "action", "actions"],
  computer: ["computer", "control", "mouse"],
  vision: ["vision", "camera"],
  voice: ["voice", "mic", "audio"],
  settings: ["settings"],
  "pet-g": ["pet", "companion"],
};

function resolveLens(value: string) {
  const normalized = value.toLowerCase();
  return Object.entries(routeAliases).find(([, aliases]) =>
    aliases.some((alias) => normalized.includes(alias)),
  )?.[0];
}

export function DashboardPage({ onNavigate }: { onNavigate?: (tab: string) => void }) {
  const { connected, status, brainState, busy, error, sendCommand, lastMessage } = useAERIS();
  const [command, setCommand] = useState("");
  const [localReply, setLocalReply] = useState("");

  const stateLabel = useMemo(() => {
    if (!connected) return "Offline";
    if (busy) return "Thinking";
    return brainState?.stage?.replaceAll("_", " ") || "Ready";
  }, [brainState?.stage, busy, connected]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const value = command.trim();
    if (!value || busy) return;

    const lens = resolveLens(value);
    if (lens && onNavigate) {
      onNavigate(lens);
      setLocalReply(`Opened ${lens.replace("-", " ")}.`);
      setCommand("");
      return;
    }

    if (!connected) {
      setLocalReply("AERIS runtime is offline. Start the backend before sending commands.");
      return;
    }

    const result = await sendCommand(value);
    if (result) {
      setLocalReply(result.message || "AERIS accepted the request.");
      setCommand("");
    }
  }

  return (
    <main className="aeris-home" aria-labelledby="aeris-home-title">
      <section className="aeris-home-card">
        <span className="aeris-kicker">AERIS</span>
        <h1 id="aeris-home-title">Quiet command center.</h1>
        <p>
          Ask for what you need, or open a lens. The dashboard stays minimal until
          you request a specific page.
        </p>

        <form className="aeris-home-command" onSubmit={submit}>
          <Sparkles aria-hidden="true" />
          <input
            value={command}
            onChange={(event) => setCommand(event.target.value)}
            placeholder="Ask AERIS, or type “open memory”, “show brain”, “talk”…"
            aria-label="Ask AERIS or open a page"
          />
          <button disabled={busy || !command.trim()} aria-label="Send to AERIS">
            <Send aria-hidden="true" />
          </button>
        </form>

        {(localReply || error || lastMessage) && (
          <div className="aeris-home-reply">
            <span className="aeris-kicker">Response</span>
            <p>{error || localReply || lastMessage}</p>
          </div>
        )}

        <div className="aeris-home-lenses" aria-label="Quick pages">
          {quickLenses.map((lens) => {
            const Icon = lens.icon;
            return (
              <button key={lens.tab} onClick={() => onNavigate?.(lens.tab)}>
                <Icon aria-hidden="true" />
                {lens.label}
              </button>
            );
          })}
        </div>

        <div className="aeris-home-status">
          <span>{stateLabel}</span>
          {connected && <span>CPU {Math.round(status?.cpu ?? 0)}%</span>}
          {connected && <span>RAM {Math.round(status?.ram ?? 0)}%</span>}
        </div>
      </section>
    </main>
  );
}
