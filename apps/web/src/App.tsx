import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import ArchitectureMap from "./ArchitectureMap";

type TranscriptItem = { role: "user" | "assistant" | "system"; text: string };
type RunEvent = { event: string; data: string; time: string };
type ProjectOption = { slug: string; name: string };
type TaskRow = { id: string; project_slug: string; status: string; created_at: string };
type SessionRow = { id: string; title: string; archived: boolean; created_at: string; updated_at: string };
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
  const [password, setPassword] = useState("");
  const [csrf, setCsrf] = useState("");
  const [input, setInput] = useState("");
  const [projectSlug, setProjectSlug] = useState("");
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [runId, setRunId] = useState("");
  const [runStatus, setRunStatus] = useState("idle");
  const [runEvents, setRunEvents] = useState<RunEvent[]>([]);
  const [taskId, setTaskId] = useState("");
  const [taskStatus, setTaskStatus] = useState("idle");
  const [taskEvents, setTaskEvents] = useState<RunEvent[]>([]);
  const [pullRequestUrl, setPullRequestUrl] = useState("");
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [transcript, setTranscript] = useState<TranscriptItem[]>([]);
  const [taskBoard, setTaskBoard] = useState<TaskRow[]>([]);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [activeSessionId, setActiveSessionId] = useState("");
  const [voiceStatus, setVoiceStatus] = useState("off");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const peerRef = useRef<RTCPeerConnection | null>(null);
  const channelRef = useRef<RTCDataChannel | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const handledCallsRef = useRef<Set<string>>(new Set());
  const handledRunCompletionRef = useRef<Set<string>>(new Set());
  const eventAbortRef = useRef<AbortController | null>(null);
  const taskAbortRef = useRef<AbortController | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const addTranscript = useCallback((role: TranscriptItem["role"], text: string) => {
    if (!text.trim()) return;
    setTranscript((items) => [...items.slice(-99), { role, text }]);
  }, []);

  const streamRunEvents = useCallback(async (id: string) => {
    eventAbortRef.current?.abort();
    const controller = new AbortController();
    eventAbortRef.current = controller;
    setRunStatus("streaming");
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
        buffer += decoder.decode(part.value, { stream: true });
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const raw = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const eventName = raw.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim() || "message";
          const data = raw.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("\n");
          if (data) {
            setRunEvents((items) => [...items.slice(-199), { event: eventName, data, time: new Date().toLocaleTimeString() }]);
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
                setRunStatus(terminal);
                if (!handledRunCompletionRef.current.has(id)) {
                  handledRunCompletionRef.current.add(id);
                  const summary = String(parsed.summary || parsed.message || parsed.error || data).slice(0, 5000);
                  const notice = "Hermes run " + id + " " + terminal + ". " + summary;
                  addTranscript("system", notice);
                  const channel = channelRef.current;
                  if (channel && channel.readyState === "open") {
                    channel.send(JSON.stringify({
                      type: "conversation.item.create",
                      item: { type: "message", role: "system", content: [{ type: "input_text", text: notice + " Summarize the completed work to the user, distinguish verified results from limitations, and do not claim anything beyond this report." }] },
                    }));
                    channel.send(JSON.stringify({ type: "response.create" }));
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
      setRunStatus((current) => current === "streaming" ? "stream_closed" : current);
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setError(err instanceof Error ? err.message : "Unable to read task events.");
        setRunStatus("event_stream_error");
      }
    }
  }, [addTranscript]);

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
        buffer += decoder.decode(part.value, { stream: true });
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const raw = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const eventName = raw.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim() || "message";
          const data = raw.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("\n");
          if (data) {
            setTaskEvents((items) => [...items.slice(-199), { event: eventName, data, time: new Date().toLocaleTimeString() }]);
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
              const channel = channelRef.current;
              if (channel && channel.readyState === "open") {
                channel.send(JSON.stringify({
                  type: "conversation.item.create",
                  item: {
                    type: "message",
                    role: "system",
                    content: [{ type: "input_text", text: notice }],
                  },
                }));
                channel.send(JSON.stringify({ type: "response.create" }));
              }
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
        ...(activeSessionId ? { session_id: activeSessionId } : {}),
      }),
    });
    if (!response.ok) throw new Error(await responseError(response));
    const result = await response.json();
    if (!result.run_id) throw new Error("Hermes did not return a run ID.");
    setRunId(result.run_id);
    setRunStatus("accepted");
    setRunEvents([]);
    void streamRunEvents(result.run_id);
    return result.run_id as string;
  }, [activeSessionId, csrf, projectSlug, streamRunEvents]);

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
    if (!input.trim() || busy) return;
    setBusy(true);
    setError("");
    const text = input.trim();
    setInput("");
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

  const switchSession = useCallback((id: string, title: string) => {
    setActiveSessionId(id);
    setTranscript([]);
    addTranscript("system", "Switched to session: " + title);
  }, [addTranscript]);

  const createSession = async () => {
    const title = window.prompt("New session name", "Session " + (sessions.length + 1));
    if (!title || !title.trim()) return;
    try {
      const response = await fetch("/v1/sessions", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ title: title.trim() }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const created = await response.json();
      setSessions((rows) => [created as SessionRow, ...rows]);
      switchSession(created.id, created.title);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create the session.");
    }
  };

  const deleteSession = async (id: string) => {
    try {
      const response = await fetch("/v1/sessions/" + encodeURIComponent(id), {
        method: "DELETE",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf },
      });
      if (!response.ok) throw new Error(await responseError(response));
      setSessions((rows) => rows.filter((row) => row.id !== id));
      if (id === activeSessionId) {
        setActiveSessionId("");
        setTranscript([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to delete the session.");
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
      eventAbortRef.current?.abort();
      taskAbortRef.current?.abort();
      stopVoice();
    };
  }, [stopVoice]);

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
        const sessionsResponse = await fetch("/v1/sessions", { credentials: "same-origin" });
        if (sessionsResponse.ok && !cancelled) {
          const sessionRows = await sessionsResponse.json();
          if (Array.isArray(sessionRows)) setSessions(sessionRows as SessionRow[]);
        }
        if (active) {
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
          <span className={"status-dot " + (voiceStatus === "connected" ? "active" : "")}></span>
          <span className="muted">{voiceStatus === "connected" ? "Live voice connected" : "Private workspace"}</span>
          <button className="ghost" onClick={logout}>Sign out</button>
        </div>
      </header>

      <section className="workspace">
        <div className="main-column">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR ASSISTANT</p>
              <h1>Talk. Build. Research.</h1>
              <p className="muted">Hermes is your primary agent. Tasks and progress stay visible while you keep talking.</p>
            </div>
            <div className="live-control">
              {voiceStatus === "off" || voiceStatus === "failed" || voiceStatus === "closed"
                ? <button className="voice-button" onClick={startVoice}>Start live voice</button>
                : <button className="voice-button stop" onClick={stopVoice}>End voice</button>}
              <span className="hint">Microphone access required</span>
            </div>
          </div>

          <ArchitectureMap status={systemStatus} />

          <section className="panel conversation-panel">
            <div className="panel-title">
              <div><span className="live-indicator"></span><strong>Conversation</strong></div>
              <span className="muted small-text">Text + full-duplex voice</span>
            </div>
            <div className="transcript" aria-live="polite">
              {transcript.length === 0 && <div className="empty-state">Start a live voice session or send a message. The assistant can delegate work to Hermes without exposing service keys to the browser.</div>}
              {transcript.map((item, index) => (
                <div className={"transcript-line " + item.role} key={index}>
                  <span>{item.role === "user" ? "YOU" : item.role === "assistant" ? "M_P_A" : "SYSTEM"}</span>
                  <p>{item.text}</p>
                </div>
              ))}
            </div>
            <form className="composer" onSubmit={sendChat}>
              <textarea value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask Hermes to research, plan, or work on a project…" rows={3} />
              <div className="composer-footer">
                <input className="project-input" list="mpa-projects" value={projectSlug} onChange={(e) => setProjectSlug(e.target.value)} placeholder="Select project (optional)" aria-label="Project slug" />
                <datalist id="mpa-projects">
                  {projects.map((project) => <option key={project.slug} value={project.slug}>{project.name}</option>)}
                </datalist>
                <button className="primary" type="submit" disabled={busy || !input.trim()}>{busy ? "Starting…" : "Send to Hermes"}</button>
              </div>
            </form>
          </section>

          <section className="panel task-panel">
            <div className="panel-title">
              <div><strong>Live execution</strong><span className="muted small-text">Run events</span></div>
              <div className="task-actions">
                {runId && <code>{runId}</code>}
                {runId && <button className="ghost danger" onClick={stopRun}>Stop run</button>}
              </div>
            </div>
            <div className="task-status">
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

          <section className="panel task-panel">
            <div className="panel-title">
              <div><strong>Durable coding task</strong><span className="muted small-text">DBOS + OpenHands</span></div>
              <div className="task-actions">
                {taskId && <code>{taskId}</code>}
                {taskId && <button className="ghost danger" onClick={cancelTask}>Cancel task</button>}
              </div>
            </div>
            <div className="task-status">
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

          <section className="panel task-panel">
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
        </div>

        <aside className="side-column">
          <section className="panel side-card">
            <p className="eyebrow">SESSIONS</p>
            <h2>Conversations</h2>
            <ul className="session-list">
              {sessions.length === 0 && <li className="muted small-text">No sessions yet.</li>}
              {sessions.map((row) => (
                <li className={row.id === activeSessionId ? "active" : ""} key={row.id}>
                  <button className="session-switch" onClick={() => switchSession(row.id, row.title)}>{row.title}</button>
                  <button className="ghost danger session-delete" aria-label={"Delete session " + row.title} onClick={() => void deleteSession(row.id)}>×</button>
                </li>
              ))}
            </ul>
            <button className="primary small" onClick={() => void createSession()}>New session</button>
            <p className="muted small-text">Each session keeps its own Hermes context.</p>
          </section>
          <section className="panel side-card">
            <p className="eyebrow">CONNECTED RUNTIME</p>
            <h2>Hermes Agent</h2>
            <p className="muted">Primary assistant for reasoning, memory, skills, and messaging channels.</p>
            <div className="capability-list"><span>Telegram</span><span>MCP tools</span><span>Persistent memory</span><span>API run streaming</span></div>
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
