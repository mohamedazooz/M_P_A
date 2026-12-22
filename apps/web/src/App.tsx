import { memo, useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import ArchitectureMap from "./ArchitectureMap";
import ElevenLabsVoice from "./ElevenLabsVoice";

import { VoiceMiniApp } from "./components/VoiceMiniApp";
import {
  Activity,
  AlertCircle,
  Bot,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Code2,
  Cpu,
  FolderGit2,
  LayoutDashboard,
  ListTodo,
  LogOut,
  MessageSquare,
  Mic,
  Network,
  Plus,
  RefreshCw,
  Save,
  Search,
  Settings,
  ShieldAlert,
  Sparkles,
  Terminal,
  Wrench,
  Zap,
} from "lucide-react";

type TranscriptItem = { role: "user" | "assistant" | "system"; text: string };
const TranscriptMessage = memo(function TranscriptMessage({ item }: { item: TranscriptItem }) {
  return (
    <div className={"transcript-line " + item.role}>
      <span>{item.role === "user" ? "YOU" : item.role === "assistant" ? "M_P_A" : "SYSTEM"}</span>
      {item.role === "assistant"
        ? <div className="message-markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{item.text}</ReactMarkdown></div>
        : <p>{item.text}</p>}
    </div>
  );
});
type RunEvent = { event: string; data: string; time: string };
type SubagentTask = { id: string; run_id: string; name: string; prompt: string; status: "running" | "completed" | "failed"; summary: string; updated_at: string };
type ProjectOption = { slug: string; name: string };
type TaskRow = { id: string; project_slug: string; status: string; created_at: string };
type ProjectPlan = { id: string; project_slug: string; title: string; summary: string; research_summary: string; references: Array<Record<string, unknown>>; items: Array<{ id: string; title: string; description?: string; priority?: string; status: string; acceptance_criteria?: string[] }>; status: string; execution_task_id?: string | null; created_at?: string | null };
type CodingTask = { id: string; project_slug: string; prompt: string; status: string; created_at: string; result?: Record<string, unknown> | null; error?: Record<string, unknown> | null };
type TaskArtifact = { task_id: string; project_slug?: string; final_response?: string; git_diff?: Record<string, unknown> | string; git_changes?: Array<{ path?: string; status?: string }>; changed_files?: number; base_commit?: string };
type HermesRunHistory = { run_id: string; status: string; created_at: string; project_slug: string };
type ChatSession = { id: string; title: string; project_slug: string; updated_at: string; transcript: TranscriptItem[]; run_history: HermesRunHistory[] };
type ModelRoleName = "chat" | "inspection" | "planning" | "coding" | "review";
type ModelProvider = "" | "openrouter" | "gemini" | "groq" | "huggingface";
type AgentModeName = "chat" | "plan_execute";
type AgentProfileRow = { id: string; name: string; description: string; instructions: string; model_role: ModelRoleName; capabilities: string[]; enabled: boolean; updated_at?: string | null };
type SkillRow = { id: string; name: string; description: string; instructions: string; mode: "both" | "chat" | "plan_execute"; enabled: boolean; updated_at?: string | null };
type IntegrationStatus = { kaggle_configured: boolean; huggingface_configured: boolean; kaggle_cli_installed: boolean; hf_cli_installed: boolean; n8n_configured: boolean; providers: Record<string, boolean> };
type AgentModeRow = { mode: AgentModeName; label: string; agent_id: string; agent_name: string };
type AgentConfig = { profiles: AgentProfileRow[]; modes: Record<AgentModeName, AgentModeRow> };
type ModelRoleRow = { role: ModelRoleName; label: string; provider: ModelProvider; model: string; reasoning_effort: "none" | "minimal" | "low" | "medium" | "high" | "xhigh"; configured: boolean; updated_at?: string | null };
type ProviderReadiness = { openrouter: { configured: boolean }; gemini: { configured: boolean }; groq: { configured: boolean }; huggingface: { configured: boolean } };
type ModelCatalogEntry = { id: string; name: string; context_length?: number; prompt_price_per_token?: string; completion_price_per_token?: string; supported_parameters?: string[] };
type ModelPreset = { provider: Exclude<ModelProvider, "">; id: string; label: string; tier: "free" | "paid"; disabled?: boolean; reason?: string };

const MODEL_PRESETS: ModelPreset[] = [
  { provider: "gemini", id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite (FREE · 500 req/day · Recommended)", tier: "free" },
  { provider: "gemini", id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen (FREE · 20 req/day · Strong)", tier: "free" },
  { provider: "gemini", id: "gemini-3.8-flash", label: "Gemini 3.8 Flash (FREE · 20 req/day)", tier: "free" },
  { provider: "groq", id: "openai/gpt-oss-120b", label: "Groq GPT-OSS 120B (FREE · 1,000 req/day · Tools)", tier: "free" },
  { provider: "groq", id: "openai/gpt-oss-20b", label: "Groq GPT-OSS 20B (FREE · Fast · Tools)", tier: "free" },
  { provider: "groq", id: "qwen/qwen3.8-27b", label: "Groq Qwen3.8 27B (FREE · 1,000 req/day)", tier: "free" },
  { provider: "openrouter", id: "nvidia/nemotron-3.5-lightning:free", label: "Nemotron 3.5 Lightning (FREE · Tools)", tier: "free" },
  { provider: "openrouter", id: "google/gemma-4-31b-it:free", label: "Gemma 4 31B (FREE · Tools)", tier: "free" },
  { provider: "openrouter", id: "nvidia/nemotron-3-ultra-550b-a55b:free", label: "Nemotron 3 Ultra 550B (FREE · Tools)", tier: "free" },
  { provider: "openrouter", id: "google/gemma-4-26b-a4b-it:free", label: "Gemma 4 26B (FREE · Tools)", tier: "free" },
  { provider: "openrouter", id: "anthropic/claude-opus-4.6", label: "Claude Opus 4.6 (PAID · Credits Req)", tier: "paid" },
  { provider: "openrouter", id: "openai/gpt-5", label: "OpenAI GPT-5 (PAID · Credits Req)", tier: "paid" },
  { provider: "openrouter", id: "deepseek/deepseek-chat", label: "DeepSeek Chat (PAID · Credits Req)", tier: "paid" },
  { provider: "openrouter", id: "meta-llama/llama-3.3-70b-instruct:free", label: "Llama 3.3 70B Free (DISABLED · 404)", tier: "free", disabled: true, reason: "Removed from OpenRouter free tier (404)" },
  { provider: "huggingface", id: "Qwen/Qwen2.5-72B-Instruct", label: "HF Qwen 2.5 72B (DISABLED · 402 Credits)", tier: "free", disabled: true, reason: "HF Inference credits exhausted (402)" },
];
type SystemStatus = {
  overall: string;
  checked_at: string;
  services: Record<string, string>;
  inference: { provider: string; model?: string; ready: boolean };
  github: { app_ready: boolean };
  realtime: { ready: boolean; model: string };
  voice: { ready: boolean; provider: string; stt_ready: boolean; tts_ready: boolean; service_status: string; local_fallback_enabled?: boolean };
  worker: { concurrency: number };
};

const API_BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");
function apiUrl(path: string): string {
  return API_BASE + path;
}

async function responseError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    return body.detail || body.error || response.statusText;
  } catch {
    return response.statusText || "Request failed";
  }
}

export default function App() {
  const isMiniAppPath =
    typeof window !== "undefined" &&
    (window.location.pathname.replace(/\/+$/, "").endsWith("/miniapp") ||
      Boolean(window.Telegram?.WebApp?.initData));
  const [showVoiceMiniApp, setShowVoiceMiniApp] = useState(isMiniAppPath);
  const [authState, setAuthState] = useState<"checking" | "anonymous" | "authenticated">("checking");
  const [activePage, setActivePage] = useState<"dashboard" | "chat" | "runs" | "activity" | "review" | "plans" | "reasoning" | "system" | "models" | "agents" | "tools">("dashboard");
  const [correctionText, setCorrectionText] = useState("");
  const [password, setPassword] = useState("");
  const [csrf, setCsrf] = useState("");
  const [input, setInput] = useState("");
  const [projectSlug, setProjectSlug] = useState("");
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState("");
  const [sessionsLoaded, setSessionsLoaded] = useState(false);
  const [projectPlans, setProjectPlans] = useState<ProjectPlan[]>([]);
  const [plansLoading, setPlansLoading] = useState(false);
  const [runId, setRunId] = useState("");
  const [runStatus, setRunStatus] = useState("idle");
  const [runEvents, setRunEvents] = useState<RunEvent[]>([]);
  const [subagentTasks, setSubagentTasks] = useState<SubagentTask[]>([]);
  const [taskId, setTaskId] = useState("");
  const [taskStatus, setTaskStatus] = useState("idle");
  const [taskEvents, setTaskEvents] = useState<RunEvent[]>([]);
  const [codingTasks, setCodingTasks] = useState<CodingTask[]>([]);
  const [selectedTask, setSelectedTask] = useState<CodingTask | null>(null);
  const [taskArtifact, setTaskArtifact] = useState<TaskArtifact | null>(null);
  const [artifactLoading, setArtifactLoading] = useState(false);
  const [runHistory, setRunHistory] = useState<HermesRunHistory[]>([]);
  const [pullRequestUrl, setPullRequestUrl] = useState("");
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [modelRoles, setModelRoles] = useState<ModelRoleRow[]>([]);
  const [providerReadiness, setProviderReadiness] = useState<ProviderReadiness | null>(null);
  const [catalogTargetRole, setCatalogTargetRole] = useState<ModelRoleName>("chat");
  const [selectedMode, setSelectedMode] = useState<AgentModeName>("chat");
  const [agentConfig, setAgentConfig] = useState<AgentConfig | null>(null);
  const [skills, setSkills] = useState<SkillRow[]>([]);
  const [skillDraftId, setSkillDraftId] = useState("");
  const [skillDraftName, setSkillDraftName] = useState("");
  const [skillDraftDescription, setSkillDraftDescription] = useState("");
  const [skillDraftInstructions, setSkillDraftInstructions] = useState("");
  const [skillDraftMode, setSkillDraftMode] = useState<SkillRow["mode"]>("both");
  const [skillBusy, setSkillBusy] = useState(false);
  const [dashTaskPage, setDashTaskPage] = useState(1);
  const [dashActivityPage, setDashActivityPage] = useState(1);
  const [modelTierFilter, setModelTierFilter] = useState<"all" | "free" | "paid">("all");
  const [integrationStatus, setIntegrationStatus] = useState<IntegrationStatus | null>(null);
  const [integrationBusy, setIntegrationBusy] = useState("");
  const [integrationOutput, setIntegrationOutput] = useState("");
  const [kaggleNotebookPath, setKaggleNotebookPath] = useState("");
  const [kaggleKernelRef, setKaggleKernelRef] = useState("");
  const [kaggleDestinationPath, setKaggleDestinationPath] = useState("artifacts/kaggle");
  const [kaggleAccelerator, setKaggleAccelerator] = useState("");
  const [kaggleSaveOnly, setKaggleSaveOnly] = useState(true);
  const [hfBucketRef, setHfBucketRef] = useState("");
  const [hfBucketUri, setHfBucketUri] = useState("");
  const [hfLocalPath, setHfLocalPath] = useState("");
  const [hfDirection, setHfDirection] = useState<"upload" | "download">("upload");
  const [hfDryRun, setHfDryRun] = useState(true);
  const [newProjectSlug, setNewProjectSlug] = useState("");
  const [newProjectName, setNewProjectName] = useState("");
  const [newProjectRepository, setNewProjectRepository] = useState("");
  const [newProjectBranch, setNewProjectBranch] = useState("main");
  const [projectBusy, setProjectBusy] = useState(false);
  const [agentConfigBusy, setAgentConfigBusy] = useState("");
  const [newAgentId, setNewAgentId] = useState("");
  const [newAgentName, setNewAgentName] = useState("");
  const [newAgentDescription, setNewAgentDescription] = useState("");
  const [newAgentInstructions, setNewAgentInstructions] = useState("");
  const [newAgentModelRole, setNewAgentModelRole] = useState<ModelRoleName>("inspection");
  const [modelCatalogQuery, setModelCatalogQuery] = useState("");
  const [modelCatalog, setModelCatalog] = useState<ModelCatalogEntry[]>([]);
  const [modelBusyRole, setModelBusyRole] = useState<ModelRoleName | "">("");
  const [modelTestResults, setModelTestResults] = useState<Record<string, string>>({});
  const [modelError, setModelError] = useState("");
  const [transcript, setTranscript] = useState<TranscriptItem[]>([]);
  const [taskBoard, setTaskBoard] = useState<TaskRow[]>([]);
  const [voiceStatus, setVoiceStatus] = useState("off");
  const [elevenLabsActive, setElevenLabsActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [activeSessionRuns, setActiveSessionRuns] = useState<string[]>([]);
  const [error, setError] = useState("");

  const assistantDraftsRef = useRef<Map<string, string>>(new Map());
  const handledRunCompletionRef = useRef<Set<string>>(new Set());
  const restoredRunsRef = useRef<Set<string>>(new Set());
  const eventAbortRef = useRef<Map<string, AbortController>>(new Map());
  const selectedSessionRef = useRef(selectedSessionId);
  selectedSessionRef.current = selectedSessionId;
  const taskAbortRef = useRef<AbortController | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  const loadProjectPlans = useCallback(async (slug: string) => {
    if (!slug) { setProjectPlans([]); return; }
    setPlansLoading(true);
    try {
      const response = await fetch(apiUrl("/v1/projects/") + encodeURIComponent(slug) + "/plans", { credentials: "same-origin" });
      if (!response.ok) throw new Error(await responseError(response));
      setProjectPlans(await response.json() as ProjectPlan[]);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to load project plans."); }
    finally { setPlansLoading(false); }
  }, []);

  useEffect(() => { transcriptEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [transcript]);

  const loadModelRoles = useCallback(async () => {
    try {
      const [rolesResponse, providersResponse] = await Promise.all([
        fetch(apiUrl("/v1/models/roles"), { credentials: "same-origin" }),
        fetch(apiUrl("/v1/models/providers"), { credentials: "same-origin" }),
      ]);
      if (!rolesResponse.ok) throw new Error(await responseError(rolesResponse));
      if (!providersResponse.ok) throw new Error(await responseError(providersResponse));
      const result = await rolesResponse.json() as { roles?: ModelRoleRow[] };
      const providers = await providersResponse.json() as { providers?: ProviderReadiness };
      setModelRoles(Array.isArray(result.roles) ? result.roles : []);
      setProviderReadiness(providers.providers || null);
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to load model settings.");
    }
  }, []);

  const updateModelDraft = useCallback((role: ModelRoleName, field: "provider" | "model" | "reasoning_effort", value: string) => {
    setModelRoles((items) => items.map((item) => item.role === role ? { ...item, [field]: value, configured: false, ...(field === "provider" ? { model: "" } : {}) } as ModelRoleRow : item));
    if (field === "provider") setModelCatalog([]);
  }, []);
const saveModelRole = useCallback(async (role: ModelRoleName) => {
    const current = modelRoles.find((item) => item.role === role);
    if (!current) return;
    setModelBusyRole(role);
    setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/models/roles/") + role, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({
          provider: current.provider,
          model: current.model.trim(),
          reasoning_effort: current.reasoning_effort,
        }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const saved = await response.json() as ModelRoleRow;
      setModelRoles((items) => items.map((item) => item.role === role ? saved : item));
      setModelTestResults((items) => ({ ...items, [role]: "Saved. Test the model before relying on it." }));
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to save model settings.");
    } finally {
      setModelBusyRole("");
    }
  }, [csrf, modelRoles]);

  const searchModelCatalog = useCallback(async () => {
    setModelError("");
    try {
      const target = modelRoles.find((item) => item.role === catalogTargetRole);
      if (!target?.provider) throw new Error("Choose a provider for the target role first.");
      const query = modelCatalogQuery.trim();
      const response = await fetch(apiUrl("/v1/models/catalog") + "?provider=" + target.provider + "&limit=40" + (query ? "&query=" + encodeURIComponent(query) : ""), { credentials: "same-origin" });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json() as { models?: ModelCatalogEntry[] };
      setModelCatalog(Array.isArray(result.models) ? result.models : []);
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to search the selected provider's models.");
    }
  }, [catalogTargetRole, modelCatalogQuery, modelRoles]);
const testModelRole = useCallback(async (role: ModelRoleName) => {
    setModelBusyRole(role);
    setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/models/roles/") + role + "/test", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf },
      });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json() as { status: string; tool_calling: boolean; latency_ms: number; usage: { total_tokens?: number | null }; model: string };
      const statusText = result.status === "passed" ? "Tool calling passed" : "Connected; tool calling not confirmed";
      const tokenText = result.usage?.total_tokens == null ? "" : " · " + result.usage.total_tokens + " tokens";
      setModelTestResults((items) => ({ ...items, [role]: statusText + " · " + result.latency_ms + " ms" + tokenText + " · " + result.model }));
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Model test failed.");
      setModelTestResults((items) => ({ ...items, [role]: "Test failed" }));
    } finally {
      setModelBusyRole("");
    }
  }, [csrf]);

  const loadAgentConfig = useCallback(async () => {
    try {
      const response = await fetch(apiUrl("/v1/agents/config"), { credentials: "same-origin" });
      if (!response.ok) throw new Error(await responseError(response));
      setAgentConfig(await response.json() as AgentConfig);
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to load agent settings.");
    }
  }, []);

  const loadSkills = useCallback(async () => {
    try {
      const response = await fetch(apiUrl("/v1/skills"), { credentials: "same-origin" });
      if (!response.ok) throw new Error(await responseError(response));
      const rows = await response.json();
      setSkills(Array.isArray(rows) ? rows as SkillRow[] : []);
    } catch (err) { setModelError(err instanceof Error ? err.message : "Unable to load skills."); }
  }, []);

  const loadIntegrationStatus = useCallback(async () => {
    try {
      const response = await fetch(apiUrl("/v1/integrations/status"), { credentials: "same-origin" });
      if (!response.ok) throw new Error(await responseError(response));
      setIntegrationStatus(await response.json() as IntegrationStatus);
    } catch (err) { setModelError(err instanceof Error ? err.message : "Unable to load integration status."); }
  }, []);

  const saveSkill = useCallback(async (skill?: SkillRow) => {
    const id = (skill?.id || skillDraftId).trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "-");
    const name = (skill?.name || skillDraftName).trim();
    const description = (skill?.description || skillDraftDescription).trim();
    const instructions = (skill?.instructions || skillDraftInstructions).trim();
    const mode = skill?.mode || skillDraftMode;
    const enabled = skill?.enabled ?? true;
    if (!id || !name || instructions.length < 20) { setModelError("Enter a skill ID, name and at least 20 characters of instructions."); return; }
    setSkillBusy(true); setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/skills") + (skill ? "/" + encodeURIComponent(id) : ""), {
        method: skill ? "PUT" : "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ ...(skill ? {} : { id }), name, description, instructions, mode, enabled }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const saved = await response.json() as SkillRow;
      setSkills((items) => skill ? items.map((item) => item.id === id ? saved : item) : [...items, saved].sort((a,b) => a.name.localeCompare(b.name)));
      if (!skill) {
        setSkillDraftId(""); setSkillDraftName(""); setSkillDraftDescription(""); setSkillDraftInstructions(""); setSkillDraftMode("both");
      }
    } catch (err) { setModelError(err instanceof Error ? err.message : "Unable to save skill."); }
    finally { setSkillBusy(false); }
  }, [csrf, skillDraftDescription, skillDraftId, skillDraftInstructions, skillDraftMode, skillDraftName]);

  const toggleSkill = useCallback(async (skill: SkillRow, enabled: boolean) => {
    await saveSkill({ ...skill, enabled });
  }, [saveSkill]);

  const deleteSkill = useCallback(async (skillId: string) => {
    if (!window.confirm("Delete this skill permanently? Existing runs are not changed.")) return;
    setSkillBusy(true);
    try {
      const response = await fetch(apiUrl("/v1/skills/") + encodeURIComponent(skillId), {
        method: "DELETE", credentials: "same-origin", headers: { "X-CSRF-Token": csrf },
      });
      if (!response.ok) throw new Error(await responseError(response));
      setSkills((items) => items.filter((item) => item.id !== skillId));
    } catch (err) { setModelError(err instanceof Error ? err.message : "Unable to delete skill."); }
    finally { setSkillBusy(false); }
  }, [csrf]);

  const runIntegrationAction = useCallback(async (name: string, path: string, payload?: Record<string, unknown>) => {
    setIntegrationBusy(name); setIntegrationOutput(""); setModelError("");
    try {
      const response = await fetch(apiUrl(path), {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(payload ?? {}),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json();
      setIntegrationOutput(JSON.stringify(result, null, 2));
      if (name === "Kaggle kernels") await loadIntegrationStatus();
    } catch (err) { setModelError(err instanceof Error ? err.message : "Integration operation failed."); }
    finally { setIntegrationBusy(""); }
  }, [csrf, loadIntegrationStatus]);

  const createProject = useCallback(async (event: FormEvent) => {
    event.preventDefault();
    if (!newProjectSlug.trim() || !newProjectName.trim() || !newProjectRepository.trim()) return;
    setProjectBusy(true); setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/projects"), {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ slug: newProjectSlug.trim().toLowerCase(), name: newProjectName.trim(), repository_url: newProjectRepository.trim(), default_branch: newProjectBranch.trim() || "main" }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const saved = await response.json() as ProjectOption;
      setProjects((items) => [...items.filter((item) => item.slug !== saved.slug), saved].sort((a,b) => a.name.localeCompare(b.name)));
      const session = await createSessionState(saved.slug);
      setSessions((items) => [session, ...items]);
      selectedSessionRef.current = session.id;
      setSelectedSessionId(session.id);
      setProjectSlug(saved.slug);
      setTranscript([]); setRunHistory([]); setRunEvents([]); setRunId(""); setRunStatus("idle"); setActivePage("chat");
      setNewProjectSlug(""); setNewProjectName(""); setNewProjectRepository(""); setNewProjectBranch("main");
    } catch (err) { setModelError(err instanceof Error ? err.message : "Unable to register project."); }
    finally { setProjectBusy(false); }
  }, [csrf, newProjectBranch, newProjectName, newProjectRepository, newProjectSlug]);

  const updateAgentModeDraft = useCallback((mode: AgentModeName, agentId: string) => {
    setAgentConfig((current) => current ? {
      ...current,
      modes: { ...current.modes, [mode]: { ...current.modes[mode], agent_id: agentId } },
    } : current);
  }, []);

  const saveAgentMode = useCallback(async (mode: AgentModeName) => {
    const current = agentConfig?.modes[mode];
    if (!current?.agent_id) return;
    setAgentConfigBusy("mode:" + mode);
    setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/agents/modes/") + mode, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ agent_id: current.agent_id }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const saved = await response.json() as AgentModeRow;
      setAgentConfig((value) => value ? { ...value, modes: { ...value.modes, [mode]: saved } } : value);
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to save the selected agent.");
    } finally {
      setAgentConfigBusy("");
    }
  }, [agentConfig, csrf]);

  const updateAgentProfileDraft = useCallback((profileId: string, field: "name" | "description" | "instructions" | "model_role" | "enabled", value: string | boolean) => {
    setAgentConfig((current) => current ? {
      ...current,
      profiles: current.profiles.map((profile) => profile.id === profileId ? { ...profile, [field]: value } : profile),
    } : current);
  }, []);

  const saveAgentProfile = useCallback(async (profileId: string) => {
    const profile = agentConfig?.profiles.find((item) => item.id === profileId);
    if (!profile) return;
    setAgentConfigBusy("profile:" + profileId);
    setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/agents/profiles/") + profileId, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({
          name: profile.name.trim(),
          description: profile.description.trim(),
          instructions: profile.instructions.trim(),
          model_role: profile.model_role,
          enabled: profile.enabled,
        }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const saved = await response.json() as AgentProfileRow;
      setAgentConfig((value) => value ? {
        ...value,
        profiles: value.profiles.map((item) => item.id === profileId ? saved : item),
      } : value);
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to save the agent instructions.");
    } finally {
      setAgentConfigBusy("");
    }
  }, [agentConfig, csrf]);
  const createAgentProfile = useCallback(async () => {
    const id = newAgentId.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "-");
    if (!id || !newAgentName.trim() || newAgentInstructions.trim().length < 20) {
      setModelError("Enter an agent ID, name and at least 20 characters of instructions.");
      return;
    }
    setAgentConfigBusy("create");
    setModelError("");
    try {
      const response = await fetch(apiUrl("/v1/agents/profiles"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({
          id,
          name: newAgentName.trim(),
          description: newAgentDescription.trim(),
          instructions: newAgentInstructions.trim(),
          model_role: newAgentModelRole,
          capabilities: ["all_configured_tools", "mcp", "project_memory", "subagents", "task_tracking"],
        }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const created = await response.json() as AgentProfileRow;
      setAgentConfig((current) => current ? { ...current, profiles: [...current.profiles, created] } : current);
      setNewAgentId("");
      setNewAgentName("");
      setNewAgentDescription("");
      setNewAgentInstructions("");
      setModelError("");
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "Unable to create agent profile.");
    } finally {
      setAgentConfigBusy("");
    }
  }, [csrf, newAgentDescription, newAgentId, newAgentInstructions, newAgentModelRole, newAgentName]);
  const addTranscript = useCallback((role: TranscriptItem["role"], text: string) => {
    if (!text.trim()) return;
    setTranscript((items) => [...items.slice(-99), { role, text }]);
  }, []);

  useEffect(() => {
    if (authState === "authenticated") {
      void loadModelRoles(); void loadAgentConfig(); void loadSkills(); void loadIntegrationStatus();
    }
  }, [authState, loadModelRoles, loadAgentConfig, loadSkills, loadIntegrationStatus]);
  const addSessionTranscript = useCallback((sessionId: string, role: TranscriptItem["role"], text: string, append = false) => {
    if (!text.trim()) return;
    const update = (items: TranscriptItem[]) => {
      const next = [...items];
      const last = next[next.length - 1];
      if (append && role === "assistant" && last?.role === "assistant") next[next.length - 1] = { ...last, text: last.text + text };
      else next.push({ role, text });
      return next.slice(-100);
    };
    setSessions((items) => items.map((session) => session.id === sessionId
      ? { ...session, transcript: update(session.transcript || []), updated_at: new Date().toISOString() }
      : session));
    if (selectedSessionRef.current === sessionId) setTranscript(update);
  }, []);

  useEffect(() => { if (authState === "authenticated" && projectSlug) void loadProjectPlans(projectSlug); }, [authState, projectSlug, loadProjectPlans]);

  const updatePlanItem = useCallback(async (planId: string, itemId: string, status: string) => {
    try {
      const response = await fetch(apiUrl("/v1/plans/") + encodeURIComponent(planId) + "/items/" + encodeURIComponent(itemId), {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ status }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const updated = await response.json() as ProjectPlan;
      setProjectPlans((items) => items.map((item) => item.id === updated.id ? updated : item));
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to update plan task."); }
  }, [csrf]);

  const executePlan = useCallback(async (planId: string) => {
    try {
      const response = await fetch(apiUrl("/v1/plans/") + encodeURIComponent(planId) + "/execute", { method: "POST", credentials: "same-origin", headers: { "X-CSRF-Token": csrf } });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json();
      const updated = result.plan as ProjectPlan;
      setProjectPlans((items) => items.map((item) => item.id === updated.id ? updated : item));
      if (result.task_id) { setTaskId(String(result.task_id)); setTaskStatus(String(result.task_status || "queued")); setActivePage("runs"); }
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to execute approved plan."); }
  }, [csrf]);

  const streamRunEvents = useCallback(async (id: string, sessionId: string, sessionProjectSlug: string) => {
    eventAbortRef.current.get(id)?.abort();
    const controller = new AbortController();
    eventAbortRef.current.set(id, controller);
    if (selectedSessionRef.current === sessionId) setRunStatus("streaming");
    try {
      const response = await fetch(apiUrl("/v1/hermes/runs/") + encodeURIComponent(id) + "/events", {
        credentials: "same-origin",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error(await responseError(response));
      if (!response.body) throw new Error("The server did not provide an event stream.");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const raw = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const sseEventName = raw.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim() || "message";
          const data = raw.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("\n");
          if (data) {
            let parsedEvent: Record<string, unknown> = {};
            try { parsedEvent = JSON.parse(data) as Record<string, unknown>; } catch { /* Keep raw event below. */ }
            const eventName = typeof parsedEvent.event === "string" ? parsedEvent.event : sseEventName;
            const childToolName = String(parsedEvent.tool ?? parsedEvent.tool_name ?? "");
            const childEventName = eventName.toLowerCase();
            const isDelegationTool = /delegate|subagent|spawn.*agent/i.test(childToolName);
            const isChildEvent = childEventName.includes("subagent") || childEventName.includes("delegation");
            if (isChildEvent || (isDelegationTool && (childEventName.includes("tool.started") || childEventName.includes("tool.completed")))) {
              let toolInput: Record<string, unknown> = {};
              const rawInput = parsedEvent.arguments ?? parsedEvent.input;
              if (typeof rawInput === "string") {
                try { toolInput = JSON.parse(rawInput) as Record<string, unknown>; } catch { /* Keep prompt summary raw. */ }
              } else if (rawInput && typeof rawInput === "object") {
                toolInput = rawInput as Record<string, unknown>;
              }
              const childId = String(parsedEvent.delegation_id ?? parsedEvent.subagent_id ?? parsedEvent.task_id ?? parsedEvent.child_id ?? parsedEvent.id ?? (childToolName + ":" + String(parsedEvent.name ?? toolInput.name ?? "child")));
              const childName = String(parsedEvent.agent_name ?? parsedEvent.subagent ?? parsedEvent.name ?? toolInput.agent ?? toolInput.name ?? childToolName ?? "Subagent");
              const childPrompt = String(parsedEvent.prompt ?? parsedEvent.task ?? parsedEvent.description ?? toolInput.task ?? toolInput.prompt ?? toolInput.description ?? "");
              const rawSummary = parsedEvent.summary ?? parsedEvent.result ?? parsedEvent.output ?? parsedEvent.preview ?? "";
              const isFailed = childEventName.includes("fail") || childEventName.includes("error");
              const isComplete = childEventName.includes("complete") || childEventName.includes("finish") || childEventName.includes("done");
              const childStatus: SubagentTask["status"] = isFailed ? "failed" : isComplete ? "completed" : "running";
              setSubagentTasks((items) => {
                const existing = items.find((item) => item.run_id === id && item.id === childId);
                const updated: SubagentTask = {
                  id: childId,
                  run_id: id,
                  name: childName || existing?.name || "Subagent",
                  prompt: childPrompt || existing?.prompt || "",
                  status: childStatus,
                  summary: String(rawSummary || existing?.summary || "").slice(0, 1200),
                  updated_at: new Date().toISOString(),
                };
                return existing
                  ? items.map((item) => item.run_id === id && item.id === childId ? updated : item)
                  : [...items.slice(-79), updated];
              });
            }
            if (eventName === "response.output_text.delta" || eventName === "message.delta") {
              const delta = String(parsedEvent.text ?? parsedEvent.delta ?? parsedEvent.content ?? "");
              if (delta) {
                assistantDraftsRef.current.set(id, (assistantDraftsRef.current.get(id) || "") + delta);
                addSessionTranscript(sessionId, "assistant", delta, true);
              }
            } else if (eventName === "tool.started" || eventName === "tool.completed" || eventName === "subagent.start" || eventName === "subagent.complete") {
              const label = String(parsedEvent.tool ?? parsedEvent.name ?? parsedEvent.delegation_id ?? eventName);
              const detail = String(parsedEvent.preview ?? parsedEvent.summary ?? parsedEvent.status ?? "").slice(0, 240);
              addSessionTranscript(sessionId, "system", label + (detail ? ": " + detail : ""));
            } else if (eventName === "message.interim") {
              const interim = String(parsedEvent.text ?? "");
              if (interim && parsedEvent.already_streamed !== true) addSessionTranscript(sessionId, "assistant", interim);
            } else if (eventName === "run.completed" || eventName === "message.complete" || eventName === "response.completed") {
              const finalText = String(parsedEvent.output ?? parsedEvent.text ?? parsedEvent.message ?? "");
              if (finalText && finalText !== assistantDraftsRef.current.get(id)) addSessionTranscript(sessionId, "assistant", finalText);
              assistantDraftsRef.current.delete(id);
              if (sessionProjectSlug && selectedSessionRef.current === sessionId) void loadProjectPlans(sessionProjectSlug);
            }
            if (selectedSessionRef.current === sessionId) setRunEvents((items) => [...items.slice(-199), { event: eventName, data, time: new Date().toLocaleTimeString() }]);
            try {
              const parsed = JSON.parse(data);
              const statusText = String(parsed.status || parsed.type || eventName).toLowerCase();
              const terminal = statusText.includes("complete") || statusText.includes("finish")
                ? "completed"
                : statusText.includes("fail") || statusText.includes("error")
                  ? "failed"
                  : statusText.includes("stop") || statusText.includes("cancel")
                    ? "stopped"
                    : "";
              if (terminal) {
                if (selectedSessionRef.current === sessionId) {
                  setRunStatus(terminal);
                  setRunHistory((items) => items.map((item) => item.run_id === id ? { ...item, status: terminal } : item));
                }
                setSessions((items) => items.map((session) => session.id === sessionId
                  ? { ...session, run_history: (session.run_history || []).map((item) => item.run_id === id ? { ...item, status: terminal } : item) }
                  : session));
                setActiveSessionRuns((items) => items.filter((session) => session !== sessionId));
                if (!handledRunCompletionRef.current.has(id)) {
                  handledRunCompletionRef.current.add(id);
                  const detail = String(parsed.summary || parsed.message || parsed.error || "").slice(0, 500);
                  const notice = terminal === "completed"
                    ? "Agent finished this request."
                    : "Agent " + terminal + (detail ? ": " + detail : ". Open Activity for the execution details.");
                  addSessionTranscript(sessionId, "system", notice);
                  const persistedText = String(parsed.output ?? parsed.text ?? parsed.message ?? "").trim();
                  if (persistedText) {
                    void (async () => {
                      try {
                        await fetch(apiUrl("/v1/sessions/") + encodeURIComponent(sessionId) + "/messages", {
                          method: "POST",
                          credentials: "same-origin",
                          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
                          body: JSON.stringify({ role: "assistant", content: persistedText.slice(0, 40000), run_id: id }),
                        });
                      } catch { /* transcript stays local-only when the server write fails */ }
                    })();
                  }
                }
              }
            } catch {
              // Keep raw event text visible when the upstream payload is not JSON.
            }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
      if (selectedSessionRef.current === sessionId) setRunStatus((current) => current === "streaming" ? "stream_closed" : current);
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        if (selectedSessionRef.current === sessionId) {
          setError(err instanceof Error ? err.message : "Unable to read task events.");
          setRunStatus("event_stream_error");
        }
      }
    } finally {
      if (eventAbortRef.current.get(id) === controller) {
        eventAbortRef.current.delete(id);
        setActiveSessionRuns((items) => items.filter((session) => session !== sessionId));
      }
    }
  }, [addSessionTranscript, loadProjectPlans, csrf]);

  const streamTaskEvents = useCallback(async (id: string, afterId = 0) => {
    taskAbortRef.current?.abort();
    const controller = new AbortController();
    taskAbortRef.current = controller;
    setTaskStatus("streaming");
    try {
      const response = await fetch(apiUrl("/v1/tasks/") + encodeURIComponent(id) + "/events?after_id=" + afterId, {
        credentials: "same-origin",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error(await responseError(response));
      if (!response.body) throw new Error("The task event stream is unavailable.");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const raw = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const eventName = raw.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim() || "message";
          const data = raw.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("\n");
          if (data) {
            setTaskEvents((items) => [...items.slice(-199), { event: eventName, data, time: new Date().toLocaleTimeString() }]);
            setCodingTasks((items) => items.map((item) => item.id === id ? { ...item, status: eventName.replace("task.", "") === "started" ? "running" : eventName.replace("task.", "") } : item));
            if (eventName === "task.queued") {
              setTaskStatus("queued");
              setPullRequestUrl("");
            } else if (eventName === "task.started") setTaskStatus("running");
            else if (eventName === "task.awaiting_approval") setTaskStatus("awaiting_approval");
            else if (eventName === "task.cancel_requested") setTaskStatus("cancel_requested");
            else if (eventName === "task.tests_passed") setTaskStatus("tests_passed");
            else if (eventName === "task.tests_failed") setTaskStatus("tests_failed");

            if (eventName === "task.tests_passed") {
              addTranscript("system", "Test gate passed; publishing pull request.");
            } else if (eventName === "task.tests_failed") {
              try {
                const parsed = JSON.parse(data);
                addTranscript("system", "Test gate failed; no pull request was published. " + String(parsed.reason || ""));
              } catch {
                addTranscript("system", "Test gate failed; no pull request was published.");
              }
            } else if (eventName === "task.pr_created") {
              try {
                const parsed = JSON.parse(data);
                const url = String(parsed.url || "");
                if (url.startsWith("https://github.com/")) {
                  setPullRequestUrl(url);
                  addTranscript("system", "Pull request created: " + url);
                }
              } catch {
                addTranscript("system", "GitHub pull request was created; see the event details.");
              }
            } else if (eventName === "task.pr_blocked") {
              try {
                const parsed = JSON.parse(data);
                addTranscript("system", "Pull request not created: " + String(parsed.reason || parsed.status || "GitHub App configuration is required."));
              } catch {
                addTranscript("system", "Pull request publishing is blocked; see the task event details.");
              }
            }

            if (["task.completed", "task.failed", "task.cancelled", "task.dispatch_failed"].includes(eventName)) {
              const terminal = eventName.replace("task.", "");
              setTaskStatus(terminal);
              setCodingTasks((items) => items.map((item) => item.id === id ? { ...item, status: terminal } : item));
              if (terminal === "completed") {
                void fetch(apiUrl("/v1/tasks/") + encodeURIComponent(id) + "/artifact", { credentials: "same-origin" })
                  .then(async (response) => response.ok ? await response.json() as TaskArtifact : null)
                  .then((artifact) => { if (artifact) setTaskArtifact(artifact); })
                  .catch(() => undefined);
              }
              let summary = "";
              try {
                const parsed = JSON.parse(data);
                summary = String(parsed.summary || parsed.message || parsed.error || "");
                const prUrl = String(parsed.pull_request?.url || "");
                if (prUrl.startsWith("https://github.com/")) setPullRequestUrl(prUrl);
              } catch {
                summary = data.slice(0, 500);
              }
              const notice = "Coding task " + id + " " + terminal + (summary ? ". " + summary.slice(0, 1600) : ".");
              addTranscript("system", notice);
            }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
      setTaskStatus((current) => current === "streaming" ? "stream_closed" : current);
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setError(err instanceof Error ? err.message : "Unable to read coding task events.");
        setTaskStatus("event_stream_error");
      }
    }
  }, [addTranscript]);

  const selectCodingTask = useCallback(async (id: string) => {
    setError("");
    setArtifactLoading(true);
    try {
      const [taskResponse, historyResponse, artifactResponse] = await Promise.all([
        fetch(apiUrl("/v1/tasks/") + encodeURIComponent(id), { credentials: "same-origin" }),
        fetch(apiUrl("/v1/tasks/") + encodeURIComponent(id) + "/events/recent?after_id=0&limit=100", { credentials: "same-origin" }),
        fetch(apiUrl("/v1/tasks/") + encodeURIComponent(id) + "/artifact", { credentials: "same-origin" }),
      ]);
      if (!taskResponse.ok) throw new Error(await responseError(taskResponse));
      const task = await taskResponse.json() as CodingTask;
      setSelectedTask(task);
      setTaskId(task.id);
      setTaskStatus(task.status);
      if (task.project_slug) setProjectSlug(task.project_slug);
      if (historyResponse.ok) {
        const history = await historyResponse.json();
        if (Array.isArray(history)) {
          setTaskEvents(history.map((item: { id: number; event_type: string; payload: unknown; created_at: string }) => ({
            event: item.event_type, data: JSON.stringify(item.payload), time: new Date(item.created_at).toLocaleTimeString(),
          })));
          const lastId = history.reduce((max: number, item: { id: number }) => Math.max(max, item.id), 0);
          if (!["completed", "failed", "cancelled", "dispatch_failed"].includes(task.status)) void streamTaskEvents(task.id, lastId);
        }
      }
      if (artifactResponse.ok) setTaskArtifact(await artifactResponse.json() as TaskArtifact);
      else setTaskArtifact(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load coding task details.");
    } finally {
      setArtifactLoading(false);
    }
  }, [streamTaskEvents]);
  const startHermesRun = useCallback(async (requestText: string): Promise<string> => {
    const response = await fetch(apiUrl("/v1/hermes/runs"), {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": crypto.randomUUID(),
      },
      body: JSON.stringify({
        input: requestText,
        mode: selectedMode,
        ...(projectSlug.trim() ? { project_slug: projectSlug.trim() } : {}),
        ...(selectedSessionId ? { session_id: selectedSessionId } : {}),
      }),
    });
    if (!response.ok) throw new Error(await responseError(response));
    const result = await response.json();
    if (!result.run_id) throw new Error("Hermes did not return a run ID.");
    assistantDraftsRef.current.set(result.run_id, "");
    setRunId(result.run_id);
    setRunStatus("accepted");
    setRunEvents([]);
    const historyItem: HermesRunHistory = { run_id: result.run_id, status: "running", created_at: new Date().toISOString(), project_slug: projectSlug };
    setRunHistory((items) => [historyItem, ...items.filter((item) => item.run_id !== result.run_id)].slice(0, 30));
    setSessions((items) => items.map((session) => session.id === selectedSessionId
      ? { ...session, run_history: [historyItem, ...(session.run_history || []).filter((item) => item.run_id !== result.run_id)].slice(0, 40), updated_at: new Date().toISOString() }
      : session));
    setActiveSessionRuns((items) => items.includes(selectedSessionId) ? items : [...items, selectedSessionId]);
    void streamRunEvents(result.run_id, selectedSessionId, projectSlug);
    return result.run_id as string;
  }, [csrf, projectSlug, selectedSessionId, selectedMode, streamRunEvents]);

  const login = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    try {
      const response = await fetch(apiUrl("/v1/auth/login"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json();
      setCsrf(result.csrf_token);
      setPassword("");
      setAuthState("authenticated");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.");
    }
  };

  const logout = async () => {
    try {
      await fetch(apiUrl("/v1/auth/logout"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf },
      });
    } finally {
      stopVoice();
      setCsrf("");
      setAuthState("anonymous");
    }
  };

  const sendChat = async (event: FormEvent) => {
    event.preventDefault();
    if (!input.trim() || busy || activeSessionRuns.includes(selectedSessionId)) return;
    if (selectedMode === "plan_execute" && !projectSlug.trim()) { setError("Choose a registered project before starting Plan & Execute mode."); return; }
    setBusy(true);
    setError("");
    const text = input.trim();
    setInput("");
    addTranscript("user", text);
    try {
      await startHermesRun(text);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start the request.");
      setInput(text);
    } finally {
      setBusy(false);
    }
  };

  const cancelTask = async () => {
    if (!taskId) return;
    try {
      const response = await fetch(apiUrl("/v1/tasks/") + encodeURIComponent(taskId) + "/cancel", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf },
      });
      if (!response.ok) throw new Error(await responseError(response));
      setTaskStatus("cancel_requested");
      void refreshTaskBoard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to cancel the coding task.");
    }
  };

  const refreshTaskBoard = useCallback(async () => {
    try {
      const response = await fetch(apiUrl("/v1/tasks?limit=30"), { credentials: "same-origin" });
      if (!response.ok) return;
      const rows = await response.json();
      if (Array.isArray(rows)) setTaskBoard(rows as TaskRow[]);
    } catch {
      return;
    }
  }, []);

  const focusTask = useCallback(async (row: TaskRow) => {
    const terminal = ["completed", "failed", "cancelled", "dispatch_failed", "tests_failed"];
    setTaskId(row.id);
    setTaskStatus(row.status);
    setPullRequestUrl("");
    taskAbortRef.current?.abort();
    try {
      const historyResponse = await fetch(
        apiUrl("/v1/tasks/") + encodeURIComponent(row.id) + "/events/recent?after_id=0&limit=100",
        { credentials: "same-origin" },
      );
      if (historyResponse.ok) {
        const history = await historyResponse.json();
        setTaskEvents((Array.isArray(history) ? history : []).map((item: { id: number; event_type: string; payload: unknown; created_at: string }) => ({
          event: item.event_type,
          data: JSON.stringify(item.payload),
          time: new Date(item.created_at).toLocaleTimeString(),
        })));
        const lastId = (Array.isArray(history) ? history : []).reduce((max: number, item: { id: number }) => Math.max(max, item.id), 0);
        if (!terminal.includes(row.status)) void streamTaskEvents(row.id, lastId);
        return;
      }
    } catch {
      return;
    }
    void streamTaskEvents(row.id);
  }, [streamTaskEvents]);

  const sendCorrection = async (event: FormEvent) => {
    event.preventDefault();
    if (!correctionText.trim() || busy) return;
    const correction = correctionText.trim();
    setBusy(true);
    setError("");
    try {
      if (!projectSlug.trim()) throw new Error("Select a registered project before sending a code correction.");
      const prompt = "Apply this user correction to the selected project. Preserve existing working behavior and constraints. Inspect the repository state, make the smallest coherent change, add or update regression tests, run relevant tests, and report changed files with exact verification output. Do not push, merge, or deploy. User correction: " + correction;
      const response = await fetch(apiUrl("/v1/tasks"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ project_slug: projectSlug.trim(), prompt, task_type: "coding" }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const task = await response.json() as CodingTask;
      setCodingTasks((items) => [task, ...items.filter((item) => item.id !== task.id)].slice(0, 30));
      setSelectedTask(task);
      setTaskId(task.id);
      setTaskStatus(task.status);
      setTaskEvents([]);
      setTaskArtifact(null);
      void streamTaskEvents(task.id);
      addTranscript("system", "Correction submitted to OpenHands coding worker: " + task.id);
      setCorrectionText("");
      setActivePage("runs");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to submit the correction.");
    } finally {
      setBusy(false);
    }
  };

  const stopRun = async () => {
    if (!runId) return;
    try {
      const response = await fetch(apiUrl("/v1/hermes/runs/") + encodeURIComponent(runId) + "/stop", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf },
      });
      if (!response.ok) throw new Error(await responseError(response));
      setRunStatus("stop_requested");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to stop the run.");
    }
  };

  const stopVoice = useCallback(() => {
    setElevenLabsActive(false);
    setVoiceStatus("off");
  }, []);

  const startVoice = () => {
    setError("");
    setVoiceStatus("authorizing");
    setElevenLabsActive(true);
  };

  useEffect(() => {
    const webApp = window.Telegram?.WebApp;
    if (!webApp) return;
    webApp.ready();
    webApp.expand();
    const theme = webApp.themeParams || {};
    const rootStyle = document.documentElement.style;
    if (theme.bg_color) rootStyle.setProperty("--tg-theme-bg-color", theme.bg_color);
    if (theme.text_color) rootStyle.setProperty("--tg-theme-text-color", theme.text_color);
    if (theme.hint_color) rootStyle.setProperty("--tg-theme-hint-color", theme.hint_color);
    if (theme.button_color) rootStyle.setProperty("--tg-theme-button-color", theme.button_color);
    if (theme.button_text_color) rootStyle.setProperty("--tg-theme-button-text-color", theme.button_text_color);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const bootstrapAuth = async () => {
      try {
        const existing = await fetch(apiUrl("/v1/auth/me"), { credentials: "same-origin" });
        let result = existing.ok ? await existing.json() : null;
        const initData = window.Telegram?.WebApp?.initData || "";
        if (!result && initData) {
          const telegramLogin = await fetch(apiUrl("/v1/auth/telegram"), {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ init_data: initData }),
          });
          if (telegramLogin.ok) result = await telegramLogin.json();
        }
        if (cancelled) return;
        if (result?.user_id === "owner") {
          setCsrf(result.csrf_token || "");
          setAuthState("authenticated");
        } else {
          setAuthState("anonymous");
        }
      } catch {
        if (!cancelled) setAuthState("anonymous");
      }
    };
    void bootstrapAuth();
    return () => {
      cancelled = true;
      eventAbortRef.current.forEach((controller) => controller.abort());
      eventAbortRef.current.clear();
      taskAbortRef.current?.abort();
      stopVoice();
    };
  }, [stopVoice]);

  const createSessionState = useCallback(async (slug: string, title = "New chat"): Promise<ChatSession> => {
    let id: string = crypto.randomUUID();
    try {
      const response = await fetch(apiUrl("/v1/sessions"), {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ title, ...(slug ? { project_slug: slug } : {}) }),
      });
      if (response.ok) {
        const created = await response.json() as { id?: string };
        if (created?.id) id = created.id;
      }
    } catch { /* offline: keep a local-only session id */ }
    return { id, title, project_slug: slug, updated_at: new Date().toISOString(), transcript: [], run_history: [] };
  }, [csrf]);

  const createSession = useCallback(async (slug = projectSlug) => {
    const session = await createSessionState(slug);
    setSessions((items) => [session, ...items]);
    selectedSessionRef.current = session.id;
    setSelectedSessionId(session.id);
    setProjectSlug(slug);
    setTranscript([]);
    setRunHistory([]);
    setRunEvents([]);
    setRunId("");
    setRunStatus("idle");
    setError("");
    setActivePage("chat");
  }, [projectSlug, createSessionState]);

  const selectSession = useCallback((session: ChatSession) => {
    selectedSessionRef.current = session.id;
    setSelectedSessionId(session.id);
    setProjectSlug(session.project_slug || "");
    setTranscript(session.transcript || []);
    setRunHistory(session.run_history || []);
    setRunId(session.run_history?.[0]?.run_id || "");
    setRunEvents([]);
    setRunStatus("idle");
    setActivePage("chat");
    void (async () => {
      try {
        const response = await fetch(apiUrl("/v1/sessions/") + encodeURIComponent(session.id) + "/messages", { credentials: "same-origin" });
        if (!response.ok) return;
        const rows = await response.json() as Array<{ role: string; content: string }>;
        if (!Array.isArray(rows) || rows.length === 0) return;
        const restored = rows
          .filter((row) => ["user", "assistant", "system"].includes(row.role) && typeof row.content === "string")
          .map((row) => ({ role: row.role, text: row.content })) as TranscriptItem[];
        setSessions((items) => items.map((item) => item.id === session.id ? { ...item, transcript: restored } : item));
        if (selectedSessionRef.current === session.id) setTranscript(restored);
      } catch { /* keep the local transcript on fetch failure */ }
    })();
  }, []);

  useEffect(() => {
    if (authState !== "authenticated") return;
    void (async () => {
      try {
        const response = await fetch(apiUrl("/v1/sessions"), { credentials: "same-origin" });
        if (!response.ok) return;
        const rows = await response.json() as Array<{ id: string; title: string; project_slug?: string; updated_at: string }>;
        if (!Array.isArray(rows)) return;
        setSessions((items) => {
          const known = new Set(items.map((item) => item.id));
          const merged = [...items];
          for (const row of rows) {
            if (!row?.id || known.has(row.id)) continue;
            merged.push({ id: row.id, title: row.title, project_slug: row.project_slug || "", updated_at: row.updated_at, transcript: [], run_history: [] });
          }
          return merged.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
        });
      } catch { /* offline: local sessions only */ }
    })();
  }, [authState]);

  useEffect(() => {
    if (authState !== "authenticated") { setSessionsLoaded(false); return; }
    try {
      const saved = localStorage.getItem("mpa:owner:chat-sessions:v1");
      const parsed = saved ? JSON.parse(saved) : [];
      if (Array.isArray(parsed) && parsed.length) {
        const valid = parsed.filter((item) => item && typeof item.id === "string" && typeof item.title === "string").slice(0, 80) as ChatSession[];
        setSessions(valid);
        const active = valid[0];
        setSelectedSessionId(active.id);
        setProjectSlug(active.project_slug || "");
        setTranscript(Array.isArray(active.transcript) ? active.transcript : []);
        setRunHistory(Array.isArray(active.run_history) ? active.run_history : []);
      } else {
        const transcriptPrefix = "mpa:owner:chat-transcript:";
        const runPrefix = "mpa:owner:run-history:";
        const legacyScopes = Object.keys(localStorage).filter((key) => key.startsWith(transcriptPrefix));
        const migrated = legacyScopes.map((key): ChatSession | null => {
          const scope = key.slice(transcriptPrefix.length);
          try {
            const messages = JSON.parse(localStorage.getItem(key) || "[]");
            const savedRuns = JSON.parse(localStorage.getItem(runPrefix + scope) || "[]");
            if (!Array.isArray(messages) || messages.length === 0) return null;
            const transcript = messages.filter((item) => item && ["user", "assistant", "system"].includes(item.role) && typeof item.text === "string").slice(-100) as TranscriptItem[];
            const firstPrompt = transcript.find((item) => item.role === "user")?.text || "Previous conversation";
            return { id: crypto.randomUUID(), title: firstPrompt.slice(0, 54), project_slug: scope === "global" ? "" : scope, updated_at: new Date().toISOString(), transcript, run_history: Array.isArray(savedRuns) ? savedRuns.slice(0, 40) : [] };
          } catch { return null; }
        }).filter((item): item is ChatSession => item !== null);
        const initial = migrated.length ? migrated.sort((a, b) => b.updated_at.localeCompare(a.updated_at)) : [{ id: crypto.randomUUID(), title: "Welcome chat", project_slug: "", updated_at: new Date().toISOString(), transcript: [], run_history: [] }];
        setSessions(initial);
        setSelectedSessionId(initial[0].id);
        setProjectSlug(initial[0].project_slug);
        setTranscript(initial[0].transcript);
        setRunHistory(initial[0].run_history);
      }
    } catch {
      const fresh: ChatSession = { id: crypto.randomUUID(), title: "New chat", project_slug: "", updated_at: new Date().toISOString(), transcript: [], run_history: [] };
      setSessions([fresh]); setSelectedSessionId(fresh.id); setTranscript([]); setRunHistory([]);
    } finally { setSessionsLoaded(true); }
  }, [authState]);

  useEffect(() => {
    if (authState !== "authenticated" || !sessionsLoaded || !selectedSessionId) return;
    const currentTitle = sessions.find((item) => item.id === selectedSessionId)?.title || "New chat";
    const firstUserMessage = transcript.find((item) => item.role === "user")?.text;
    const title = currentTitle === "New chat" && firstUserMessage ? firstUserMessage.slice(0, 54) : currentTitle;
    const updated = sessions.map((item) => item.id === selectedSessionId ? { ...item, title, project_slug: projectSlug, updated_at: new Date().toISOString(), transcript: transcript.slice(-100), run_history: runHistory.slice(0, 40) } : item).sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    setSessions(updated);
    try { localStorage.setItem("mpa:owner:chat-sessions:v1", JSON.stringify(updated.slice(0, 80))); }
    catch { setError("Browser storage is full; this chat may not persist after closing the tab."); }
  }, [authState, sessionsLoaded, selectedSessionId, projectSlug, transcript, runHistory]);

  useEffect(() => {
    if (authState !== "authenticated" || !sessionsLoaded) return;
    for (const session of sessions) {
      for (const savedRun of session.run_history || []) {
        if (!["running", "accepted", "queued", "streaming"].includes(savedRun.status) || restoredRunsRef.current.has(savedRun.run_id)) continue;
        restoredRunsRef.current.add(savedRun.run_id);
        setActiveSessionRuns((items) => items.includes(session.id) ? items : [...items, session.id]);
        void (async () => {
          try {
            const response = await fetch(apiUrl("/v1/hermes/runs/") + encodeURIComponent(savedRun.run_id), { credentials: "same-origin" });
            if (!response.ok) throw new Error(await responseError(response));
            const run = await response.json() as Record<string, unknown>;
            const status = String(run.status || "unknown").toLowerCase();
            const terminal = status.includes("complete") || status.includes("finish") ? "completed"
              : status.includes("fail") || status.includes("error") ? "failed"
                : status.includes("stop") || status.includes("cancel") ? "stopped" : "";
            if (terminal) {
              setSessions((items) => items.map((item) => item.id === session.id
                ? { ...item, run_history: (item.run_history || []).map((entry) => entry.run_id === savedRun.run_id ? { ...entry, status: terminal } : entry) }
                : item));
              if (selectedSessionRef.current === session.id) setRunHistory((items) => items.map((entry) => entry.run_id === savedRun.run_id ? { ...entry, status: terminal } : entry));
              const output = String(run.output ?? run.final_response ?? run.message ?? "");
              if (output && !(session.transcript || []).some((entry) => entry.role === "assistant" && entry.text === output)) {
                addSessionTranscript(session.id, "assistant", output);
              }
              setActiveSessionRuns((items) => items.filter((id) => id !== session.id));
              return;
            }
            void streamRunEvents(savedRun.run_id, session.id, session.project_slug || "");
          } catch {
            setSessions((items) => items.map((item) => item.id === session.id
              ? { ...item, run_history: (item.run_history || []).map((entry) => entry.run_id === savedRun.run_id ? { ...entry, status: "unavailable" } : entry) }
              : item));
            setActiveSessionRuns((items) => items.filter((id) => id !== session.id));
            if (selectedSessionRef.current === session.id) setError("Could not restore the saved agent run. Its run record is no longer available from the API.");
          }
        })();
      }
    }
  }, [authState, sessionsLoaded, sessions, addSessionTranscript, streamRunEvents]);

  useEffect(() => {
    if (authState !== "authenticated") {
      setSystemStatus(null);
      return;
    }
    let active = true;
    const controller = new AbortController();
    const refreshStatus = async () => {
      try {
        const response = await fetch(apiUrl("/v1/system/status"), {
          credentials: "same-origin",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("System status unavailable");
        const result = await response.json();
        if (active) setSystemStatus(result as SystemStatus);
      } catch {
        if (active) setSystemStatus(null);
      }
    };
    void refreshStatus();
    const interval = window.setInterval(() => void refreshStatus(), 20000);
    return () => {
      active = false;
      controller.abort();
      window.clearInterval(interval);
    };
  }, [authState]);

  useEffect(() => {
    if (authState !== "authenticated") return;
    let cancelled = false;
    const restoreWorkspace = async () => {
      try {
        const [projectResponse, taskResponse] = await Promise.all([
          fetch(apiUrl("/v1/projects"), { credentials: "same-origin" }),
          fetch(apiUrl("/v1/tasks?limit=30"), { credentials: "same-origin" }),
        ]);
        if (!projectResponse.ok) throw new Error(await responseError(projectResponse));
        if (!taskResponse.ok) throw new Error(await responseError(taskResponse));
        const projectRows = await projectResponse.json();
        const taskRows = await taskResponse.json();
        if (Array.isArray(taskRows)) setCodingTasks(taskRows as CodingTask[]);
        if (cancelled) return;
        const availableProjects = Array.isArray(projectRows) ? projectRows : [];
        setProjects(availableProjects.map((item: { slug: string; name: string }) => ({
          slug: item.slug,
          name: item.name,
        })));
        const active = Array.isArray(taskRows)
          ? taskRows.find((item: { status: string }) => !["completed", "failed", "cancelled", "dispatch_failed"].includes(item.status))
          : null;
        setTaskBoard(Array.isArray(taskRows) ? (taskRows as TaskRow[]) : []);
        if (active) {
          setSelectedTask(active as CodingTask);
          setTaskId(active.id);
          setTaskStatus(active.status);
          if (active.project_slug) setProjectSlug(active.project_slug);
          const historyResponse = await fetch(
            apiUrl("/v1/tasks/") + encodeURIComponent(active.id) + "/events/recent?after_id=0&limit=100",
            { credentials: "same-origin" },
          );
          if (historyResponse.ok) {
            const history = await historyResponse.json();
            if (!cancelled && Array.isArray(history)) {
              setTaskEvents(history.map((item: { id: number; event_type: string; payload: unknown; created_at: string }) => ({
                event: item.event_type,
                data: JSON.stringify(item.payload),
                time: new Date(item.created_at).toLocaleTimeString(),
              })));
              const lastId = history.reduce((max: number, item: { id: number }) => Math.max(max, item.id), 0);
              if (!["completed", "failed", "cancelled", "dispatch_failed"].includes(active.status)) {
                void streamTaskEvents(active.id, lastId);
              }
            }
          } else if (!cancelled) {
            void streamTaskEvents(active.id);
          }
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Unable to restore the workspace.");
      }
    };
    void restoreWorkspace();
    const boardInterval = window.setInterval(() => void refreshTaskBoard(), 30000);
    return () => {
      cancelled = true;
      window.clearInterval(boardInterval);
    };
  }, [authState, refreshTaskBoard, streamTaskEvents]);

  useEffect(() => {
    if (authState !== "authenticated") return;
    const params = new URLSearchParams(window.location.search);
    const requestedPage = params.get("page");
    const allowedPages = new Set(["dashboard", "chat", "runs", "activity", "review", "plans", "reasoning", "system", "models", "agents", "tools"]);
    if (requestedPage && allowedPages.has(requestedPage)) {
      setActivePage(requestedPage as typeof activePage);
    }
    const requestedTaskId = params.get("task_id");
    if (requestedTaskId) {
      setActivePage("runs");
      void selectCodingTask(requestedTaskId);
    }
  }, [authState, selectCodingTask]);

  if (showVoiceMiniApp) {
    return (
      <VoiceMiniApp
        apiUrl={apiUrl}
        onOpenFullDashboard={() => setShowVoiceMiniApp(false)}
      />
    );
  }

  if (authState === "checking") {
    return <main className="center-screen"><div className="panel">Connecting to M_P_A…</div></main>;
  }

  if (authState === "anonymous") {
    return (
      <main className="center-screen">
        <form className="login panel" onSubmit={login}>
          <div className="brand-mark">M</div>
          <p className="eyebrow">PERSONAL AI WORKSPACE</p>
          <h1>Welcome back</h1>
          <p className="muted">Sign in to your private assistant.</p>
          <label htmlFor="password">Owner password</label>
          <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          <button className="primary" type="submit">Sign in</button>
          {error && <p className="error">{error}</p>}
        </form>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark small">M</div>
          <div><strong>M_P_A</strong><span>Personal Agent</span></div>
        </div>
        <div className="topbar-right">
          <span className={"status-dot " + (systemStatus?.inference?.ready ? "active" : "")}></span>
          <span className="muted">{systemStatus?.inference?.ready ? "Agent ready" : "Connecting agent"}</span>
          <select className="top-project-select" value={projectSlug} onChange={(event) => setProjectSlug(event.target.value)} aria-label="Active project">
            <option value="">General chat</option>
            {projects.map((project) => <option key={project.slug} value={project.slug}>{project.name}</option>)}
          </select>
          <button className="ghost" onClick={() => setShowVoiceMiniApp(true)} title="Open Voice Mini App"><Mic size={14} /> Voice UI</button>
          <button className="primary top-new-chat" onClick={() => createSession(projectSlug)}><Plus size={14} /> New chat</button>
          <button className="ghost" onClick={logout}><LogOut size={14} /> Sign out</button>
        </div>
      </header>
      <section className="chat-workspace">
        <aside className="chat-sidebar">
          <div className="sidebar-section-head"><span>PROJECTS</span><small>{projects.length}</small></div>
          <button className={"project-row " + (!projectSlug ? "selected" : "")} onClick={() => { setProjectSlug(""); createSession(""); }}><span className="project-avatar">◎</span><span>General</span></button>
          {projects.map((project) => <button key={project.slug} className={"project-row " + (projectSlug === project.slug ? "selected" : "")} onClick={() => { setProjectSlug(project.slug); createSession(project.slug); }}><span className="project-avatar">{project.name.slice(0,1).toUpperCase()}</span><span>{project.name}</span></button>)}
          <div className="sidebar-section-head sessions-head"><span>RECENT CHATS</span><button onClick={() => createSession(projectSlug)} aria-label="Create new chat">+</button></div>
          <div className="session-list">
            {sessions.filter((session) => !projectSlug || session.project_slug === projectSlug).map((session) => <button key={session.id} className={"session-row " + (selectedSessionId === session.id ? "selected" : "")} onClick={() => selectSession(session)}><span className="session-icon">◌</span><span className="session-copy"><strong>{session.title || "New chat"}</strong><small>{session.project_slug || "General"} · {new Date(session.updated_at).toLocaleDateString()}</small></span></button>)}
            {sessions.filter((session) => !projectSlug || session.project_slug === projectSlug).length === 0 && <p className="sidebar-empty">No chats for this project yet.</p>}
          </div>
          <div className="sidebar-tools">
            <span>WORKSPACE</span>
            <div>
              {[
                { key: "dashboard", label: "Dashboard", icon: <LayoutDashboard size={14} /> },
                { key: "chat", label: "Chat", icon: <MessageSquare size={14} /> },
                { key: "runs", label: "Coding tasks", icon: <Code2 size={14} /> },
                { key: "activity", label: "Activity", icon: <Activity size={14} /> },
                { key: "plans", label: "Plans & To-do", icon: <ListTodo size={14} /> },
                { key: "review", label: "Review & fix", icon: <CheckCircle2 size={14} /> },
                { key: "reasoning", label: "Execution trace", icon: <Terminal size={14} /> },
                { key: "agents", label: "Agents & Modes", icon: <Bot size={14} /> },
                { key: "models", label: "Settings / Models", icon: <Settings size={14} /> },
                { key: "tools", label: "Skills & Tools", icon: <Wrench size={14} /> },
                { key: "system", label: "System map", icon: <Network size={14} /> },
              ].map((item) => (
                <button
                  key={item.key}
                  className={activePage === item.key ? "active" : ""}
                  onClick={() => setActivePage(item.key as typeof activePage)}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </button>
              ))}
            </div>
          </div>
        </aside>
        <div className="main-column chat-main">
          <div className="section-heading chat-heading">
            <div>
              <p className="eyebrow">M_P_A PERSONAL AGENT</p>
              <h1>{sessions.find((session) => session.id === selectedSessionId)?.title || "How can I help?"}</h1>
              <p className="muted">{selectedMode === "chat" ? "Interactive Supervisor · ask a question or tell me what to do; I can use tools and delegate subagents." : "Full pipeline · research, plan, delegate subagents, implement code, test and review the selected project."}</p>
            </div>
            <div className="live-control">
              <button
                className="chat-settings-button"
                type="button"
                aria-label="Open Settings and model providers"
                title="Settings · Providers & Models"
                onClick={() => { setActivePage("models"); void loadModelRoles(); }}
              >
                <Settings size={14} aria-hidden="true" /> Settings
              </button>
              {voiceStatus === "off" || voiceStatus === "failed" || voiceStatus === "closed"
                ? <button className="voice-button" onClick={startVoice}>Start live voice</button>
                : <button className="voice-button stop" onClick={stopVoice}>End voice</button>}
              <span className="hint">Microphone access required</span>
            </div>
          </div>

          <section className={"panel dashboard-panel " + (activePage === "dashboard" ? "" : "page-hidden")}>
            <div className="dashboard-heading">
              <div>
                <p className="eyebrow">M_P_A CONTROL CENTER</p>
                <h2>Operations dashboard</h2>
                <p className="muted">Live overview of your agent, projects, durable tasks, model setup and recent execution activity.</p>
              </div>
              <button className="ghost icon-btn" type="button" onClick={() => { void refreshTaskBoard(); void loadModelRoles(); void loadAgentConfig(); void loadSkills(); }}>
                <RefreshCw size={14} /> Refresh dashboard
              </button>
            </div>

            <div className="dashboard-kpis">
              <article className="dashboard-kpi">
                <span><Activity size={13} /> Runtime</span>
                <strong className={systemStatus?.overall === "healthy" ? "kpi-good" : systemStatus?.overall === "degraded" ? "kpi-warn" : ""}>{systemStatus?.overall || "checking"}</strong>
                <small>{systemStatus?.checked_at ? "Checked " + new Date(systemStatus.checked_at).toLocaleTimeString() : "Waiting for service status"}</small>
              </article>
              <article className="dashboard-kpi">
                <span><MessageSquare size={13} /> Active chat runs</span>
                <strong>{activeSessionRuns.length}</strong>
                <small>Live Hermes sessions</small>
              </article>
              <article className="dashboard-kpi">
                <span><Code2 size={13} /> Open coding tasks</span>
                <strong>{codingTasks.filter((task) => !["completed", "failed", "cancelled", "dispatch_failed"].includes(task.status)).length}</strong>
                <small>DBOS / OpenHands work</small>
              </article>
              <article className="dashboard-kpi">
                <span><ShieldAlert size={13} /> Failed tasks</span>
                <strong className={codingTasks.some((task) => ["failed", "tests_failed", "dispatch_failed"].includes(task.status)) ? "kpi-bad" : ""}>{codingTasks.filter((task) => ["failed", "tests_failed", "dispatch_failed"].includes(task.status)).length}</strong>
                <small>Require review</small>
              </article>
              <article className="dashboard-kpi">
                <span><FolderGit2 size={13} /> Projects</span>
                <strong>{projects.length}</strong>
                <small>Registered workspaces</small>
              </article>
              <article className="dashboard-kpi">
                <span><Sparkles size={13} /> Enabled skills</span>
                <strong>{skills.filter((skill) => skill.enabled).length}</strong>
                <small>Reusable agent capabilities</small>
              </article>
            </div>

            <div className="dashboard-content-grid">
              <section className="dashboard-card">
                <div className="history-heading"><strong><LayoutDashboard size={14} /> Quick actions</strong><span className="muted small-text">Control your workspace</span></div>
                <div className="dashboard-shortcuts">
                  <button className="dashboard-shortcut" type="button" onClick={() => setShowVoiceMiniApp(true)}>
                    <strong><Mic size={14} /> Voice Mini App</strong><small>Launch Egyptian Arabic live voice UI</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => { void refreshTaskBoard(); void loadModelRoles(); void loadAgentConfig(); void loadSkills(); }}>
                    <strong><RefreshCw size={14} /> Probe System</strong><small>Refresh runtime, DBOS & MCP status</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => { setSelectedMode("chat"); setActivePage("chat"); }}>
                    <strong><MessageSquare size={14} /> Open Chat</strong><small>Talk to the Supervisor in the workspace</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => { setSelectedMode("plan_execute"); setActivePage("chat"); }}>
                    <strong><Bot size={14} /> Plan & Execute</strong><small>Research, implement, test and review</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => setActivePage("runs")}>
                    <strong><Code2 size={14} /> Coding tasks</strong><small>Inspect durable tasks, artifacts and diffs</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => { setActivePage("models"); void loadModelRoles(); }}>
                    <strong><Settings size={14} /> Providers & Models</strong><small>Configure the five model roles</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => { setActivePage("tools"); void loadSkills(); void loadIntegrationStatus(); }}>
                    <strong><Wrench size={14} /> Skills & Tools</strong><small>Manage skills and connected integrations</small>
                  </button>
                  <button className="dashboard-shortcut" type="button" onClick={() => setActivePage("reasoning")}>
                    <strong><Terminal size={14} /> Execution trace</strong><small>Plans, tool events and agent sub-tasks</small>
                  </button>
                </div>
              </section>

              <section className="dashboard-card">
                <div className="history-heading"><strong><Cpu size={14} /> Service readiness</strong><button className="ghost" type="button" onClick={() => setActivePage("system")}>System map</button></div>
                {systemStatus?.services ? (
                  <div className="dashboard-service-list">
                    {Object.entries(systemStatus.services).map(([name, state]) => (
                      <div className="dashboard-service-row" key={name}>
                        <span><i className={state === "ok" ? "service-ok" : state === "unavailable" ? "service-down" : "service-warn"} />{name}</span>
                        <small>{state}</small>
                      </div>
                    ))}
                  </div>
                ) : <p className="empty-state compact">Service probes have not returned yet.</p>}
                <div className="dashboard-runtime-meta">
                  <span>Inference</span><strong>{systemStatus?.inference?.ready ? "Ready" : "Not ready"}</strong>
                  <span>Provider / model</span><strong>{systemStatus?.inference?.provider || "—"}{systemStatus?.inference?.model ? " · " + systemStatus.inference.model : ""}</strong>
                  <span>GitHub App</span><strong>{systemStatus?.github?.app_ready ? "Configured" : "Not configured"}</strong>
                </div>
              </section>

              <section className="dashboard-card">
                <div className="history-heading"><strong><Code2 size={14} /> Recent tasks ({taskBoard.length})</strong><button className="ghost" type="button" onClick={() => setActivePage("runs")}>All tasks</button></div>
                <div className="dashboard-card-scroll">
                  {taskBoard.slice((dashTaskPage - 1) * 5, dashTaskPage * 5).map((row) => (
                    <button className="dashboard-task-row" type="button" key={row.id} onClick={() => { setActivePage("runs"); void focusTask(row); }}>
                      <span className={"status-pill " + row.status}>{row.status.replaceAll("_", " ")}</span>
                      <span><strong>{row.project_slug}</strong><small>{row.id.slice(0, 8)} · {new Date(row.created_at).toLocaleString()}</small></span>
                    </button>
                  ))}
                  {taskBoard.length === 0 && <p className="empty-state compact">No durable tasks have been created yet.</p>}
                </div>
                {taskBoard.length > 5 && (
                  <div className="dashboard-pagination">
                    <button className="ghost" type="button" disabled={dashTaskPage <= 1} onClick={() => setDashTaskPage((p) => Math.max(1, p - 1))}><ChevronLeft size={14} /> Prev</button>
                    <span>Page {dashTaskPage} of {Math.max(1, Math.ceil(taskBoard.length / 5))}</span>
                    <button className="ghost" type="button" disabled={dashTaskPage >= Math.ceil(taskBoard.length / 5)} onClick={() => setDashTaskPage((p) => p + 1)}>Next <ChevronRight size={14} /></button>
                  </div>
                )}
              </section>

              <section className="dashboard-card">
                <div className="history-heading"><strong><Activity size={14} /> Latest agent activity ({runEvents.length + taskEvents.length})</strong><button className="ghost" type="button" onClick={() => setActivePage("reasoning")}>Full trace</button></div>
                <div className="dashboard-card-scroll">
                  {[...runEvents, ...taskEvents].reverse().slice((dashActivityPage - 1) * 5, dashActivityPage * 5).map((event, index) => (
                    <article className="dashboard-event-row" key={index}>
                      <time>{event.time}</time><strong>{event.event}</strong><p>{event.data.slice(0, 260)}</p>
                    </article>
                  ))}
                  {runEvents.length + taskEvents.length === 0 && <p className="empty-state compact">Agent plans, tool activity and verification events will appear here while work runs.</p>}
                </div>
                {runEvents.length + taskEvents.length > 5 && (
                  <div className="dashboard-pagination">
                    <button className="ghost" type="button" disabled={dashActivityPage <= 1} onClick={() => setDashActivityPage((p) => Math.max(1, p - 1))}><ChevronLeft size={14} /> Prev</button>
                    <span>Page {dashActivityPage} of {Math.max(1, Math.ceil((runEvents.length + taskEvents.length) / 5))}</span>
                    <button className="ghost" type="button" disabled={dashActivityPage >= Math.ceil((runEvents.length + taskEvents.length) / 5)} onClick={() => setDashActivityPage((p) => p + 1)}>Next <ChevronRight size={14} /></button>
                  </div>
                )}
              </section>
            </div>
          </section>

          <div className={activePage === "system" ? "" : "page-hidden"}><ArchitectureMap status={systemStatus} /></div>

          <section className={"panel models-panel " + (activePage === "models" ? "" : "page-hidden")}>
            <div className="models-heading">
              <div>
                <p className="eyebrow"><Settings size={12} /> SETTINGS / PROVIDERS & MODELS</p>
                <h2>Choose the provider and model for each role</h2>
                <p className="muted">This is the model settings page. Select a provider per role, browse its live catalog or enter a model ID, press Save selection, then Test tool calling. No provider or model is preselected; inference may be billed by the selected provider.</p>
                <div className="provider-readiness">
                  <span className={providerReadiness?.openrouter.configured ? "provider-ready" : "provider-missing"}>
                    {providerReadiness?.openrouter.configured ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
                    OpenRouter key {providerReadiness?.openrouter.configured ? "configured" : "not configured"}
                  </span>
                  <span className={providerReadiness?.gemini.configured ? "provider-ready" : "provider-missing"}>
                    {providerReadiness?.gemini.configured ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
                    Google key {providerReadiness?.gemini.configured ? "configured" : "not configured"}
                  </span>
                  <span className={providerReadiness?.groq.configured ? "provider-ready" : "provider-missing"}>
                    {providerReadiness?.groq.configured ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
                    Groq key {providerReadiness?.groq.configured ? "configured" : "not configured"}
                  </span>
                  <span className={providerReadiness?.huggingface.configured ? "provider-ready" : "provider-missing"}>
                    {providerReadiness?.huggingface.configured ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
                    Hugging Face token {providerReadiness?.huggingface.configured ? "configured" : "not configured"}
                  </span>
                </div>
              </div>
              <button className="ghost" type="button" onClick={() => void loadModelRoles()}><RefreshCw size={14} /> Refresh roles</button>
            </div>
            {modelError && <p className="error">{modelError}</p>}

            <div className="model-catalog-search">
              <select value={catalogTargetRole} onChange={(event) => { setCatalogTargetRole(event.target.value as ModelRoleName); setModelCatalog([]); }}>
                {modelRoles.map((role) => <option key={role.role} value={role.role}>{role.label}</option>)}
              </select>
              <input value={modelCatalogQuery} onChange={(event) => setModelCatalogQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); void searchModelCatalog(); } }} placeholder="Search model ID or name" />
              <button className="primary" type="button" disabled={!modelRoles.find((item) => item.role === catalogTargetRole)?.provider} onClick={() => void searchModelCatalog()}><Search size={14} /> Search provider catalog</button>
              <div className="model-tier-pills" role="group" aria-label="Filter models by tier">
                {(["all", "free", "paid"] as const).map((tier) => (
                  <button
                    key={tier}
                    type="button"
                    className={modelTierFilter === tier ? "primary" : "ghost"}
                    onClick={() => setModelTierFilter(tier)}
                  >
                    {tier === "all" ? "All Models" : tier === "free" ? "Free Only" : "Paid Only"}
                  </button>
                ))}
              </div>
            </div>

            <div className="model-role-grid">
              {modelRoles.map((role) => {
                const isProviderOk = (prov: Exclude<ModelProvider, "">) => {
                  if (prov === "huggingface") return false;
                  return Boolean(providerReadiness?.[prov]?.configured);
                };
                const filteredPresets = MODEL_PRESETS.filter((p) => modelTierFilter === "all" || p.tier === modelTierFilter);
                const freeWorking = filteredPresets.filter((p) => p.tier === "free" && !p.disabled && isProviderOk(p.provider));
                const paidWorking = filteredPresets.filter((p) => p.tier === "paid" && !p.disabled && isProviderOk(p.provider));
                const disabledPresets = filteredPresets.filter((p) => p.disabled || !isProviderOk(p.provider));

                return (
                <article className="model-role-card" key={role.role}>
                  <div className="model-role-card-head">
                    <div><span className="model-provider">MODEL ROLE · {role.role.toUpperCase()}</span><h3>{role.label}</h3></div>
                    <span className={"model-role-dot " + (role.configured ? "configured" : "unconfigured")}>{role.configured ? "●" : "○"}</span>
                  </div>
                  <label htmlFor={"preset-" + role.role}>Quick Select (Free / Paid)</label>
                  <select
                    id={"preset-" + role.role}
                    value={role.provider && role.model ? `${role.provider}::${role.model}` : ""}
                    onChange={(event) => {
                      const val = event.target.value;
                      if (!val) return;
                      const [prov, ...rest] = val.split("::");
                      const modelId = rest.join("::");
                      updateModelDraft(role.role, "provider", prov);
                      updateModelDraft(role.role, "model", modelId);
                    }}
                  >
                    <option value="">Choose from Free / Paid list…</option>
                    {freeWorking.length > 0 && (
                      <optgroup label="Free Models (Verified & Active)">
                        {freeWorking.map((p) => (
                          <option key={`${p.provider}::${p.id}`} value={`${p.provider}::${p.id}`}>{p.label}</option>
                        ))}
                      </optgroup>
                    )}
                    {paidWorking.length > 0 && (
                      <optgroup label="Paid Models (Credits Required)">
                        {paidWorking.map((p) => (
                          <option key={`${p.provider}::${p.id}`} value={`${p.provider}::${p.id}`}>{p.label}</option>
                        ))}
                      </optgroup>
                    )}
                    {disabledPresets.length > 0 && (
                      <optgroup label="Disabled (Unavailable / Exhausted)">
                        {disabledPresets.map((p) => (
                          <option key={`${p.provider}::${p.id}`} value={`${p.provider}::${p.id}`} disabled>
                            {p.label}{!p.disabled && !isProviderOk(p.provider) ? " (Disabled · Key missing)" : ""}
                          </option>
                        ))}
                      </optgroup>
                    )}
                  </select>
                  <label htmlFor={"provider-" + role.role}>Provider</label>
                  <select id={"provider-" + role.role} value={role.provider} onChange={(event) => updateModelDraft(role.role, "provider", event.target.value)}>
                    <option value="">Choose provider</option>
                    <option value="gemini" disabled={providerReadiness ? !providerReadiness.gemini.configured : false}>
                      Google Gemini {providerReadiness && !providerReadiness.gemini.configured ? "(Disabled · Not configured)" : "(Free & Paid)"}
                    </option>
                    <option value="groq" disabled={providerReadiness ? !providerReadiness.groq.configured : false}>
                      Groq {providerReadiness && !providerReadiness.groq.configured ? "(Disabled · Not configured)" : "(Free tier · 1,000 req/day)"}
                    </option>
                    <option value="openrouter" disabled={providerReadiness ? !providerReadiness.openrouter.configured : false}>
                      OpenRouter {providerReadiness && !providerReadiness.openrouter.configured ? "(Disabled · Not configured)" : "(Free & Paid)"}
                    </option>
                    <option value="huggingface" disabled>
                      Hugging Face (Disabled · Credits exhausted 402)
                    </option>
                  </select>
                  <label htmlFor={"model-" + role.role}>Model ID</label>
                  <input id={"model-" + role.role} value={role.model} onChange={(event) => updateModelDraft(role.role, "model", event.target.value)} spellCheck={false} autoComplete="off" placeholder={role.provider === "huggingface" ? "e.g. deepseek-ai/DeepSeek-V4.1-Flash" : role.provider === "gemini" ? "e.g. gemini-3.5-flash-lite" : role.provider === "groq" ? "e.g. openai/gpt-oss-120b" : role.provider === "openrouter" ? "e.g. deepseek/deepseek-v4.1-flash" : "Choose provider first"} />
                  <button className="ghost model-browse-button" type="button" disabled={!role.provider} onClick={() => { setCatalogTargetRole(role.role); setModelCatalog([]); setModelCatalogQuery(""); }}>Browse {role.provider === "gemini" ? "Google Gemini" : role.provider === "groq" ? "Groq" : role.provider === "openrouter" ? "OpenRouter" : "Hugging Face"} models</button>
                  <label htmlFor={"reasoning-" + role.role}>Reasoning effort</label>
                  <select id={"reasoning-" + role.role} value={role.reasoning_effort} onChange={(event) => updateModelDraft(role.role, "reasoning_effort", event.target.value)}>
                    {["none", "minimal", "low", "medium", "high", "xhigh"].map((value) => <option key={value} value={value}>{value}</option>)}
                  </select>
                  <div className="model-role-description">
                    {role.role === "chat" && "Interactive Supervisor model for normal conversation, tool use and delegation."}
                    {role.role === "inspection" && "Research and inspection agent for sources, browser, MCP and repository evidence."}
                    {role.role === "planning" && "Plan & Execute Supervisor for large projects and end-to-end orchestration."}
                    {role.role === "coding" && "OpenHands coding execution model routed through the selected provider."}
                    {role.role === "review" && "Independent reviewer after deterministic tests and before PR publication."}
                  </div>
                  <div className="model-role-actions">
                    <button className="primary" type="button" disabled={modelBusyRole === role.role || !role.provider || !role.model.trim()} onClick={() => void saveModelRole(role.role)}><Save size={14} /> {modelBusyRole === role.role ? "Working…" : "Save selection"}</button>
                    <button className="ghost" type="button" disabled={modelBusyRole === role.role || !role.configured} onClick={() => void testModelRole(role.role)}><Zap size={14} /> Test tool calling</button>
                  </div>
                  {modelTestResults[role.role] && <p className="model-test-result">{modelTestResults[role.role]}</p>}
                  <small className="model-updated">{role.configured ? "Configured · saved " + (role.updated_at ? new Date(role.updated_at).toLocaleString() : "") : "Not configured · select a provider and model"}</small>
                </article>
                );
              })}
              {modelRoles.length === 0 && <p className="empty-state">Loading model roles…</p>}
            </div>

            <div className="model-catalog-list">
              <div className="history-heading"><strong>{modelRoles.find((item) => item.role === catalogTargetRole)?.provider === "gemini" ? "Google Gemini" : modelRoles.find((item) => item.role === catalogTargetRole)?.provider === "huggingface" ? "Hugging Face" : "OpenRouter"} live catalog</strong><span className="muted small-text">{modelCatalog.length} results · target: {catalogTargetRole}</span></div>
              {modelCatalog.slice(0, 24).map((model) => (
                <div className="model-catalog-row" key={model.id}>
                  <span><strong>{model.name}</strong><small>{model.id}{model.context_length ? " · " + model.context_length.toLocaleString() + " context" : ""}{model.prompt_price_per_token ? " · $" + (Number(model.prompt_price_per_token) * 1_000_000).toFixed(4) + "/M in" : ""}{model.completion_price_per_token ? " · $" + (Number(model.completion_price_per_token) * 1_000_000).toFixed(4) + "/M out" : ""}</small></span>
                  <button type="button" className="ghost" onClick={() => updateModelDraft(catalogTargetRole, "model", model.id)}>Select for {catalogTargetRole}</button>
                </div>
              ))}
              {modelCatalog.length === 0 && <p className="empty-state compact">Choose OpenRouter, Google Gemini or Hugging Face, then search its live model catalog. Nothing is selected automatically.</p>}
            </div>
          </section>

          <section className={"panel agents-panel " + (activePage === "agents" ? "" : "page-hidden")}>
            <div className="models-heading">
              <div>
                <p className="eyebrow">SUPERVISOR & AGENT FACTORY</p>
                <h2>Choose the agent for each mode</h2>
                <p className="muted">Chat and Plan & Execute can use different agents. Each agent has its own instructions and maps to a model role configured above.</p>
              </div>
              <button className="ghost" type="button" onClick={() => void loadAgentConfig()}>Refresh agents</button>
            </div>
            <div className="agent-mode-grid">
              {(["chat", "plan_execute"] as AgentModeName[]).map((mode) => {
                const selected = agentConfig?.modes[mode];
                return (
                  <article className="agent-mode-card" key={mode}>
                    <span className="model-provider">MODE · {mode.toUpperCase()}</span>
                    <h3>{mode === "chat" ? "Normal Chat" : "Plan & Execute"}</h3>
                    <p className="muted">{mode === "chat" ? "Interactive supervisor: answer, ask, use tools, delegate focused work and follow up." : "Autonomous project workflow: research, knowledge gathering, decomposition, subagents, coding, tests and review."}</p>
                    <label htmlFor={"agent-mode-" + mode}>Agent</label>
                    <select id={"agent-mode-" + mode} value={selected?.agent_id || ""} onChange={(event) => updateAgentModeDraft(mode, event.target.value)}>
                      <option value="">Choose agent</option>
                      {(agentConfig?.profiles || []).map((profile) => <option key={profile.id} value={profile.id}>{profile.name} · {profile.model_role}</option>)}
                    </select>
                    <div className="agent-mode-selected">
                      {agentConfig?.profiles.find((profile) => profile.id === selected?.agent_id)?.description || "Choose an agent profile from Settings."}
                    </div>
                    <button className="primary" type="button" disabled={!selected?.agent_id || agentConfigBusy === "mode:" + mode} onClick={() => void saveAgentMode(mode)}>{agentConfigBusy === "mode:" + mode ? "Saving…" : "Save agent for this mode"}</button>
                  </article>
                );
              })}
            </div>

            <div className="agent-profile-list">
              <div className="history-heading"><strong>Agent profiles & sub-prompts</strong><span className="muted small-text">Edit the system instructions used for future runs</span></div>
              {(agentConfig?.profiles || []).map((profile) => (
                <article className="agent-profile-card" key={profile.id}>
                  <div className="agent-profile-heading">
                    <div><h3>{profile.name}</h3><small>{profile.id} · model role: {profile.model_role}</small></div>
                    <span className="agent-capability-count">{profile.capabilities.length} capability groups</span>
                  </div>
                  <label htmlFor={"profile-name-" + profile.id}>Agent name</label>
                  <input id={"profile-name-" + profile.id} value={profile.name} onChange={(event) => updateAgentProfileDraft(profile.id, "name", event.target.value)} />
                  <label htmlFor={"profile-description-" + profile.id}>Description</label>
<label htmlFor={"profile-role-" + profile.id}>Model role</label>
<select id={"profile-role-" + profile.id} value={profile.model_role} onChange={(event) => updateAgentProfileDraft(profile.id, "model_role", event.target.value)}>{modelRoles.map((role) => <option key={role.role} value={role.role}>{role.label}</option>)}</select>
                  <input id={"profile-description-" + profile.id} value={profile.description} onChange={(event) => updateAgentProfileDraft(profile.id, "description", event.target.value)} />
                  <label htmlFor={"profile-instructions-" + profile.id}>System prompt / sub-prompt</label>
                  <textarea id={"profile-instructions-" + profile.id} value={profile.instructions} onChange={(event) => updateAgentProfileDraft(profile.id, "instructions", event.target.value)} rows={7} />
                  <label className="agent-enabled-control"><input type="checkbox" checked={profile.enabled} onChange={(event) => updateAgentProfileDraft(profile.id, "enabled", event.target.checked)} /> Enable this agent profile</label>
                  <div className="agent-capabilities">{profile.capabilities.map((capability) => <span key={capability}>{capability}</span>)}</div>
                  <button className="primary" type="button" disabled={agentConfigBusy === "profile:" + profile.id} onClick={() => void saveAgentProfile(profile.id)}>{agentConfigBusy === "profile:" + profile.id ? "Saving…" : "Save agent instructions"}</button>
                </article>
              ))}
            <article className="agent-profile-card new-agent-card">
              <div><span className="model-provider">CREATE A SPECIALIST</span><h3>New custom agent</h3></div>
              <label htmlFor="new-agent-id">Agent ID</label>
              <input id="new-agent-id" value={newAgentId} onChange={(event) => setNewAgentId(event.target.value)} placeholder="e.g. backend_architect" />
              <label htmlFor="new-agent-name">Agent name</label>
              <input id="new-agent-name" value={newAgentName} onChange={(event) => setNewAgentName(event.target.value)} placeholder="Backend Architect" />
              <label htmlFor="new-agent-description">Description</label>
              <input id="new-agent-description" value={newAgentDescription} onChange={(event) => setNewAgentDescription(event.target.value)} placeholder="What this agent is responsible for" />
              <label htmlFor="new-agent-role">Model role</label>
              <select id="new-agent-role" value={newAgentModelRole} onChange={(event) => setNewAgentModelRole(event.target.value as ModelRoleName)}>
                {modelRoles.map((role) => <option key={role.role} value={role.role}>{role.label}</option>)}
              </select>
              <label htmlFor="new-agent-instructions">System prompt / sub-prompt</label>
              <textarea id="new-agent-instructions" rows={7} value={newAgentInstructions} onChange={(event) => setNewAgentInstructions(event.target.value)} placeholder="Define role, objective, tools, project scope, constraints, deliverables and acceptance criteria." />
              <button className="primary" type="button" disabled={agentConfigBusy === "create"} onClick={() => void createAgentProfile()}>{agentConfigBusy === "create" ? "Creating…" : "Create agent profile"}</button>
            </article>
              {!agentConfig && <p className="empty-state">Loading agent profiles and mode settings…</p>}
            </div>
          </section>
          <section className={"panel task-panel tools-panel " + (activePage === "tools" ? "" : "page-hidden")}>
            <div className="models-heading">
              <div><p className="eyebrow">FULL CONTROL CENTER</p><h2>Skills, projects & integrations</h2><p className="muted">Manage reusable agent instructions, registered repositories, Kaggle notebooks and private Hugging Face buckets. Credentials stay on the server.</p></div>
              <button className="ghost" type="button" onClick={() => { void loadSkills(); void loadIntegrationStatus(); void refreshTaskBoard(); }}>Refresh everything</button>
            </div>
            {modelError && <p className="error">{modelError}</p>}
            <section className="tools-section">
              <div className="history-heading"><strong>Workspace Skills</strong><span className="muted small-text">{skills.filter((item) => item.enabled).length} enabled ? applied to future runs</span></div>
              <p className="muted small-text">These owner-managed prompt skills are saved in PostgreSQL and injected into the selected Chat or Plan & Execute run. They do not overwrite built-in Hermes skill files.</p>
              {skills.map((skill) => <article className="tool-card" key={skill.id}>
                <div className="tool-card-head"><div><strong>{skill.name}</strong><small>{skill.id} ? {skill.mode.replace("_", " ")}</small></div><label className="switch-control"><input type="checkbox" checked={skill.enabled} disabled={skillBusy} onChange={(event) => void toggleSkill(skill, event.target.checked)} /><span>{skill.enabled ? "Enabled" : "Disabled"}</span></label></div>
                <p className="muted">{skill.description}</p><details><summary>View instructions</summary><pre>{skill.instructions}</pre></details>
                <div className="tool-actions"><button className="ghost" type="button" disabled={skillBusy} onClick={() => { setSkillDraftId(skill.id); setSkillDraftName(skill.name); setSkillDraftDescription(skill.description); setSkillDraftInstructions(skill.instructions); setSkillDraftMode(skill.mode); }}>Edit in form</button><button className="ghost danger" type="button" disabled={skillBusy} onClick={() => void deleteSkill(skill.id)}>Delete</button></div>
              </article>)}
              {skills.length === 0 && <p className="empty-state compact">No custom skills yet. Create one below.</p>}
              <div className="tool-form">
                <h3>{skills.some((item) => item.id === skillDraftId) ? "Edit skill" : "Create a skill"}</h3>
                <div className="tool-form-grid"><label>Skill ID<input value={skillDraftId} disabled={skills.some((item) => item.id === skillDraftId)} onChange={(event) => setSkillDraftId(event.target.value)} placeholder="research_web" /></label><label>Name<input value={skillDraftName} onChange={(event) => setSkillDraftName(event.target.value)} placeholder="Research Specialist" /></label><label>Description<input value={skillDraftDescription} onChange={(event) => setSkillDraftDescription(event.target.value)} placeholder="What this skill adds" /></label><label>Apply to<select value={skillDraftMode} onChange={(event) => setSkillDraftMode(event.target.value as SkillRow["mode"])}><option value="both">Both modes</option><option value="chat">Chat only</option><option value="plan_execute">Plan & Execute only</option></select></label></div>
                <label>Skill instructions<textarea rows={6} value={skillDraftInstructions} onChange={(event) => setSkillDraftInstructions(event.target.value)} placeholder="Describe task approach, tool usage, rules, output format and verification standards." /></label>
                <div className="tool-actions"><button className="primary" type="button" disabled={skillBusy || !skillDraftId.trim() || !skillDraftName.trim() || skillDraftInstructions.trim().length < 20} onClick={() => void saveSkill(skills.find((item) => item.id === skillDraftId))}>{skillBusy ? "Saving?" : skills.some((item) => item.id === skillDraftId) ? "Save skill" : "Create skill"}</button><button className="ghost" type="button" onClick={() => { setSkillDraftId(""); setSkillDraftName(""); setSkillDraftDescription(""); setSkillDraftInstructions(""); setSkillDraftMode("both"); }}>Clear</button></div>
              </div>
            </section>

            <section className="tools-section">
              <div className="history-heading"><strong>Registered projects</strong><span className="muted small-text">{projects.length} projects</span></div>
              <div className="integration-status-grid"><div><strong>Current project</strong><span>{projectSlug || "General chat"}</span></div><div><strong>Coding tasks</strong><span>{taskBoard.length} recent</span></div><div><strong>Worker</strong><span>{systemStatus?.services.task_worker || "unknown"}</span></div></div>
              <form className="tool-form" onSubmit={createProject}>
                <h3>Register GitHub project</h3>
                <div className="tool-form-grid"><label>Project slug<input value={newProjectSlug} onChange={(event) => setNewProjectSlug(event.target.value)} placeholder="my-project" /></label><label>Display name<input value={newProjectName} onChange={(event) => setNewProjectName(event.target.value)} placeholder="My Project" /></label><label>HTTPS repository URL<input value={newProjectRepository} onChange={(event) => setNewProjectRepository(event.target.value)} placeholder="https://github.com/owner/repo" /></label><label>Default branch<input value={newProjectBranch} onChange={(event) => setNewProjectBranch(event.target.value)} placeholder="main" /></label></div>
                <button className="primary" type="submit" disabled={projectBusy || !newProjectSlug.trim() || !newProjectName.trim() || !newProjectRepository.trim()}>{projectBusy ? "Registering?" : "Register project"}</button>
              </form>
            </section>

            <section className="tools-section">
              <div className="history-heading"><strong>Integration control</strong><button className="ghost" type="button" onClick={() => void loadIntegrationStatus()}>Refresh status</button></div>
              <div className="integration-status-grid">
                <div><strong>Kaggle API</strong><span>{integrationStatus?.kaggle_configured ? "Token configured" : "Token missing"} ? CLI {integrationStatus?.kaggle_cli_installed ? "ready" : "missing"}</span></div>
                <div><strong>Hugging Face</strong><span>{integrationStatus?.huggingface_configured ? "Token configured" : "Token missing"} ? CLI {integrationStatus?.hf_cli_installed ? "ready" : "missing"}</span></div>
                <div><strong>n8n MCP</strong><span>{integrationStatus?.n8n_configured ? "Configured for Hermes" : "Not configured"}</span></div>
                <div><strong>LLM Providers</strong><span>{Object.entries(integrationStatus?.providers || {}).filter(([,ready]) => ready).map(([name]) => name).join(", ") || "No provider keys configured"}</span></div>
              </div>
              <div className="integration-tool-grid">
                <article className="tool-card">
                  <h3>Kaggle Notebooks</h3><p className="muted small-text">Save or run a notebook directory from the selected project. kernel-metadata.json must mark the kernel private.</p>
                  <label>Notebook folder inside project<input value={kaggleNotebookPath} onChange={(event) => setKaggleNotebookPath(event.target.value)} placeholder="experiments/my-notebook" /></label>
                  <label>Accelerator<select value={kaggleAccelerator} onChange={(event) => setKaggleAccelerator(event.target.value)}><option value="">Default</option>{["NvidiaTeslaT4","NvidiaTeslaA100","NvidiaL4","NvidiaL4X1","NvidiaH100","NvidiaRtxPro6000","TpuV5E8","TpuV6E8"].map((value) => <option key={value}>{value}</option>)}</select></label>
                  <label className="switch-control"><input type="checkbox" checked={kaggleSaveOnly} onChange={(event) => setKaggleSaveOnly(event.target.checked)} /><span>Save only (do not run)</span></label>
                  <div className="tool-actions"><button className="primary" type="button" disabled={!projectSlug || !kaggleNotebookPath.trim() || integrationBusy !== "" || !integrationStatus?.kaggle_configured} onClick={() => void runIntegrationAction("Kaggle push", "/v1/integrations/kaggle/kernels/push", { project_slug: projectSlug, notebook_path: kaggleNotebookPath.trim(), accelerator: kaggleAccelerator || null, timeout_seconds: 3600, save_only: kaggleSaveOnly })}>{integrationBusy === "Kaggle push" ? "Working?" : kaggleSaveOnly ? "Save notebook" : "Save & run notebook"}</button><button className="ghost" type="button" disabled={integrationBusy !== "" || !integrationStatus?.kaggle_configured} onClick={() => void runIntegrationAction("Kaggle kernels", "/v1/integrations/kaggle/kernels/list")}>List my kernels</button></div>
                  <label>Kernel reference<input value={kaggleKernelRef} onChange={(event) => setKaggleKernelRef(event.target.value)} placeholder="username/kernel-slug" /></label>
                  <div className="tool-actions"><button className="ghost" type="button" disabled={!kaggleKernelRef.trim() || integrationBusy !== ""} onClick={() => void runIntegrationAction("Kaggle status", "/v1/integrations/kaggle/kernels/status", { kernel_ref: kaggleKernelRef.trim() })}>Status</button><button className="ghost" type="button" disabled={!kaggleKernelRef.trim() || integrationBusy !== ""} onClick={() => void runIntegrationAction("Kaggle logs", "/v1/integrations/kaggle/kernels/logs", { kernel_ref: kaggleKernelRef.trim() })}>Logs</button></div>
                  <label>Output/source destination inside project<input value={kaggleDestinationPath} onChange={(event) => setKaggleDestinationPath(event.target.value)} placeholder="artifacts/kaggle" /></label>
                  <div className="tool-actions"><button className="ghost" type="button" disabled={!projectSlug || !kaggleKernelRef.trim() || !kaggleDestinationPath.trim() || integrationBusy !== ""} onClick={() => void runIntegrationAction("Kaggle output", "/v1/integrations/kaggle/kernels/output", { project_slug: projectSlug, kernel_ref: kaggleKernelRef.trim(), destination_path: kaggleDestinationPath.trim() })}>Download outputs</button><button className="ghost" type="button" disabled={!projectSlug || !kaggleKernelRef.trim() || !kaggleDestinationPath.trim() || integrationBusy !== ""} onClick={() => void runIntegrationAction("Kaggle pull", "/v1/integrations/kaggle/kernels/pull", { project_slug: projectSlug, kernel_ref: kaggleKernelRef.trim(), destination_path: kaggleDestinationPath.trim() })}>Pull notebook source</button></div>
                </article>
                <article className="tool-card">
                  <h3>Hugging Face Storage</h3><p className="muted small-text">Create private buckets, list files and sync project folders. Uploads reject secrets, env files, private keys and Git internals.</p>
                  <label>Bucket reference<input value={hfBucketRef} onChange={(event) => setHfBucketRef(event.target.value)} placeholder="username/project-bucket" /></label>
                  <div className="tool-actions"><button className="primary" type="button" disabled={!hfBucketRef.trim() || integrationBusy !== "" || !integrationStatus?.huggingface_configured} onClick={() => void runIntegrationAction("HF create bucket", "/v1/integrations/huggingface/buckets/create", { bucket_ref: hfBucketRef.trim() })}>Create private bucket</button><button className="ghost" type="button" disabled={!hfBucketRef.trim() || integrationBusy !== "" || !integrationStatus?.huggingface_configured} onClick={() => void runIntegrationAction("HF list bucket", "/v1/integrations/huggingface/buckets/list", { bucket_ref: hfBucketRef.trim(), recursive: true })}>List files</button></div>
                  <label>Project-relative local path<input value={hfLocalPath} onChange={(event) => setHfLocalPath(event.target.value)} placeholder="artifacts/model" /></label><label>Bucket URI<input value={hfBucketUri} onChange={(event) => setHfBucketUri(event.target.value)} placeholder="hf://buckets/user/bucket/path" /></label>
                  <label>Direction<select value={hfDirection} onChange={(event) => setHfDirection(event.target.value as "upload" | "download")}><option value="upload">Upload to bucket</option><option value="download">Download to project</option></select></label>
                  <label className="switch-control"><input type="checkbox" checked={hfDryRun} onChange={(event) => setHfDryRun(event.target.checked)} /><span>Dry run (recommended)</span></label>
                  <button className="primary" type="button" disabled={!projectSlug || !hfLocalPath.trim() || !hfBucketUri.trim() || integrationBusy !== "" || !integrationStatus?.huggingface_configured} onClick={() => void runIntegrationAction("HF sync", "/v1/integrations/huggingface/buckets/sync", { project_slug: projectSlug, local_path: hfLocalPath.trim(), bucket_uri: hfBucketUri.trim(), direction: hfDirection, dry_run: hfDryRun })}>{integrationBusy === "HF sync" ? "Syncing?" : hfDryRun ? "Preview sync" : "Run sync"}</button>
                </article>
              </div>
              {integrationBusy && <p className="muted small-text">Running {integrationBusy}?</p>}
              {integrationOutput && <details open className="integration-output"><summary>Integration result</summary><pre>{integrationOutput}</pre></details>}
            </section>
          </section>

          <section className={"panel conversation-panel " + (activePage === "chat" ? "" : "page-hidden")}>
            <div className="panel-title">
              <div><span className="live-indicator"></span><strong>Conversation</strong></div>
              <span className={"chat-live-status " + (activeSessionRuns.includes(selectedSessionId) ? "working" : "ready")}><i></i>{activeSessionRuns.includes(selectedSessionId) ? "Agent working · tools and response streaming" : "Ready · text and voice"}</span>
            </div>
            <div className="transcript" aria-live="polite">
              {transcript.length === 0 && <div className="empty-state">Start a live voice session or send a message. The assistant can delegate work to Hermes without exposing service keys to the browser.</div>}
              {transcript.map((item, index) => <TranscriptMessage key={index} item={item} />)}
              <div ref={transcriptEndRef} />
            </div>
            <form className="composer" onSubmit={sendChat}>
              <textarea value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} placeholder="Message M_P_A… (Enter to send, Shift+Enter for a new line)" rows={3} />
              <div className="composer-footer">
                <div className="composer-routing"><label htmlFor="composer-mode">Mode</label><select id="composer-mode" value={selectedMode} onChange={(event) => setSelectedMode(event.target.value as AgentModeName)}><option value="chat">Chat</option><option value="plan_execute">Plan &amp; Execute</option></select><span className="composer-agent-name">{agentConfig?.modes[selectedMode]?.agent_name || "Choose agent in Settings"}</span></div>
                <span className="composer-context">{activeSessionRuns.includes(selectedSessionId) ? "Agent is working in this chat…" : projectSlug ? "Working in " + (projects.find((project) => project.slug === projectSlug)?.name || projectSlug) : "General assistant"}</span>
                {activeSessionRuns.includes(selectedSessionId) && runId && <button className="ghost danger" type="button" onClick={() => void stopRun()}>Stop run</button>}
                <button className="primary" type="submit" disabled={busy || activeSessionRuns.includes(selectedSessionId) || !input.trim()}>{busy || activeSessionRuns.includes(selectedSessionId) ? "Thinking…" : "Send ↑"}</button>
              </div>
            </form>
          </section>

          <section className={"panel task-panel " + (activePage === "activity" ? "" : "page-hidden")}>
            <div className="panel-title">
              <div><strong>Live execution</strong><span className="muted small-text">Run events</span></div>
              <div className="task-actions">
                {runId && <code>{runId}</code>}
                {runId && <button className="ghost danger" onClick={stopRun}>Stop run</button>}
              </div>
            </div>
            <div className="task-history">
              <div className="history-heading"><strong>Recent Hermes runs</strong><span className="muted small-text">{runHistory.length} saved locally</span></div>
              {runHistory.map((item) => (
                <button type="button" className={"history-item " + (item.run_id === runId ? "selected" : "")} key={item.run_id} onClick={async () => {
                  setRunId(item.run_id);
                  setRunEvents([]);
                  setActivePage("activity");
                  try {
                    const response = await fetch(apiUrl("/v1/hermes/runs/") + encodeURIComponent(item.run_id), { credentials: "same-origin" });
                    if (!response.ok) throw new Error(await responseError(response));
                    const run = await response.json();
                    setRunStatus(String(run.status || "unknown"));
                    if (run.output) addTranscript("assistant", String(run.output));
                    void streamRunEvents(item.run_id, selectedSessionId, projectSlug);
                  } catch (err) { setError(err instanceof Error ? err.message : "Unable to restore Hermes run."); }
                }}>
                  <span><strong>{item.project_slug || "Global chat"}</strong><small>{item.run_id}</small></span><em>{item.status}</em>
                </button>
              ))}
              {runHistory.length === 0 && <p className="empty-state compact">New runs appear here and remain in this browser.</p>}
            </div>            <div className="task-status">
              <span className={"status-pill " + runStatus}>{runStatus.replaceAll("_", " ")}</span>
              <span className="muted">{runEvents.length} events received</span>
            </div>
            <div className="subagent-board">
              <div className="history-heading"><strong>Subagents & child tasks</strong><span className="muted small-text">{subagentTasks.filter((item) => item.run_id === runId).length} tracked</span></div>
              {subagentTasks.filter((item) => item.run_id === runId).length === 0
                ? <p className="empty-state compact">Delegated child tasks appear here when the Supervisor spawns them.</p>
                : subagentTasks.filter((item) => item.run_id === runId).map((child) => (
                  <article className="subagent-row" key={child.id}>
                    <div className="subagent-row-head">
                      <strong>{child.name}</strong>
                      <span className={"status-pill " + child.status}>{child.status}</span>
                    </div>
                    {child.prompt && <p>{child.prompt}</p>}
                    {child.summary && <small>{child.summary}</small>}
                    <code>{child.id}</code>
                  </article>
                ))}
            </div>
            <div className="event-list">
              {runEvents.length === 0 && <p className="empty-state compact">No active run. Progress, tool activity, and final results will appear here.</p>}
              {runEvents.slice().reverse().map((item, index) => (
                <article className="event-row" key={index}>
                  <time>{item.time}</time>
                  <strong>{item.event}</strong>
                  <pre>{item.data}</pre>
                </article>
              ))}
            </div>
          </section>

          <section className={"panel task-panel " + (activePage === "runs" ? "" : "page-hidden")}>
            <div className="panel-title">
              <div><strong>Durable coding task</strong><span className="muted small-text">DBOS + OpenHands</span></div>
              <div className="task-actions">
                {taskId && <code>{taskId}</code>}
                {taskId && <button className="ghost danger" disabled={["completed", "failed", "cancelled", "dispatch_failed"].includes(taskStatus)} onClick={() => void cancelTask()}>Cancel task</button>}
              </div>
            </div>
            <div className="task-history">
              <div className="history-heading"><strong>Recent coding tasks</strong><span className="muted small-text">{codingTasks.length} saved</span></div>
              {codingTasks.map((task) => (
                <button type="button" className={"history-item " + (task.id === taskId ? "selected" : "")} key={task.id} onClick={() => void selectCodingTask(task.id)}>
                  <span><strong>{task.project_slug}</strong><small>{task.prompt}</small></span><em>{task.status.replaceAll("_", " ")}</em>
                </button>
              ))}
              {codingTasks.length === 0 && <p className="empty-state compact">No coding tasks yet.</p>}
            </div>            <div className="task-status">
              <span className={"status-pill " + taskStatus}>{taskStatus.replaceAll("_", " ")}</span>
              <span className="muted">{taskEvents.length} events received</span>
            </div>
            {pullRequestUrl && <p className="pr-link"><a href={pullRequestUrl} target="_blank" rel="noreferrer">Open generated GitHub pull request ?</a></p>}
            <div className="subagent-board">
              <div className="history-heading"><strong>Subagents & child tasks</strong><span className="muted small-text">{subagentTasks.filter((item) => item.run_id === runId).length} tracked</span></div>
              {subagentTasks.filter((item) => item.run_id === runId).length === 0
                ? <p className="empty-state compact">Delegated child tasks appear here when the Supervisor spawns them.</p>
                : subagentTasks.filter((item) => item.run_id === runId).map((child) => (
                  <article className="subagent-row" key={child.id}>
                    <div className="subagent-row-head">
                      <strong>{child.name}</strong>
                      <span className={"status-pill " + child.status}>{child.status}</span>
                    </div>
                    {child.prompt && <p>{child.prompt}</p>}
                    {child.summary && <small>{child.summary}</small>}
                    <code>{child.id}</code>
                  </article>
                ))}
            </div>
            <div className="event-list">
              {taskEvents.length === 0 && <p className="empty-state compact">No durable coding task yet. Ask the live assistant to modify a registered project.</p>}
              {taskEvents.slice().reverse().map((item, index) => (
                <article className="event-row" key={index}>
                  <time>{item.time}</time>
                  <strong>{item.event}</strong>
                  <pre>{item.data}</pre>
                </article>
              ))}
            </div>
          </section>
          <section className={"panel task-panel " + (activePage === "runs" ? "" : "page-hidden")}>
            <div className="panel-title">
              <div><strong>Task board</strong><span className="muted small-text">Recent durable tasks</span></div>
              <button className="ghost" onClick={() => void refreshTaskBoard()}>Refresh</button>
            </div>
            <div className="task-board">
              {taskBoard.length === 0 && <p className="empty-state compact">No durable tasks yet.</p>}
              {taskBoard.map((row) => (
                <button className={"board-row" + (row.id === taskId ? " focused" : "")} key={row.id} onClick={() => void focusTask(row)}>
                  <span className={"status-pill " + row.status}>{row.status.replaceAll("_", " ")}</span>
                  <span className="board-project">{row.project_slug}</span>
                  <code>{row.id.slice(0, 8)}</code>
                  <time>{new Date(row.created_at).toLocaleString()}</time>
                </button>
              ))}
            </div>
          </section>

          <section className={"panel task-panel " + (activePage === "runs" ? "" : "page-hidden")}>
            <div className="panel-title"><div><strong>Code changes & result</strong><span className="muted small-text">{selectedTask ? selectedTask.id : "Select a task"}</span></div>{artifactLoading && <span className="muted small-text">Loading…</span>}</div>
            {taskArtifact ? (
              <>
                <p className="muted small-text">{taskArtifact.changed_files ?? taskArtifact.git_changes?.length ?? 0} changed files · base {taskArtifact.base_commit ?? "unknown"}</p>
                <div className="changed-files">{(taskArtifact.git_changes ?? []).map((file, index) => <span key={index}><code>{file.status ?? "M"}</code> {file.path ?? "unknown file"}</span>)}</div>
                {taskArtifact.final_response && <div className="agent-summary"><strong>OpenHands summary</strong><p>{taskArtifact.final_response}</p></div>}
                <details><summary>Raw diff / artifact payload</summary><pre>{typeof taskArtifact.git_diff === "string" ? taskArtifact.git_diff : JSON.stringify(taskArtifact.git_diff ?? taskArtifact, null, 2)}</pre></details>
              </>
            ) : <p className="empty-state compact">Select a completed task to load its saved artifact and Git diff.</p>}
          </section>          <section className={"panel task-panel " + (activePage === "review" ? "" : "page-hidden")}>
            <div className="panel-title"><div><strong>Review & fix</strong><span className="muted small-text">Send a correction to the coding worker</span></div></div>
            <p className="muted review-help">Describe what is wrong, which behavior to preserve, and what evidence you expect. The correction starts a new durable OpenHands coding task for the selected project. It preserves the previous task and creates a separate reviewable result.</p>
            <form className="composer" onSubmit={sendCorrection}>
              <textarea value={correctionText} onChange={(e) => setCorrectionText(e.target.value)} rows={5} placeholder="Example: Fix the failed login flow. Keep CSRF protection, add a regression test, and show the test output." />
              <div className="composer-footer"><span className="muted small-text">Project: {projectSlug || "select one in Chat first"}</span><button className="primary" type="submit" disabled={busy || !correctionText.trim()}>{busy ? "Submitting…" : "Send correction to OpenHands"}</button></div>
            </form>
            {taskId && <p className="muted small-text">Current coding task: <code>{taskId}</code> — {taskStatus}</p>}
            {pullRequestUrl && <p className="pr-link"><a href={pullRequestUrl} target="_blank" rel="noreferrer">Open current pull request</a></p>}
          </section>


            <section className={"panel task-panel plans-panel " + (activePage === "plans" ? "" : "page-hidden")}>
            <div className="panel-title"><div><strong>Project plans & to-do</strong><span className="muted small-text">Continuous plan → execution → independent review</span></div><button className="ghost" onClick={() => void loadProjectPlans(projectSlug)} disabled={!projectSlug || plansLoading}>{plansLoading ? "Refreshing…" : "Refresh plans"}</button></div>
            <p className="muted review-help">Ask Hermes to research and create a project-scoped plan. Continuous mode starts routine execution without milestone approval. You can track the checklist, live events, code review and tests here. Merge and production deployment always remain explicit decisions.</p>
            {!projectSlug && <p className="empty-state">Select a project in Chat to view its plans.</p>}
            {projectSlug && projectPlans.length === 0 && <p className="empty-state">No saved plans for {projectSlug}. Ask Hermes to research your request and create a project plan.</p>}
            {projectPlans.map((plan) => <article className="plan-card" key={plan.id}>
              <div className="plan-card-head"><div><strong>{plan.title}</strong><small>{plan.project_slug} · {plan.id}</small></div><span className={"status-pill " + plan.status}>{plan.status.replaceAll("_", " ")}</span></div>
              {plan.summary && <p className="plan-summary">{plan.summary}</p>}
              {plan.research_summary && <details className="plan-research"><summary>Research notes & evidence</summary><p>{plan.research_summary}</p>{plan.references.map((ref, index) => <p key={index}><a href={String(ref.url ?? "#")} target="_blank" rel="noreferrer">{String(ref.title ?? ref.url ?? "Source")}</a></p>)}</details>}
              <ol className="plan-items">{plan.items.map((item) => <li key={item.id}><span className={"plan-check " + item.status}>{item.status === "done" ? "✓" : item.status === "blocked" ? "!" : "•"}</span><div><strong>{item.title}</strong><small>{item.description || item.priority || ""}</small>{item.acceptance_criteria?.length ? <ul>{item.acceptance_criteria.map((criterion, index) => <li key={index}>{criterion}</li>)}</ul> : null}</div><select className="plan-item-status" value={item.status} onChange={(event) => void updatePlanItem(plan.id, item.id, event.target.value)} aria-label={"Status for " + item.title}><option value="todo">To do</option><option value="in_progress">In progress</option><option value="done">Done</option><option value="blocked">Blocked</option></select></li>)}</ol>
              {plan.execution_task_id && <p className="muted small-text">Execution task: <code>{plan.execution_task_id}</code></p>}
              <div className="plan-actions">{plan.status === "draft" && <button className="primary" onClick={() => void executePlan(plan.id)}>Run plan</button>}{plan.status === "approved" && <button className="primary" onClick={() => void executePlan(plan.id)}>Execute plan</button>}{plan.status === "executing" && <button className="ghost" onClick={() => setActivePage("runs")}>View execution</button>}</div>
            </article>)}
          </section>
          <section className={"panel task-panel " + (activePage === "reasoning" ? "" : "page-hidden")}>
            <div className="panel-title"><div><strong>Plan & decisions</strong><span className="muted small-text">Auditable execution record</span></div></div>
            <p className="muted review-help">This page shows the agent's declared plan, tool activity, outputs, errors, and verification events when the runtime emits them. It does not expose private internal chain-of-thought.</p>
            <div className="subagent-board">
              <div className="history-heading"><strong>Subagents & child tasks</strong><span className="muted small-text">{subagentTasks.filter((item) => item.run_id === runId).length} tracked</span></div>
              {subagentTasks.filter((item) => item.run_id === runId).length === 0
                ? <p className="empty-state compact">Delegated child tasks appear here when the Supervisor spawns them.</p>
                : subagentTasks.filter((item) => item.run_id === runId).map((child) => (
                  <article className="subagent-row" key={child.id}>
                    <div className="subagent-row-head">
                      <strong>{child.name}</strong>
                      <span className={"status-pill " + child.status}>{child.status}</span>
                    </div>
                    {child.prompt && <p>{child.prompt}</p>}
                    {child.summary && <small>{child.summary}</small>}
                    <code>{child.id}</code>
                  </article>
                ))}
            </div>
            <div className="event-list">
              {[...runEvents, ...taskEvents].map((item, index) => (
                <article className="event-row" key={index}><time>{item.time}</time><strong>{item.event}</strong><pre>{item.data}</pre></article>
              ))}
              {runEvents.length + taskEvents.length === 0 && <p className="empty-state">No execution trace yet. Start a chat or coding task to populate this audit view.</p>}
            </div>
          </section>
        </div>

        <aside className={"side-column " + (activePage === "chat" ? "page-hidden" : "")}>
          <section className="panel side-card">
            <p className="eyebrow">CONNECTED RUNTIME</p>
            <h2>Hermes Agent</h2>
            <p className="muted">Primary assistant for reasoning, memory, skills, and messaging channels.</p>
            <div className="capability-list"><span>Telegram · token needed</span><span>MCP tools</span><span>Persistent memory</span><span>API run streaming</span></div>
          </section>
          <section className="panel side-card">
            <p className="eyebrow">LIVE SESSION</p>
            <h2>{voiceStatus}</h2>
            <p className="muted">Voice uses ElevenLabs WebRTC with a short-lived server-minted token. Permanent provider credentials remain on the server.</p>
            {elevenLabsActive && (
              <ElevenLabsVoice
                csrf={csrf}
                apiUrl={apiUrl}
                onStatusChange={setVoiceStatus}
                onError={setError}
                onStop={() => {
                  setElevenLabsActive(false);
                  setVoiceStatus("off");
                }}
                onTranscript={(role, text) => addTranscript(role, text)}
              />
            )}
          </section>
          <section className="panel side-card">
            <p className="eyebrow">EXECUTION POLICY</p>
            <h2>Continuous within project scope</h2>
            <ul className="policy-list">
              <li>Project-scoped context</li>
              <li>Isolated coding workspaces</li>
              <li>Visible task progress</li>
              <li>Owner approval for merge, production deploy and destructive changes</li>
            </ul>
          </section>
        </aside>
      </section>
      {error && <div className="toast error-toast">{error}<button onClick={() => setError("")}>×</button></div>}
    </main>
  );
}
