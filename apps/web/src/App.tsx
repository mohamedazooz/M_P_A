import { memo, useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import ArchitectureMap from "./ArchitectureMap";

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
type ProjectOption = { slug: string; name: string };
type TaskRow = { id: string; project_slug: string; status: string; created_at: string };
type ProjectPlan = { id: string; project_slug: string; title: string; summary: string; research_summary: string; references: Array<Record<string, unknown>>; items: Array<{ id: string; title: string; description?: string; priority?: string; status: string; acceptance_criteria?: string[] }>; status: string; execution_task_id?: string | null; created_at?: string | null };
type CodingTask = { id: string; project_slug: string; prompt: string; status: string; created_at: string; result?: Record<string, unknown> | null; error?: Record<string, unknown> | null };
type TaskArtifact = { task_id: string; project_slug?: string; final_response?: string; git_diff?: Record<string, unknown> | string; git_changes?: Array<{ path?: string; status?: string }>; changed_files?: number; base_commit?: string };
type HermesRunHistory = { run_id: string; status: string; created_at: string; project_slug: string };
type ChatSession = { id: string; title: string; project_slug: string; updated_at: string; transcript: TranscriptItem[]; run_history: HermesRunHistory[] };
type SystemStatus = {
  overall: string;
  checked_at: string;
  services: Record<string, string>;
  inference: { provider: string; model?: string; ready: boolean };
  github: { app_ready: boolean };
  realtime: { ready: boolean; model: string };
  worker: { concurrency: number };
};

async function responseError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    return body.detail || body.error || response.statusText;
  } catch {
    return response.statusText || "Request failed";
  }
}

function waitForIceGatheringComplete(pc: RTCPeerConnection): Promise<void> {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const onChange = () => {
      if (pc.iceGatheringState === "complete") {
        pc.removeEventListener("icegatheringstatechange", onChange);
        resolve();
      }
    };
    pc.addEventListener("icegatheringstatechange", onChange);
  });
}

export default function App() {
  const [authState, setAuthState] = useState<"checking" | "anonymous" | "authenticated">("checking");
  const [activePage, setActivePage] = useState<"chat" | "runs" | "activity" | "review" | "plans" | "reasoning" | "system">("chat");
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
  const [transcript, setTranscript] = useState<TranscriptItem[]>([]);
  const [taskBoard, setTaskBoard] = useState<TaskRow[]>([]);
  const [voiceStatus, setVoiceStatus] = useState("off");
  const [busy, setBusy] = useState(false);
  const [activeSessionRuns, setActiveSessionRuns] = useState<string[]>([]);
  const [error, setError] = useState("");

  const peerRef = useRef<RTCPeerConnection | null>(null);
  const channelRef = useRef<RTCDataChannel | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const handledCallsRef = useRef<Set<string>>(new Set());
  const assistantDraftsRef = useRef<Map<string, string>>(new Map());
  const handledRunCompletionRef = useRef<Set<string>>(new Set());
  const restoredRunsRef = useRef<Set<string>>(new Set());
  const eventAbortRef = useRef<Map<string, AbortController>>(new Map());
  const selectedSessionRef = useRef(selectedSessionId);
  selectedSessionRef.current = selectedSessionId;
  const taskAbortRef = useRef<AbortController | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  const loadProjectPlans = useCallback(async (slug: string) => {
    if (!slug) { setProjectPlans([]); return; }
    setPlansLoading(true);
    try {
      const response = await fetch("/v1/projects/" + encodeURIComponent(slug) + "/plans", { credentials: "same-origin" });
      if (!response.ok) throw new Error(await responseError(response));
      setProjectPlans(await response.json() as ProjectPlan[]);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to load project plans."); }
    finally { setPlansLoading(false); }
  }, []);

  useEffect(() => { transcriptEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [transcript]);

  const addTranscript = useCallback((role: TranscriptItem["role"], text: string) => {
    if (!text.trim()) return;
    setTranscript((items) => [...items.slice(-99), { role, text }]);
  }, []);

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

  const approvePlan = useCallback(async (planId: string) => {
    try {
      const response = await fetch("/v1/plans/" + encodeURIComponent(planId) + "/approve", { method: "POST", credentials: "same-origin", headers: { "X-CSRF-Token": csrf } });
      if (!response.ok) throw new Error(await responseError(response));
      const updated = await response.json() as ProjectPlan;
      setProjectPlans((items) => items.map((item) => item.id === updated.id ? updated : item));
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to approve plan."); }
  }, [csrf]);

  const updatePlanItem = useCallback(async (planId: string, itemId: string, status: string) => {
    try {
      const response = await fetch("/v1/plans/" + encodeURIComponent(planId) + "/items/" + encodeURIComponent(itemId), {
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
      const response = await fetch("/v1/plans/" + encodeURIComponent(planId) + "/execute", { method: "POST", credentials: "same-origin", headers: { "X-CSRF-Token": csrf } });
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
      const response = await fetch("/v1/hermes/runs/" + encodeURIComponent(id) + "/events", {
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
  }, [addSessionTranscript, loadProjectPlans]);

  const streamTaskEvents = useCallback(async (id: string, afterId = 0) => {
    taskAbortRef.current?.abort();
    const controller = new AbortController();
    taskAbortRef.current = controller;
    setTaskStatus("streaming");
    try {
      const response = await fetch("/v1/tasks/" + encodeURIComponent(id) + "/events?after_id=" + afterId, {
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
                void fetch("/v1/tasks/" + encodeURIComponent(id) + "/artifact", { credentials: "same-origin" })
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
        fetch("/v1/tasks/" + encodeURIComponent(id), { credentials: "same-origin" }),
        fetch("/v1/tasks/" + encodeURIComponent(id) + "/events/recent?after_id=0&limit=100", { credentials: "same-origin" }),
        fetch("/v1/tasks/" + encodeURIComponent(id) + "/artifact", { credentials: "same-origin" }),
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
    const response = await fetch("/v1/hermes/runs", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrf,
        "Idempotency-Key": crypto.randomUUID(),
      },
      body: JSON.stringify({
        input: requestText,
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
  }, [csrf, projectSlug, selectedSessionId, streamRunEvents]);

  const sendToolOutput = useCallback((callId: string, output: unknown) => {
    const channel = channelRef.current;
    if (!channel || channel.readyState !== "open") return;
    channel.send(JSON.stringify({
      type: "conversation.item.create",
      item: {
        type: "function_call_output",
        call_id: callId,
        output: JSON.stringify(output),
      },
    }));
    channel.send(JSON.stringify({ type: "response.create" }));
  }, []);

  const executeVoiceTool = useCallback(async (name: string, callId: string, rawArguments: string) => {
    if (handledCallsRef.current.has(callId)) return;
    handledCallsRef.current.add(callId);
    let args: Record<string, unknown>;
    try {
      args = JSON.parse(rawArguments || "{}");
    } catch {
      sendToolOutput(callId, { error: "Tool arguments were not valid JSON." });
      return;
    }

    try {
      if (name === "delegate_to_hermes") {
        const requestText = typeof args.input === "string" ? args.input : "";
        if (!requestText.trim()) throw new Error("The delegated request was empty.");
        const id = await startHermesRun(requestText);
        sendToolOutput(callId, { status: "accepted", run_id: id, message: "Hermes accepted the request. Progress is streaming in the task panel." });
        addTranscript("system", "Task accepted by Hermes: " + id);
        return;
      }

      if (name === "list_projects") {
        const response = await fetch("/v1/projects", { credentials: "same-origin" });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, await response.json());
        return;
      }

      if (name === "search_project_memory") {
        const slug = typeof args.project_slug === "string" ? args.project_slug : projectSlug.trim();
        if (!slug) throw new Error("Choose a project before searching project memory.");
        const query = typeof args.query === "string" ? args.query.trim() : "";
        const limit = typeof args.limit === "number" ? Math.max(1, Math.min(100, Math.floor(args.limit))) : 20;
        const url = "/v1/projects/" + encodeURIComponent(slug) + "/memory?limit=" + limit +
          (query ? "&query=" + encodeURIComponent(query) : "");
        const response = await fetch(url, { credentials: "same-origin" });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, { project_slug: slug, memories: await response.json() });
        return;
      }

      if (name === "save_project_memory") {
        const slug = typeof args.project_slug === "string" ? args.project_slug : projectSlug.trim();
        if (!slug) throw new Error("Choose a project before saving project memory.");
        const response = await fetch("/v1/projects/" + encodeURIComponent(slug) + "/memory", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({
            title: args.title,
            content: args.content,
            memory_type: args.memory_type || "note",
            tags: Array.isArray(args.tags) ? args.tags : [],
            ...(typeof args.source === "string" ? { source: args.source } : {}),
            ...(typeof args.confidence === "number" ? { confidence: args.confidence } : {}),
          }),
        });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, await response.json());
        return;
      }

      if (name === "start_coding_task") {
        const slug = typeof args.project_slug === "string" ? args.project_slug : projectSlug.trim();
        const promptText = typeof args.prompt === "string" ? args.prompt : "";
        if (!slug) throw new Error("Choose a registered project before starting a coding task.");
        if (!promptText.trim()) throw new Error("The coding task prompt was empty.");
        const baseCommit = typeof args.base_commit === "string" ? args.base_commit : "";
        const response = await fetch("/v1/tasks", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
            "Idempotency-Key": callId,
          },
          body: JSON.stringify({
            project_slug: slug,
            prompt: promptText,
            task_type: "coding",
            ...(baseCommit ? { base_commit: baseCommit } : {}),
          }),
        });
        if (!response.ok) throw new Error(await responseError(response));
        const result = await response.json();
        setTaskId(result.id);
        setSelectedTask(result as CodingTask);
        setCodingTasks((items) => [result as CodingTask, ...items.filter((item) => item.id !== result.id)].slice(0, 30));
        setTaskArtifact(null);
        setTaskStatus(result.status);
        setTaskEvents([]);
        void streamTaskEvents(result.id);
        sendToolOutput(callId, {
          task_id: result.id,
          project_slug: slug,
          status: result.status,
          workflow_id: result.workflow_id,
          message: "The durable coding task was submitted. Its status and progress are visible in the task panel.",
        });
        addTranscript("system", "Coding task submitted for " + slug + ": " + result.id + " (" + result.status + ")");
        return;
      }

      if (name === "get_coding_task") {
        const id = typeof args.task_id === "string" ? args.task_id : taskId;
        if (!id) throw new Error("No coding task ID is available.");
        const response = await fetch("/v1/tasks/" + encodeURIComponent(id), { credentials: "same-origin" });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, await response.json());
        return;
      }

      if (name === "cancel_coding_task") {
        const id = typeof args.task_id === "string" ? args.task_id : taskId;
        if (!id) throw new Error("No coding task ID is available.");
        const response = await fetch("/v1/tasks/" + encodeURIComponent(id) + "/cancel", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRF-Token": csrf },
        });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, await response.json());
        return;
      }

      if (name === "get_hermes_run") {
        const id = typeof args.run_id === "string" ? args.run_id : runId;
        if (!id) throw new Error("No run ID is available.");
        const response = await fetch("/v1/hermes/runs/" + encodeURIComponent(id), { credentials: "same-origin" });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, await response.json());
        return;
      }

      if (name === "stop_hermes_run") {
        const id = typeof args.run_id === "string" ? args.run_id : runId;
        if (!id) throw new Error("No active run ID is available.");
        const response = await fetch("/v1/hermes/runs/" + encodeURIComponent(id) + "/stop", {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRF-Token": csrf },
        });
        if (!response.ok) throw new Error(await responseError(response));
        sendToolOutput(callId, await response.json());
        return;
      }

      sendToolOutput(callId, { error: "Unsupported tool: " + name });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Tool execution failed.";
      sendToolOutput(callId, { error: message });
      addTranscript("system", "Voice tool error: " + message);
    }
  }, [addTranscript, csrf, projectSlug, runId, sendToolOutput, startHermesRun, streamTaskEvents, taskId]);

  const handleRealtimeEvent = useCallback((event: Record<string, any>) => {
    if (event.type === "conversation.item.input_audio_transcription.completed" && event.transcript) {
      addTranscript("user", String(event.transcript));
    }
    if ((event.type === "response.audio_transcript.done" || event.type === "response.output_audio_transcript.done") && event.transcript) {
      addTranscript("assistant", String(event.transcript));
    }
    if (event.type === "response.function_call_arguments.done") {
      void executeVoiceTool(String(event.name || ""), String(event.call_id || ""), String(event.arguments || "{}"));
    }
    if (event.type === "response.output_item.done" && event.item?.type === "function_call") {
      void executeVoiceTool(
        String(event.item.name || ""),
        String(event.item.call_id || ""),
        String(event.item.arguments || "{}"),
      );
    }
    if (event.type === "error") {
      addTranscript("system", "Realtime error: " + String(event.error?.message || "Unknown error"));
    }
  }, [addTranscript, executeVoiceTool]);

  const login = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    try {
      const response = await fetch("/v1/auth/login", {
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
      await fetch("/v1/auth/logout", {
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
      const response = await fetch("/v1/tasks/" + encodeURIComponent(taskId) + "/cancel", {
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
      const response = await fetch("/v1/tasks?limit=30", { credentials: "same-origin" });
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
        "/v1/tasks/" + encodeURIComponent(row.id) + "/events/recent?after_id=0&limit=100",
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
      const response = await fetch("/v1/tasks", {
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
      const response = await fetch("/v1/hermes/runs/" + encodeURIComponent(runId) + "/stop", {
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
    channelRef.current?.close();
    channelRef.current = null;
    peerRef.current?.close();
    peerRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (audioRef.current) audioRef.current.srcObject = null;
    setVoiceStatus("off");
  }, []);

  const startVoice = async () => {
    setError("");
    try {
      setVoiceStatus("authorizing");
      const secretResponse = await fetch("/v1/realtime/client-secret", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRF-Token": csrf,
          ...(projectSlug.trim() ? { "X-MPA-Project-Slug": projectSlug.trim() } : {}),
        },
      });
      if (!secretResponse.ok) throw new Error(await responseError(secretResponse));
      const secret = await secretResponse.json();

      const pc = new RTCPeerConnection();
      peerRef.current = pc;
      pc.ontrack = (event) => {
        if (audioRef.current) {
          audioRef.current.srcObject = event.streams[0];
          void audioRef.current.play().catch(() => undefined);
        }
      };
      pc.onconnectionstatechange = () => {
        setVoiceStatus(pc.connectionState);
        if (pc.connectionState === "failed" || pc.connectionState === "closed") stopVoice();
      };

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      stream.getAudioTracks().forEach((track) => pc.addTrack(track, stream));

      const channel = pc.createDataChannel("oai-events");
      channelRef.current = channel;
      channel.onopen = () => setVoiceStatus("connected");
      channel.onmessage = (message) => {
        try {
          handleRealtimeEvent(JSON.parse(message.data));
        } catch {
          addTranscript("system", "Received an unreadable realtime event.");
        }
      };

      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await waitForIceGatheringComplete(pc);

      const answerResponse = await fetch("https://api.openai.com/v1/realtime/calls", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + secret.client_secret,
          "Content-Type": "application/sdp",
        },
        body: pc.localDescription?.sdp || offer.sdp,
      });
      if (!answerResponse.ok) throw new Error("Realtime connection failed: " + (await answerResponse.text()).slice(0, 300));
      const answerSdp = await answerResponse.text();
      await pc.setRemoteDescription({ type: "answer", sdp: answerSdp });
      setVoiceStatus("connecting");
    } catch (err) {
      stopVoice();
      setError(err instanceof Error ? err.message : "Unable to start live voice.");
    }
  };

  useEffect(() => {
    let cancelled = false;
    fetch("/v1/auth/me", { credentials: "same-origin" })
      .then(async (response) => response.ok ? response.json() : null)
      .then((result) => {
        if (cancelled) return;
        if (result?.user_id === "owner") {
          setCsrf(result.csrf_token || "");
          setAuthState("authenticated");
        } else {
          setAuthState("anonymous");
        }
      })
      .catch(() => setAuthState("anonymous"));
    return () => {
      cancelled = true;
      eventAbortRef.current.forEach((controller) => controller.abort());
      eventAbortRef.current.clear();
      taskAbortRef.current?.abort();
      stopVoice();
    };
  }, [stopVoice]);

  const createSession = useCallback((slug = projectSlug) => {
    const session: ChatSession = { id: crypto.randomUUID(), title: "New chat", project_slug: slug, updated_at: new Date().toISOString(), transcript: [], run_history: [] };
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
  }, [projectSlug]);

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
  }, []);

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
            const response = await fetch("/v1/hermes/runs/" + encodeURIComponent(savedRun.run_id), { credentials: "same-origin" });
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
        const response = await fetch("/v1/system/status", {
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
          fetch("/v1/projects", { credentials: "same-origin" }),
          fetch("/v1/tasks?limit=30", { credentials: "same-origin" }),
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
            "/v1/tasks/" + encodeURIComponent(active.id) + "/events/recent?after_id=0&limit=100",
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
          <button className="primary top-new-chat" onClick={() => createSession(projectSlug)}>+ New chat</button>
          <button className="ghost" onClick={logout}>Sign out</button>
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
          <div className="sidebar-tools"><span>WORKSPACE</span><div>{[["chat","Chat"],["runs","Coding tasks"],["activity","Activity"],["plans","Plans & To-do"],["review","Review & fix"],["reasoning","Decisions"],["system","System map"]].map(([key,label]) => <button key={key} className={activePage === key ? "active" : ""} onClick={() => setActivePage(key as typeof activePage)}>{label}</button>)}</div></div>
        </aside>
        <div className="main-column chat-main">
          <div className="section-heading chat-heading">
            <div>
              <p className="eyebrow">M_P_A PERSONAL AGENT</p>
              <h1>{sessions.find((session) => session.id === selectedSessionId)?.title || "How can I help?"}</h1>
              <p className="muted">Ask naturally. I can research, plan, use project tools, and carry out approved work.</p>
            </div>
            <div className="live-control">
              {voiceStatus === "off" || voiceStatus === "failed" || voiceStatus === "closed"
                ? <button className="voice-button" onClick={startVoice}>Start live voice</button>
                : <button className="voice-button stop" onClick={stopVoice}>End voice</button>}
              <span className="hint">Microphone access required</span>
            </div>
          </div>

          <div className={activePage === "system" ? "" : "page-hidden"}><ArchitectureMap status={systemStatus} /></div>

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
                <span className="composer-context">{activeSessionRuns.includes(selectedSessionId) ? "Agent is working in this chat…" : projectSlug ? "Working in " + (projects.find((project) => project.slug === projectSlug)?.name || projectSlug) : "General assistant"}</span>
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
                    const response = await fetch("/v1/hermes/runs/" + encodeURIComponent(item.run_id), { credentials: "same-origin" });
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
                {taskId && <button className="ghost danger" onClick={cancelTask}>Cancel task</button>}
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
            <div className="panel-title"><div><strong>Project plans & to-do</strong><span className="muted small-text">Research → plan → approval → execution</span></div><button className="ghost" onClick={() => void loadProjectPlans(projectSlug)} disabled={!projectSlug || plansLoading}>{plansLoading ? "Refreshing…" : "Refresh plans"}</button></div>
            <p className="muted review-help">Ask Hermes in Chat to research a substantial request and save a structured draft plan. Review the checklist here, then approve and execute it. Execution runs as a durable OpenHands task; no merge or deploy is performed.</p>
            {!projectSlug && <p className="empty-state">Select a project in Chat to view its plans.</p>}
            {projectSlug && projectPlans.length === 0 && <p className="empty-state">No saved plans for {projectSlug}. Ask Hermes to research your request and create a project plan.</p>}
            {projectPlans.map((plan) => <article className="plan-card" key={plan.id}>
              <div className="plan-card-head"><div><strong>{plan.title}</strong><small>{plan.project_slug} · {plan.id}</small></div><span className={"status-pill " + plan.status}>{plan.status.replaceAll("_", " ")}</span></div>
              {plan.summary && <p className="plan-summary">{plan.summary}</p>}
              {plan.research_summary && <details className="plan-research"><summary>Research notes & evidence</summary><p>{plan.research_summary}</p>{plan.references.map((ref, index) => <p key={index}><a href={String(ref.url ?? "#")} target="_blank" rel="noreferrer">{String(ref.title ?? ref.url ?? "Source")}</a></p>)}</details>}
              <ol className="plan-items">{plan.items.map((item) => <li key={item.id}><span className={"plan-check " + item.status}>{item.status === "done" ? "✓" : item.status === "blocked" ? "!" : "•"}</span><div><strong>{item.title}</strong><small>{item.description || item.priority || ""}</small>{item.acceptance_criteria?.length ? <ul>{item.acceptance_criteria.map((criterion, index) => <li key={index}>{criterion}</li>)}</ul> : null}</div><select className="plan-item-status" value={item.status} onChange={(event) => void updatePlanItem(plan.id, item.id, event.target.value)} aria-label={"Status for " + item.title}><option value="todo">To do</option><option value="in_progress">In progress</option><option value="done">Done</option><option value="blocked">Blocked</option></select></li>)}</ol>
              {plan.execution_task_id && <p className="muted small-text">Execution task: <code>{plan.execution_task_id}</code></p>}
              <div className="plan-actions">{plan.status === "draft" && <button className="ghost" onClick={() => void approvePlan(plan.id)}>Approve plan</button>}{plan.status === "approved" && <button className="primary" onClick={() => void executePlan(plan.id)}>Approve & execute</button>}{plan.status === "executing" && <button className="ghost" onClick={() => setActivePage("runs")}>View execution</button>}</div>
            </article>)}
          </section>
          <section className={"panel task-panel " + (activePage === "reasoning" ? "" : "page-hidden")}>
            <div className="panel-title"><div><strong>Plan & decisions</strong><span className="muted small-text">Auditable execution record</span></div></div>
            <p className="muted review-help">This page shows the agent's declared plan, tool activity, outputs, errors, and verification events when the runtime emits them. It does not expose private internal chain-of-thought.</p>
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
            <p className="muted">Voice uses WebRTC and a short-lived client secret. Permanent provider credentials remain on the server.</p>
            <audio ref={audioRef} autoPlay />
          </section>
          <section className="panel side-card">
            <p className="eyebrow">EXECUTION POLICY</p>
            <h2>Approval first</h2>
            <ul className="policy-list">
              <li>Project-scoped context</li>
              <li>Isolated coding workspaces</li>
              <li>Visible task progress</li>
              <li>Explicit approval for external writes</li>
            </ul>
          </section>
        </aside>
      </section>
      {error && <div className="toast error-toast">{error}<button onClick={() => setError("")}>×</button></div>}
    </main>
  );
}
