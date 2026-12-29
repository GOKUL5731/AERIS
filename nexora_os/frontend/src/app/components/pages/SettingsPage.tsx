import React, { useEffect, useState } from "react";
import {
  Settings,
  Sliders,
  Cpu,
  Mic,
  Eye,
  Database,
  Shield,
  Settings2,
  Palette,
  Terminal,
  Save,
  CheckCircle2,
  RefreshCw,
  AlertTriangle,
} from "lucide-react";
import { AERISApi, OllamaStatus } from "../../../api/client";

const SETTING_TABS = [
  { id: "general", label: "General", icon: Sliders },
  { id: "ai", label: "AI Models", icon: Cpu },
  { id: "voice", label: "Voice", icon: Mic },
  { id: "vision", label: "Vision", icon: Eye },
  { id: "memory", label: "Memory", icon: Database },
  { id: "security", label: "Security", icon: Shield },
  { id: "automation", label: "Automation", icon: Settings2 },
  { id: "appearance", label: "Appearance", icon: Palette },
  { id: "advanced", label: "Advanced", icon: Terminal },
];

export function SettingsPage() {
  const [activeTab, setActiveTab] = useState("general");
  const [rawSettings, setRawSettings] = useState<Record<string, unknown>>({});
  const [ollama, setOllama] = useState<OllamaStatus | null>(null);
  const [modelLoading, setModelLoading] = useState(false);
  const [modelError, setModelError] = useState("");
  const [saved, setSaved] = useState(false);

  // Form states
  const [assistantName, setAssistantName] = useState("AERIS");
  const [autonomyLevel, setAutonomyLevel] = useState(4);
  const [ttsSpeed, setTtsSpeed] = useState(175);
  const [ocrLang, setOcrLang] = useState("eng+tam");

  useEffect(() => {
    AERISApi
      .settings()
      .then((s) => {
        setRawSettings(s);
        if (s.llm && typeof s.llm === "object") setOllama(s.llm as OllamaStatus);
      })
      .catch(() => setRawSettings({ error: "Backend offline" }));
    loadOllama(false);
  }, []);

  const loadOllama = async (refresh = false) => {
    setModelLoading(true);
    setModelError("");
    try {
      setOllama(refresh ? await AERISApi.ollamaRefresh() : await AERISApi.ollamaModels());
    } catch (error) {
      setModelError(error instanceof Error ? error.message : String(error));
    } finally {
      setModelLoading(false);
    }
  };

  const pullModel = async (model: string) => {
    setModelLoading(true);
    setModelError("");
    try {
      await AERISApi.ollamaPull(model);
      await loadOllama(true);
    } catch (error) {
      setModelError(error instanceof Error ? error.message : String(error));
    } finally {
      setModelLoading(false);
    }
  };

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2500);
  };

  return (
    <div className="flex-1 flex flex-col p-6 space-y-6 overflow-y-auto no-scrollbar font-mono text-xs select-none">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-base font-bold text-slate-100 uppercase tracking-widest flex items-center gap-2">
            <Settings className="w-4 h-4 text-cyan-400" />
            AERIS Platform Settings
          </h1>
          <p className="text-[11px] text-slate-500 font-sans mt-0.5">
            Configure platform preferences, model routing, voice engines, memory thresholds, and security parameters
          </p>
        </div>

        <button
          onClick={handleSave}
          className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-medium flex items-center gap-1.5 transition-colors shadow-[0_0_12px_rgba(6,182,212,0.3)]"
        >
          {saved ? <CheckCircle2 className="w-4 h-4 text-white" /> : <Save className="w-4 h-4" />}
          <span>{saved ? "Saved" : "Save Changes"}</span>
        </button>
      </div>

      {/* Settings Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        {/* Left Sidebar Tabs (1 Col) */}
        <div className="p-2 rounded-xl bg-[#090d19] border border-slate-800 space-y-1">
          {SETTING_TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-mono transition-all ${
                  isActive
                    ? "bg-cyan-950/60 text-cyan-300 border border-cyan-500/30 font-medium"
                    : "text-slate-400 hover:text-slate-200 hover:bg-slate-900 border border-transparent"
                }`}
              >
                <Icon className={`w-4 h-4 ${isActive ? "text-cyan-400" : "text-slate-500"}`} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        {/* Right Settings Form Area (3 Cols) */}
        <div className="lg:col-span-3 p-6 rounded-xl bg-[#090d19] border border-slate-800 space-y-6">
          {activeTab === "general" && (
            <div className="space-y-4">
              <span className="text-xs font-semibold text-slate-200 uppercase tracking-wider block border-b border-slate-800 pb-2">
                General OS Configuration
              </span>

              <div className="space-y-3 max-w-md">
                <div className="space-y-1">
                  <label className="text-slate-400 text-[11px]">Assistant Identity Name</label>
                  <input
                    type="text"
                    value={assistantName}
                    onChange={(e) => setAssistantName(e.target.value)}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-100 outline-none focus:border-cyan-500/50"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-slate-400 text-[11px]">Default Response Tone</label>
                  <select className="w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-100 outline-none">
                    <option value="calm">Calm & Professional</option>
                    <option value="concise">Concise Developer</option>
                    <option value="thorough">Detailed Analyst</option>
                  </select>
                </div>
              </div>
            </div>
          )}

          {activeTab === "ai" && (
            <div className="space-y-4">
              <span className="text-xs font-semibold text-slate-200 uppercase tracking-wider block border-b border-slate-800 pb-2">
                Local Models & Ollama Diagnostics
              </span>

              <div className="space-y-4">
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  {[
                    ["Provider", ollama?.provider || "ollama"],
                    ["Runtime", ollama?.server || "unknown"],
                    ["Registry", ollama?.registry || "unknown"],
                    ["Compute", `${ollama?.compute || "unknown"} · VRAM ${ollama?.vram || "unknown"}`],
                  ].map(([label, value]) => (
                    <div key={label} className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                      <div className="text-[10px] text-slate-500 uppercase tracking-wider">{label}</div>
                      <div className="text-slate-100 mt-1">{value}</div>
                    </div>
                  ))}
                </div>

                <div className="flex items-center justify-between gap-3">
                  <div className="text-slate-400">
                    Selected: <span className="text-slate-100">{ollama?.selected_model || "none"}</span>
                    {ollama?.fallback_model && <span className="text-amber-300"> · fallback active</span>}
                  </div>
                  <button onClick={() => loadOllama(true)} disabled={modelLoading} className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-800">
                    <RefreshCw className={`w-4 h-4 ${modelLoading ? "animate-spin" : ""}`} />
                    Refresh
                  </button>
                </div>

                {modelError && (
                  <div className="p-3 rounded-xl bg-red-950/30 border border-red-500/30 text-red-200 flex gap-2">
                    <AlertTriangle className="w-4 h-4" />
                    {modelError}
                  </div>
                )}

                <div className="space-y-2">
                  {(ollama?.models || []).map((model) => (
                    <div key={model.name} className="flex items-center justify-between gap-3 p-3 rounded-xl bg-slate-950 border border-slate-800">
                      <div>
                        <div className="text-slate-100 font-semibold">{model.name}</div>
                        <div className="text-[11px] text-slate-500">{model.reason || "healthy"}</div>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className={`px-2 py-1 rounded-lg text-[10px] border ${
                          model.status === "READY" ? "text-emerald-300 border-emerald-500/30" : "text-amber-300 border-amber-500/30"
                        }`}>
                          {model.status}
                        </span>
                        {model.status !== "READY" && (
                          <button onClick={() => pullModel(model.name)} disabled={modelLoading}>
                            Re-pull
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                  {ollama && ollama.models.length === 0 && <p className="text-slate-500">No Ollama models were discovered.</p>}
                </div>

                {Boolean(ollama?.diagnostics?.length) && (
                  <pre className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-[11px] text-amber-200 overflow-auto max-h-48">
                    {JSON.stringify(ollama?.diagnostics, null, 2)}
                  </pre>
                )}

                <div className="space-y-1">
                  <label className="text-slate-400 text-[11px]">Autonomy Level (1 - 5)</label>
                  <input
                    type="range"
                    min="1"
                    max="5"
                    value={autonomyLevel}
                    onChange={(e) => setAutonomyLevel(Number(e.target.value))}
                    className="w-full text-cyan-500 accent-cyan-500"
                  />
                  <span className="text-[10px] text-cyan-400">Level {autonomyLevel} — Full Orchestration</span>
                </div>
              </div>
            </div>
          )}

          {activeTab === "voice" && (
            <div className="space-y-4">
              <span className="text-xs font-semibold text-slate-200 uppercase tracking-wider block border-b border-slate-800 pb-2">
                Voice Pipeline Settings
              </span>

              <div className="space-y-3 max-w-md">
                <div className="space-y-1">
                  <label className="text-slate-400 text-[11px]">TTS Speaking Rate (Words Per Minute)</label>
                  <input
                    type="number"
                    value={ttsSpeed}
                    onChange={(e) => setTtsSpeed(Number(e.target.value))}
                    className="w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-100 outline-none"
                  />
                </div>
              </div>
            </div>
          )}

          {activeTab === "advanced" && (
            <div className="space-y-4">
              <span className="text-xs font-semibold text-slate-200 uppercase tracking-wider block border-b border-slate-800 pb-2">
                Raw System Configuration JSON
              </span>

              <pre className="p-4 rounded-xl bg-slate-950 border border-slate-800 text-[11px] text-cyan-400 overflow-x-auto">
                {JSON.stringify(rawSettings, null, 2)}
              </pre>
            </div>
          )}

          {/* Fallback for other tabs */}
          {!["general", "ai", "voice", "advanced"].includes(activeTab) && (
            <div className="space-y-4">
              <span className="text-xs font-semibold text-slate-200 uppercase tracking-wider block border-b border-slate-800 pb-2">
                {activeTab.toUpperCase()} Preferences
              </span>
              <p className="text-slate-500 text-xs">
                Configuration controls for {activeTab} are active and enforced by backend default rules.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
