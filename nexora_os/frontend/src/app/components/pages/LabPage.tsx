import React, { useEffect, useState, useRef } from "react";
import {
  Terminal,
  FileText,
  FolderOpen,
  Play,
  Save,
  Plus,
  Trash2,
  Settings,
  Sparkles,
  ChevronRight,
  ChevronDown,
  X,
  Send,
  CheckCircle,
  AlertCircle,
  Loader2,
} from "lucide-react";
import { nexoraApi } from "../../../api/client";
import { useAERIS } from "../../../context/AERISContext";

interface FileNode {
  name: string;
  path: string;
  type: "file" | "folder";
  children?: FileNode[];
}

interface TerminalLine {
  type: "stdout" | "stderr" | "command";
  content: string;
  timestamp: string;
}

interface AIResponse {
  ok: boolean;
  assistance_type: string;
  response?: string;
  code?: string;
  language?: string;
  suggestions?: string[];
  fixes?: string[];
}

export function LabPage() {
  const { status, events } = useAERIS();
  const [sessionId, setSessionId] = useState("");
  const [workspacePath, setWorkspacePath] = useState("");
  const [openFiles, setOpenFiles] = useState<string[]>([]);
  const [activeFile, setActiveFile] = useState("");
  const [fileContent, setFileContent] = useState("");
  const [fileTree, setFileTree] = useState<FileNode[]>([]);
  const [terminalLines, setTerminalLines] = useState<TerminalLine[]>([]);
  const [terminalInput, setTerminalInput] = useState("");
  const [aiPrompt, setAiPrompt] = useState("");
  const [aiResponse, setAiResponse] = useState<AIResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [projects, setProjects] = useState<any[]>([]);
  const [showNewProject, setShowNewProject] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");
  const [newProjectType, setNewProjectType] = useState("python");
  const [isBuilding, setIsBuilding] = useState(false);
  const [buildResult, setBuildResult] = useState<any>(null);
  const terminalRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    initializeWorkspace();
    loadProjects();
  }, []);

  useEffect(() => {
    if (terminalRef.current) {
      terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
    }
  }, [terminalLines]);

  const initializeWorkspace = async () => {
    try {
      const workspaceResponse = await fetch("http://127.0.0.1:7474/api/ide/workspace");
      const workspaceData = await workspaceResponse.json();
      setWorkspacePath(workspaceData.workspace);

      const sessionResponse = await fetch("http://127.0.0.1:7474/api/ide/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ workspace_path: workspaceData.workspace }),
      });
      const sessionData = await sessionResponse.json();
      if (sessionData.ok) {
        setSessionId(sessionData.session_id);
        loadFileTree(workspaceData.workspace);
      }
    } catch (error) {
      console.error("Failed to initialize workspace:", error);
    }
  };

  const loadProjects = async () => {
    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/projects");
      const data = await response.json();
      if (data.ok) {
        setProjects(data.projects);
      }
    } catch (error) {
      console.error("Failed to load projects:", error);
    }
  };

  const loadFileTree = async (path: string) => {
    try {
      const response = await fetch(`http://127.0.0.1:7474/api/files/list?path=${encodeURIComponent(path)}`);
      const data = await response.json();
      if (data.ok && data.files) {
        const tree = buildFileTree(data.files, path);
        setFileTree(tree);
      }
    } catch (error) {
      console.error("Failed to load file tree:", error);
    }
  };

  const buildFileTree = (files: string[], basePath: string): FileNode[] => {
    const tree: FileNode[] = [];
    const nodes: Record<string, FileNode> = {};

    files.forEach((file) => {
      const parts = file.replace(basePath, "").split("/").filter(Boolean);
      let currentPath = basePath;
      let currentLevel = tree;

      parts.forEach((part, index) => {
        const isLast = index === parts.length - 1;
        const path = `${currentPath}/${part}`;
        
        if (!nodes[path]) {
          const node: FileNode = {
            name: part,
            path: path,
            type: isLast ? "file" : "folder",
            children: [],
          };
          nodes[path] = node;
          currentLevel.push(node);
        }

        if (!isLast) {
          currentLevel = nodes[path].children!;
          currentPath = path;
        }
      });
    });

    return tree;
  };

  const openFile = async (filePath: string) => {
    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/file/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_path: filePath, session_id: sessionId }),
      });
      const data = await response.json();
      if (data.ok) {
        setActiveFile(filePath);
        setFileContent(data.content);
        if (!openFiles.includes(filePath)) {
          setOpenFiles([...openFiles, filePath]);
        }
      }
    } catch (error) {
      console.error("Failed to open file:", error);
    }
  };

  const saveFile = async () => {
    if (!activeFile) return;
    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/file/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          file_path: activeFile,
          content: fileContent,
          session_id: sessionId,
        }),
      });
      const data = await response.json();
      if (data.ok) {
        setTerminalLines([
          ...terminalLines,
          { type: "stdout", content: `Saved: ${activeFile}`, timestamp: new Date().toISOString() },
        ]);
      }
    } catch (error) {
      console.error("Failed to save file:", error);
    }
  };

  const executeCommand = async (command: string) => {
    if (!command.trim()) return;
    
    setTerminalLines([
      ...terminalLines,
      { type: "command", content: `$ ${command}`, timestamp: new Date().toISOString() },
    ]);
    setTerminalInput("");

    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/terminal/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command, session_id: sessionId }),
      });
      const data = await response.json();
      
      if (data.ok) {
        if (data.stdout) {
          setTerminalLines((prev) => [
            ...prev,
            { type: "stdout", content: data.stdout, timestamp: new Date().toISOString() },
          ]);
        }
        if (data.stderr) {
          setTerminalLines((prev) => [
            ...prev,
            { type: "stderr", content: data.stderr, timestamp: new Date().toISOString() },
          ]);
        }
      }
    } catch (error) {
      console.error("Failed to execute command:", error);
    }
  };

  const getAIAssist = async () => {
    if (!aiPrompt.trim()) return;
    
    setAiLoading(true);
    setAiResponse(null);

    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/ai/assist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt: aiPrompt,
          context: { active_file: activeFile, workspace_path: workspacePath },
          session_id: sessionId,
        }),
      });
      const data = await response.json();
      setAiResponse(data);
    } catch (error) {
      console.error("Failed to get AI assistance:", error);
    } finally {
      setAiLoading(false);
    }
  };

  const createProject = async () => {
    if (!newProjectName.trim()) return;
    
    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/project/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newProjectName,
          type: newProjectType,
          template: "",
        }),
      });
      const data = await response.json();
      if (data.ok) {
        setProjects([...projects, data.project]);
        setShowNewProject(false);
        setNewProjectName("");
        loadFileTree(workspacePath);
      }
    } catch (error) {
      console.error("Failed to create project:", error);
    }
  };

  const buildProject = async () => {
    setIsBuilding(true);
    setBuildResult(null);

    try {
      const response = await fetch("http://127.0.0.1:7474/api/ide/build", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      });
      const data = await response.json();
      setBuildResult(data);
      
      if (data.result && data.result.stdout) {
        setTerminalLines([
          ...terminalLines,
          { type: "stdout", content: data.result.stdout, timestamp: new Date().toISOString() },
        ]);
      }
    } catch (error) {
      console.error("Failed to build project:", error);
    } finally {
      setIsBuilding(false);
    }
  };

  const renderFileTree = (nodes: FileNode[], level: number = 0) => {
    return nodes.map((node) => (
      <div key={node.path} style={{ paddingLeft: `${level * 16}px` }}>
        <div
          className="flex items-center gap-2 py-1 px-2 hover:bg-gray-700 cursor-pointer rounded"
          onClick={() => node.type === "file" && openFile(node.path)}
        >
          {node.type === "folder" ? (
            <FolderOpen className="h-4 w-4 text-blue-400" />
          ) : (
            <FileText className="h-4 w-4 text-gray-400" />
          )}
          <span className="text-sm">{node.name}</span>
        </div>
        {node.children && renderFileTree(node.children, level + 1)}
      </div>
    ));
  };

  return (
    <div className="aeris-chat-page">
      {/* Header */}
      <div className="aeris-page-header">
        <div>
          <span className="aeris-kicker">AI Lab</span>
          <h1>Development Environment</h1>
        </div>
        <div className="flex gap-2">
          <button onClick={() => setShowNewProject(!showNewProject)} className="is-active">
            <Plus className="h-4 w-4" />
            New Project
          </button>
        </div>
      </div>

      {/* New Project Panel */}
      {showNewProject && (
        <div className="aeris-page-header">
          <input
            type="text"
            placeholder="Project name"
            value={newProjectName}
            onChange={(e) => setNewProjectName(e.target.value)}
            className="aeris-home-command input"
          />
          <select
            value={newProjectType}
            onChange={(e) => setNewProjectType(e.target.value)}
            className="aeris-home-command input"
          >
            <option value="python">Python</option>
            <option value="node">Node.js</option>
            <option value="react">React</option>
            <option value="rust">Rust</option>
            <option value="go">Go</option>
          </select>
          <button onClick={createProject}>
            <Sparkles className="h-4 w-4" />
            Create
          </button>
        </div>
      )}

      {/* Main Content */}
      <div className="flex gap-4 flex-1 min-h-0">
        {/* File Explorer */}
        <div className="w-64 flex flex-col gap-2">
          <div className="aeris-page-header">
            <h1>Explorer</h1>
            <span className="text-sm text-gray-400">{fileTree.length} items</span>
          </div>
          <div className="flex-1 overflow-y-auto border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-2">
            {renderFileTree(fileTree)}
          </div>
        </div>

        {/* Editor Area */}
        <div className="flex-1 flex flex-col gap-2 min-w-0">
          {/* File Tabs */}
          <div className="flex gap-1 overflow-x-auto border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] p-1">
            {openFiles.map((file) => (
              <button
                key={file}
                onClick={() => openFile(file)}
                className={`flex items-center gap-2 px-3 py-2 rounded-xl text-sm whitespace-nowrap ${
                  activeFile === file
                    ? "bg-[#18181b] border border-[var(--aeris-line-strong)]"
                    : "bg-transparent hover:bg-[#050505]"
                }`}
              >
                <FileText className="h-4 w-4" />
                <span>{file.split("/").pop()}</span>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpenFiles(openFiles.filter((f) => f !== file));
                    if (activeFile === file) {
                      setActiveFile(openFiles[openFiles.indexOf(file) - 1] || "");
                    }
                  }}
                  className="hover:bg-[#27272a] rounded p-0.5"
                >
                  <X className="h-3 w-3" />
                </button>
              </button>
            ))}
          </div>

          {/* Code Editor */}
          <div className="flex-1 flex flex-col border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] overflow-hidden">
            <textarea
              value={fileContent}
              onChange={(e) => setFileContent(e.target.value)}
              className="flex-1 bg-[#050505] text-[#fafafa] p-4 font-mono text-sm resize-none focus:outline-none"
              spellCheck={false}
            />
            <div className="flex items-center gap-2 p-2 border-t border-[var(--aeris-line)]">
              <button onClick={saveFile} className="aeris-page-header button">
                <Save className="h-4 w-4" />
                Save
              </button>
              <button onClick={buildProject} disabled={isBuilding} className="aeris-page-header button">
                {isBuilding ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Play className="h-4 w-4" />
                )}
                Build
              </button>
              {buildResult && (
                <span className={`text-sm ${buildResult.ok ? "text-[var(--aeris-green)]" : "text-[var(--aeris-red)]"}`}>
                  {buildResult.ok ? "Build succeeded" : "Build failed"}
                </span>
              )}
            </div>
          </div>

          {/* Terminal & AI Panel */}
          <div className="h-64 flex gap-2">
            {/* Terminal */}
            <div className="flex-1 flex flex-col border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] overflow-hidden">
              <div className="flex items-center gap-2 p-2 border-b border-[var(--aeris-line)]">
                <Terminal className="h-4 w-4" />
                <span className="text-sm font-semibold">Terminal</span>
              </div>
              <div
                ref={terminalRef}
                className="flex-1 overflow-y-auto p-2 font-mono text-sm"
              >
                {terminalLines.map((line, index) => (
                  <div
                    key={index}
                    className={`${
                      line.type === "stderr"
                        ? "text-[var(--aeris-red)]"
                        : line.type === "command"
                        ? "text-[var(--aeris-green)]"
                        : "text-[#a1a1aa]"
                    }`}
                  >
                    {line.content}
                  </div>
                ))}
              </div>
              <div className="flex items-center gap-2 p-2 border-t border-[var(--aeris-line)]">
                <span className="text-[var(--aeris-green)]">$</span>
                <input
                  type="text"
                  value={terminalInput}
                  onChange={(e) => setTerminalInput(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && executeCommand(terminalInput)}
                  className="flex-1 bg-[#050505] text-[#fafafa] px-2 py-1 rounded text-sm focus:outline-none"
                  placeholder="Enter command..."
                />
              </div>
            </div>

            {/* AI Assistant */}
            <div className="w-96 flex flex-col border border-[var(--aeris-line)] rounded-2xl bg-[#09090b] overflow-hidden">
              <div className="flex items-center gap-2 p-2 border-b border-[var(--aeris-line)]">
                <Sparkles className="h-4 w-4 text-[var(--aeris-gold)]" />
                <span className="text-sm font-semibold">AI Assistant</span>
              </div>
              <div className="flex-1 overflow-y-auto p-2">
                {aiResponse && (
                  <div className="space-y-2">
                    <div className="text-sm text-[#a1a1aa]">{aiResponse.response}</div>
                    {aiResponse.code && (
                      <div className="bg-[#050505] p-2 rounded text-sm font-mono">
                        <pre className="text-[var(--aeris-green)]">{aiResponse.code}</pre>
                      </div>
                    )}
                    {aiResponse.suggestions && (
                      <ul className="text-sm text-[#a1a1aa] list-disc list-inside">
                        {aiResponse.suggestions.map((suggestion, index) => (
                          <li key={index}>{suggestion}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
              <div className="flex gap-2 p-2 border-t border-[var(--aeris-line)]">
                <input
                  type="text"
                  value={aiPrompt}
                  onChange={(e) => setAiPrompt(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && getAIAssist()}
                  className="flex-1 bg-[#050505] text-[#fafafa] px-2 py-1 rounded text-sm focus:outline-none"
                  placeholder="Ask AI for help..."
                />
                <button
                  onClick={getAIAssist}
                  disabled={aiLoading}
                  className="aeris-page-header button"
                >
                  {aiLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
