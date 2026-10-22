import React, { useEffect, useState } from "react";
import { Database, Network, Search, Sparkles } from "lucide-react";
import { AERISApi, NetworkNode } from "../../../api/client";
import { useAERIS } from "../../../context/AERISContext";

const MEMORY_CATEGORIES = [
  { id: "all", label: "All" },
  { id: "preference", label: "Preferences" },
  { id: "failure", label: "Failures" },
  { id: "workflow", label: "Workflows" },
  { id: "episodic", label: "Episodic" },
  { id: "semantic", label: "Semantic" },
  { id: "general", label: "General" },
];

type TypedMemory = {
  id: number;
  content: string;
  summary: string;
  memory_type: string;
  tags: string[];
};

export function MemoryPage() {
  const { memoryItems, memoryCount, refreshMemory } = useAERIS();
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [network, setNetwork] = useState<NetworkNode[]>([]);
  const [reflection, setReflection] = useState("");
  const [typedMemories, setTypedMemories] = useState<TypedMemory[]>([]);

  useEffect(() => {
    AERISApi.memoryNetwork().then((result) => setNetwork(result.nodes || [])).catch(() => setNetwork([]));
  }, [memoryCount]);

  useEffect(() => {
    if (selectedCategory === "all") return;
    AERISApi.memoryByType(selectedCategory, 30)
      .then((result) => setTypedMemories(result.items || []))
      .catch(() => setTypedMemories([]));
  }, [selectedCategory]);

  const displayItems = selectedCategory === "all" ? memoryItems : typedMemories;

  async function runReflection() {
    const result = await AERISApi.memoryReflect(query);
    setReflection(result.reflection || "No reflection was returned.");
  }

  return (
    <main className="aeris-memory-page">
      <header className="aeris-page-header">
        <div>
          <span className="aeris-kicker">Memory</span>
          <h1>Cognitive memory</h1>
        </div>
        <span className="aeris-page-count">{memoryCount} chunks</span>
      </header>

      <section className="aeris-memory-toolbar">
        <div>
          <Search aria-hidden="true" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") refreshMemory(query);
            }}
            placeholder="Search memory..."
            aria-label="Search memory"
          />
          <button onClick={() => refreshMemory(query)} aria-label="Search">
            Search
          </button>
        </div>
        <button onClick={runReflection}>
          <Sparkles aria-hidden="true" />
          Reflect
        </button>
      </section>

      <nav className="aeris-memory-tabs" aria-label="Memory categories">
        {MEMORY_CATEGORIES.map((category) => (
          <button
            key={category.id}
            onClick={() => setSelectedCategory(category.id)}
            className={selectedCategory === category.id ? "is-active" : ""}
          >
            {category.label}
          </button>
        ))}
      </nav>

      {reflection && <section className="aeris-reflection">{reflection}</section>}

      <section className="aeris-memory-grid">
        <article className="aeris-memory-list">
          <div className="aeris-section-title">
            <Database aria-hidden="true" />
            Stored memories
            <span>{displayItems.length}</span>
          </div>
          <div className="aeris-memory-scroll">
            {displayItems.length ? (
              displayItems.map((item, index) => (
                <div className="aeris-memory-item" key={`${item.id ?? index}-${item.summary}`}>
                  <strong>{item.summary || item.content?.slice(0, 96) || "Memory"}</strong>
                  <p>{item.content || item.summary}</p>
                  <span>{item.memory_type || "semantic"}</span>
                </div>
              ))
            ) : (
              <p className="aeris-empty">No memories found in this category.</p>
            )}
          </div>
        </article>

        <article className="aeris-memory-nodes">
          <div className="aeris-section-title">
            <Network aria-hidden="true" />
            Network
            <span>{network.length}</span>
          </div>
          <div className="aeris-memory-scroll">
            {network.length ? (
              network.map((node) => (
                <div className="aeris-node-item" key={node.id}>
                  <span>{node.type}</span>
                  <strong>{node.label}</strong>
                </div>
              ))
            ) : (
              <p className="aeris-empty">No network nodes available.</p>
            )}
          </div>
        </article>
      </section>
    </main>
  );
}
