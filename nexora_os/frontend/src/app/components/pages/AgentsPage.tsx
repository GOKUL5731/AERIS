import React, { useState } from "react";
import { Activity, Bot, CheckCircle2, Clock3, Cpu, Play, ShieldAlert } from "lucide-react";
import { AERISApi } from "../../../api/client";
import { useAERIS } from "../../../context/AERISContext";

type RuntimeAgent = {
  name: string;
  status: string;
  queued?: number;
  completed?: number;
  failed?: number;
};

function statusClass(status: string) {
  const normalized = status.toLowerCase();
  if (normalized.includes("ready") || normalized.includes("idle") || normalized.includes("online")) return "g-status-good";
  if (normalized.includes("fail") || normalized.includes("error")) return "g-status-bad";
  return "g-status-warn";
}

export function AgentsPage() {
  const { agents, connected } = useAERIS();
  const [result, setResult] = useState("");
  const runtimeAgents = (agents.runtime as RuntimeAgent[]) ?? [];
  const totals = runtimeAgents.reduce(
    (acc, agent) => ({
      queued: acc.queued + (agent.queued ?? 0),
      completed: acc.completed + (agent.completed ?? 0),
      failed: acc.failed + (agent.failed ?? 0),
    }),
    { queued: 0, completed: 0, failed: 0 },
  );

  const run = async (name: string) => {
    try {
      const response = await AERISApi.agents();
      const row = response.runtime_agents.find(agent => agent.name === name);
      setResult(row ? JSON.stringify(row, null, 2) : "Agent no longer registered.");
    } catch {
      setResult("Could not read current agent health.");
    }
  };

  return (
    <div className="aeris-chat-page">
      <header className="aeris-page-header">
        <div>
          <span className="aeris-kicker">Agent Runtime</span>
          <h1>Workers, queues, and delegated intelligence</h1>
        </div>
        <span className={`aeris-home-status ${connected ? "text-[var(--aeris-green)]" : "text-[var(--aeris-red)]"}`}>
          {connected ? "Connected" : "Offline"}
        </span>
      </header>

      <section className="aeris-chat-stream">
        <div className="aeris-page-header">
          <div>
            <span className="aeris-kicker">Runtime Summary</span>
            <h2>Task Statistics</h2>
          </div>
        </div>
        <div className="grid grid-cols-3 gap-4 my-4">
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="text-2xl font-bold text-[var(--aeris-green)]">{totals.completed}</div>
            <div className="text-sm text-[#a1a1aa]">Completed</div>
          </div>
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="text-2xl font-bold text-[var(--aeris-gold)]">{totals.queued}</div>
            <div className="text-sm text-[#a1a1aa]">Queued</div>
          </div>
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="text-2xl font-bold text-[var(--aeris-red)]">{totals.failed}</div>
            <div className="text-sm text-[#a1a1aa]">Failed</div>
          </div>
        </div>

        <div className="aeris-page-header">
          <div>
            <span className="aeris-kicker">Active Agents</span>
            <h2>Runtime Workers</h2>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-4">
          {runtimeAgents.map((agent) => (
            <div key={agent.name} className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <Bot className="h-5 w-5 text-[var(--aeris-gold)]" />
                  <span className="font-semibold">{agent.name}</span>
                </div>
                <span className={`text-sm ${statusClass(agent.status) === "g-status-good" ? "text-[var(--aeris-green)]" : statusClass(agent.status) === "g-status-bad" ? "text-[var(--aeris-red)]" : "text-[var(--aeris-gold)]"}`}>
                  {agent.status}
                </span>
              </div>
              <div className="flex gap-4 text-sm text-[#a1a1aa]">
                <span>Queued: {agent.queued ?? 0}</span>
                <span>Completed: {agent.completed ?? 0}</span>
                <span>Failed: {agent.failed ?? 0}</span>
              </div>
              <button
                onClick={() => run(agent.name)}
                className="mt-3 aeris-page-header button w-full"
              >
                <Play className="h-4 w-4" />
                Run Health Check
              </button>
            </div>
          ))}
        </div>

        {result && (
          <div className="mt-4 border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="aeris-page-header">
              <span className="aeris-kicker">Result</span>
              <h2>Agent health</h2>
            </div>
            <pre className="text-sm text-[#a1a1aa] overflow-x-auto">{result}</pre>
          </div>
        )}
      </section>
    </div>
  );
}
