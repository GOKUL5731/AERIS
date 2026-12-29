import React, { useEffect, useState } from "react";
import { CheckSquare, Cpu, FileCode, FolderGit2, GitBranch, Terminal } from "lucide-react";
import { AERISApi, OrchestrationProject } from "../../../api/client";

const files = [
  { name: "AERIS_os/backend/core/runtime.py", size: "25.9 KB", type: "Runtime" },
  { name: "AERIS_os/backend/core/cognitive_intelligence.py", size: "11.3 KB", type: "Brain" },
  { name: "AERIS_os/backend/voice/pipeline.py", size: "7.8 KB", type: "Voice" },
  { name: "AERIS_os/backend/memory/conversation.py", size: "4.2 KB", type: "Memory" },
  { name: "AERIS_os/backend/knowledge/manager.py", size: "9.1 KB", type: "Knowledge" },
  { name: "AERIS_os/frontend/src/app/App.tsx", size: "5.1 KB", type: "UI" },
];

export function ProjectsPage() {
  const [selectedFile, setSelectedFile] = useState(files[0].name);
  const [projects, setProjects] = useState<OrchestrationProject[]>([]);
  const [projectError, setProjectError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const result = await AERISApi.orchestrationProjects();
        if (active) {
          setProjects(result.projects ?? []);
          setProjectError(null);
        }
      } catch (error) {
        if (active) setProjectError(error instanceof Error ? error.message : "Project state unavailable");
      }
    };
    refresh();
    const timer = window.setInterval(refresh, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  const activeFile = files.find((file) => file.name === selectedFile) ?? files[0];
  const taskCount = projects.reduce((total, project) => total + project.tasks.length, 0);

  return (
    <div className="aeris-chat-page">
      <header className="aeris-page-header">
        <div>
          <span className="aeris-kicker">Project Environment</span>
          <h1>Repository state, orchestration, and active work</h1>
        </div>
        <span className="aeris-home-status">
          <GitBranch className="h-4 w-4" />
          AERIS_v3_complete
        </span>
      </header>

      <section className="aeris-chat-stream">
        <div className="aeris-page-header">
          <div>
            <span className="aeris-kicker">Workspace Stats</span>
            <h2>Project Overview</h2>
          </div>
        </div>
        <div className="grid grid-cols-3 gap-4 my-4">
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="text-2xl font-bold text-[var(--aeris-green)]">{projects.length}</div>
            <div className="text-sm text-[#a1a1aa]">Active Projects</div>
          </div>
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="text-2xl font-bold text-[var(--aeris-gold)]">{taskCount}</div>
            <div className="text-sm text-[#a1a1aa]">Total Tasks</div>
          </div>
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="text-2xl font-bold text-[var(--aeris-blue)]">{files.length}</div>
            <div className="text-sm text-[#a1a1aa]">Tracked Files</div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="aeris-page-header mb-4">
              <div>
                <span className="aeris-kicker">Orchestration</span>
                <h2>Active Projects</h2>
              </div>
            </div>
            {projectError ? (
              <div className="text-[var(--aeris-red)] text-sm">{projectError}</div>
            ) : projects.length === 0 ? (
              <div className="text-[#a1a1aa] text-sm">No active projects</div>
            ) : (
              <div className="space-y-2">
                {projects.map((project) => (
                  <div key={project.id} className="border border-[var(--aeris-line)] rounded-xl bg-[#050505] p-3">
                    <div className="font-semibold text-[#fafafa]">{project.name}</div>
                    <div className="text-sm text-[#a1a1aa] mt-1">{project.tasks.length} tasks</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
            <div className="aeris-page-header mb-4">
              <div>
                <span className="aeris-kicker">File Explorer</span>
                <h2>Tracked Files</h2>
              </div>
            </div>
            <div className="space-y-2">
              {files.map((file) => (
                <button
                  key={file.name}
                  onClick={() => setSelectedFile(file.name)}
                  className={`w-full text-left border border-[var(--aeris-line)] rounded-xl p-3 ${
                    selectedFile === file.name ? "bg-[#18181b] border-[var(--aeris-line-strong)]" : "bg-[#050505] hover:bg-[#0c0c0e]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <FileCode className="h-4 w-4 text-[var(--aeris-gold)]" />
                    <span className="text-sm text-[#fafafa]">{file.name.split("/").pop()}</span>
                  </div>
                  <div className="flex justify-between mt-1 text-xs text-[#a1a1aa]">
                    <span>{file.type}</span>
                    <span>{file.size}</span>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-4 border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-4">
          <div className="aeris-page-header mb-4">
            <div>
              <span className="aeris-kicker">File Details</span>
              <h2>{activeFile.name}</h2>
            </div>
          </div>
          <div className="flex gap-4 text-sm text-[#a1a1aa] mb-2">
            <span>Type: {activeFile.type}</span>
            <span>Size: {activeFile.size}</span>
          </div>
          <div className="border border-[var(--aeris-line)] rounded-xl bg-[#050505] p-4">
            <div className="text-[#a1a1aa] text-sm">
              <Terminal className="h-4 w-4 inline mr-2" />
              File content viewer - loading implementation pending
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
