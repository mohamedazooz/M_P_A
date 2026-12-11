import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ConversationProvider, useConversation } from "@elevenlabs/react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AuroraWaveCanvas, type VoiceVisualMode } from "./AuroraWaveCanvas";
import { getElevenLabsWorkletPaths } from "../elevenlabsWorklets";

function downsampleTo16k(samples: Float32Array, fromRate: number): Float32Array {
  if (fromRate === 16000) return samples;
  const ratio = fromRate / 16000;
  const outLen = Math.floor(samples.length / ratio);
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const a = samples[idx] ?? 0;
    const b = samples[idx + 1] ?? a;
    out[i] = a + (b - a) * frac;
  }
  return out;
}

function encodeWavPCM16(samples: Float32Array): Blob {
  const sampleRate = 16000;
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const writeStr = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const v = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

type MiniMessage = {
  id: string;
  role: "user" | "assistant" | "tool";
  text: string;
  toolName?: string;
};

interface VoiceMiniAppProps {
  apiUrl: (path: string) => string;
  onOpenFullDashboard?: () => void;
}

export function VoiceMiniApp(props: VoiceMiniAppProps) {
  return (
    <ConversationProvider>
      <VoiceMiniAppInner {...props} />
    </ConversationProvider>
  );
}

function VoiceMiniAppInner({ apiUrl, onOpenFullDashboard }: VoiceMiniAppProps) {
  const [authStatus, setAuthStatus] = useState<"ready" | "authenticating" | "guest">("authenticating");
  const [csrf, setCsrf] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [muted, setMuted] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [messages, setMessages] = useState<MiniMessage[]>([]);
  const [errorMsg, setErrorMsg] = useState("");
  const csrfRef = useRef("");
  csrfRef.current = csrf;
  const sessionIdRef = useRef(`miniapp-${Date.now()}`);
  const endedByUserRef = useRef(false);
  const [voicePhase, setVoicePhase] = useState<"idle" | "recording" | "processing" | "speaking">("idle");
  const streamRef = useRef<MediaStream | null>(null);
  const recordCtxRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const sourceNodeRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);
  const playbackGenRef = useRef(0);
  const playbackSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef<string | null>(null);
  const recordTimerRef = useRef<number | null>(null);
  const processVoiceTurnRef = useRef<(blob: Blob) => Promise<void>>(async () => {});
  const workletPaths = getElevenLabsWorkletPaths();

  const appendMessage = useCallback((role: MiniMessage["role"], text: string, toolName?: string) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === role && last.text === text && last.toolName === toolName) {
        return prev;
      }
      return [
        ...prev.slice(-30),
        { id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, role, text, toolName },
      ];
    });
    setSheetOpen(true);
  }, []);

  // Seamless passwordless Telegram Mini App authentication
  useEffect(() => {
    let cancelled = false;
    const tg = window.Telegram?.WebApp;
    tg?.ready();
    tg?.expand();

    const authenticate = async () => {
      try {
        const me = await fetch(apiUrl("/v1/auth/me"), { credentials: "same-origin" });
        if (me.ok) {
          const data = await me.json();
          if (!cancelled && data?.user_id === "owner") {
            setCsrf(data.csrf_token || "");
            setAuthStatus("ready");
            return;
          }
        }
        const initData = tg?.initData || "";
        if (initData) {
          const res = await fetch(apiUrl("/v1/auth/telegram"), {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ init_data: initData }),
          });
          if (res.ok) {
            const data = await res.json();
            if (!cancelled) {
              setCsrf(data.csrf_token || "");
              setAuthStatus("ready");
              return;
            }
          }
        }
        if (!cancelled) setAuthStatus("guest");
      } catch {
        if (!cancelled) setAuthStatus("guest");
      }
    };

    void authenticate();
    return () => {
      cancelled = true;
    };
  }, [apiUrl]);

  const callControlPlane = useCallback(
    async (method: string, path: string, body?: unknown, extraHeaders?: Record<string, string>) => {
      const headers: Record<string, string> = { ...(extraHeaders || {}) };
      if (body !== undefined) headers["Content-Type"] = "application/json";
      if (method !== "GET" && csrfRef.current) headers["X-CSRF-Token"] = csrfRef.current;

      const res = await fetch(apiUrl(path), {
        method,
        credentials: "same-origin",
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
      const text = await res.text();
      if (!res.ok) {
        let detail = text || `HTTP ${res.status}`;
        try {
          const parsed = JSON.parse(text) as { detail?: unknown; error?: unknown };
          if (typeof parsed.detail === "string") detail = parsed.detail;
          else if (typeof parsed.error === "string") detail = parsed.error;
        } catch {
          // Keep raw error text when response is not JSON.
        }
        throw new Error(detail);
      }
      return text ? JSON.parse(text) : { ok: true };
    },
    [apiUrl],
  );

  const runHermesAndWait = useCallback(
    async (input: string, projectSlug?: string | null, mode: "chat" | "plan_execute" = "chat") => {
      const idempotencyKey =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      const payload: Record<string, unknown> = {
        input,
        mode,
        session_id: sessionIdRef.current,
      };
      if (projectSlug) payload.project_slug = projectSlug;
      const started = await callControlPlane("POST", "/v1/hermes/runs", payload, {
        "Idempotency-Key": idempotencyKey,
      });
      const runId = started?.run_id as string | undefined;
      if (!runId) return { runState: started, reply: String(started?.output || started?.message || "") };

      for (let i = 0; i < 90; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        const runState = await callControlPlane("GET", `/v1/hermes/runs/${encodeURIComponent(runId)}`);
        const status = String(runState?.status || "").toLowerCase();
        if (["completed", "failed", "cancelled", "stopped"].includes(status)) {
          const reply = String(runState?.output || runState?.response || runState?.message || runState?.error || "").trim();
          if (status === "failed") {
            throw new Error(reply || "Hermes run failed");
          }
          return { runState, reply: reply || `Run ${status}` };
        }
      }
      throw new Error("Hermes run timed out waiting for a reply");
    },
    [callControlPlane],
  );

  const handleGuestLogin = async (event: FormEvent) => {
    event.preventDefault();
    if (!loginPassword.trim() || loginBusy) return;
    setLoginBusy(true);
    setErrorMsg("");
    try {
      const data = await callControlPlane("POST", "/v1/auth/login", { password: loginPassword });
      setCsrf(String(data?.csrf_token || ""));
      setLoginPassword("");
      setAuthStatus("ready");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setLoginBusy(false);
    }
  };

  // Full-permission Client Tools exposed to ElevenLabs ConvAI
  const clientTools = {
    system_status: async () => {
      appendMessage("tool", "Checking full VPS & services status...", "system_status");
      const data = await callControlPlane("GET", "/v1/system/status");
      return JSON.stringify(data);
    },
    list_incidents: async (params?: { limit?: number }) => {
      const limit = params?.limit ?? 10;
      appendMessage("tool", `Fetching recent incidents (limit ${limit})...`, "list_incidents");
      const data = await callControlPlane("GET", `/v1/system/incidents?limit=${limit}`);
      return JSON.stringify(data);
    },
    delegate_to_hermes: async (params: { input: string; project_slug?: string; mode?: "chat" | "plan_execute" }) => {
      appendMessage("tool", `Hermes (${params.mode || "chat"}): ${params.input}`, "delegate_to_hermes");
      const { runState } = await runHermesAndWait(params.input, params.project_slug || null, params.mode || "chat");
      return JSON.stringify(runState);
    },
    get_hermes_run: async (params: { run_id: string }) => {
      appendMessage("tool", `Checking Hermes run ${params.run_id}...`, "get_hermes_run");
      return JSON.stringify(await callControlPlane("GET", `/v1/hermes/runs/${encodeURIComponent(params.run_id)}`));
    },
    create_project_plan: async (params: { project_slug: string; title: string; summary: string; items_json?: string }) => {
      appendMessage("tool", `Creating plan "${params.title}" for ${params.project_slug}...`, "create_project_plan");
      let items: Array<{ title: string; description?: string; priority?: string }> = [];
      if (params.items_json) {
        try {
          const parsed = JSON.parse(params.items_json);
          if (Array.isArray(parsed)) items = parsed;
        } catch {
          items = [{ title: params.title, description: params.summary, priority: "high" }];
        }
      }
      if (items.length === 0) items = [{ title: params.title, description: params.summary, priority: "high" }];
      return JSON.stringify(await callControlPlane("POST", `/v1/projects/${encodeURIComponent(params.project_slug)}/plans`, {
        title: params.title,
        summary: params.summary,
        items,
      }));
    },
    get_agents_config: async () => {
      appendMessage("tool", "Checking agent profiles & orchestration modes...", "get_agents_config");
      return JSON.stringify(await callControlPlane("GET", "/v1/agents/config"));
    },
    list_projects: async () => {
      appendMessage("tool", "Listing registered projects...", "list_projects");
      return JSON.stringify(await callControlPlane("GET", "/v1/projects"));
    },
    create_project: async (params: { slug: string; name: string; repository_url: string; default_branch?: string }) => {
      appendMessage("tool", `Registering project ${params.slug}...`, "create_project");
      return JSON.stringify(await callControlPlane("POST", "/v1/projects", {
        slug: params.slug,
        name: params.name,
        repository_url: params.repository_url,
        default_branch: params.default_branch || "main",
      }));
    },
    search_project_memory: async (params: { project_slug: string; query?: string }) => {
      appendMessage("tool", `Searching memory in ${params.project_slug}...`, "search_project_memory");
      const q = params.query ? `?query=${encodeURIComponent(params.query)}` : "";
      return JSON.stringify(await callControlPlane("GET", `/v1/projects/${encodeURIComponent(params.project_slug)}/memory${q}`));
    },
    save_project_memory: async (params: { project_slug: string; title: string; content: string }) => {
      appendMessage("tool", `Saving memory to ${params.project_slug}: ${params.title}`, "save_project_memory");
      return JSON.stringify(await callControlPlane("POST", `/v1/projects/${encodeURIComponent(params.project_slug)}/memory`, {
        title: params.title,
        content: params.content,
        memory_type: "note",
      }));
    },
    list_project_plans: async (params: { project_slug: string }) => {
      appendMessage("tool", `Listing plans for ${params.project_slug}...`, "list_project_plans");
      return JSON.stringify(await callControlPlane("GET", `/v1/projects/${encodeURIComponent(params.project_slug)}/plans`));
    },
    approve_project_plan: async (params: { plan_id: string }) => {
      appendMessage("tool", `Approving plan ${params.plan_id}...`, "approve_project_plan");
      return JSON.stringify(await callControlPlane("POST", `/v1/plans/${encodeURIComponent(params.plan_id)}/approve`, {}));
    },
    execute_project_plan: async (params: { plan_id: string }) => {
      appendMessage("tool", `Executing plan ${params.plan_id}...`, "execute_project_plan");
      return JSON.stringify(await callControlPlane("POST", `/v1/plans/${encodeURIComponent(params.plan_id)}/execute`, {}));
    },
    start_coding_task: async (params: { project_slug: string; prompt: string }) => {
      appendMessage("tool", `Starting OpenHands coding task on ${params.project_slug}...`, "start_coding_task");
      return JSON.stringify(await callControlPlane("POST", "/v1/tasks", {
        project_slug: params.project_slug,
        prompt: params.prompt,
      }));
    },
    get_coding_task: async (params: { task_id: string }) => {
      appendMessage("tool", `Checking coding task ${params.task_id}...`, "get_coding_task");
      return JSON.stringify(await callControlPlane("GET", `/v1/tasks/${encodeURIComponent(params.task_id)}`));
    },
    list_coding_tasks: async () => {
      appendMessage("tool", "Listing recent coding tasks...", "list_coding_tasks");
      return JSON.stringify(await callControlPlane("GET", "/v1/tasks"));
    },
    cancel_coding_task: async (params: { task_id: string }) => {
      appendMessage("tool", `Cancelling task ${params.task_id}...`, "cancel_coding_task");
      return JSON.stringify(await callControlPlane("POST", `/v1/tasks/${encodeURIComponent(params.task_id)}/cancel`, {}));
    },
    list_models: async () => {
      appendMessage("tool", "Listing model roles & providers...", "list_models");
      return JSON.stringify(await callControlPlane("GET", "/v1/models/roles"));
    },
    list_skills: async () => {
      appendMessage("tool", "Listing agent skills...", "list_skills");
      return JSON.stringify(await callControlPlane("GET", "/v1/skills"));
    },
    integrations_status: async () => {
      appendMessage("tool", "Checking Kaggle, HuggingFace & integrations...", "integrations_status");
      return JSON.stringify(await callControlPlane("GET", "/v1/integrations/status"));
    },
  };

  const conversation = useConversation({
    micMuted: muted,
    workletPaths,
    clientTools,
    onConnect: () => {
      setErrorMsg("");
      appendMessage("assistant", "أهلاً بيك! أنا سامعك دلوقتي ومعايا كامل الصلاحيات، تأمرني بإيه؟");
    },
    onDisconnect: () => {
      if (endedByUserRef.current) {
        endedByUserRef.current = false;
        return;
      }
      setErrorMsg("انقطع اتصال الصوت. جرّب تاني، أو افتح من سفاري مباشرة بدل تيليجرام.");
      setSheetOpen(true);
    },
    onMessage: (msg: { message?: string; source?: string; role?: string }) => {
      if (msg?.message) {
        const isUser = msg.role === "user" || msg.source === "user";
        appendMessage(isUser ? "user" : "assistant", msg.message);
      }
    },
    onError: (err: unknown) => {
      setErrorMsg(typeof err === "string" ? err : "Voice connection error");
    },
  });

  const isConnected =
    voicePhase === "recording" || voicePhase === "speaking" || conversation.status === "connected";
  const isConnecting = voicePhase === "processing";

  const stopPlayback = () => {
    playbackGenRef.current += 1;
    try {
      playbackSourceRef.current?.stop();
    } catch {
      // Already ended.
    }
    playbackSourceRef.current = null;
    setBusy(false);
    setVoicePhase((prev) => (prev === "speaking" ? "idle" : prev));
  };

  const cancelVoiceTurn = () => {
    playbackGenRef.current += 1;
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    try {
      playbackSourceRef.current?.stop();
    } catch {
      // Already ended.
    }
    playbackSourceRef.current = null;
    if (recordTimerRef.current) {
      window.clearTimeout(recordTimerRef.current);
      recordTimerRef.current = null;
    }
    const runId = runIdRef.current;
    runIdRef.current = null;
    if (runId) {
      void fetch(apiUrl(`/v1/hermes/runs/${encodeURIComponent(runId)}/stop`), {
        method: "POST",
        credentials: "same-origin",
        headers: csrfRef.current ? { "X-CSRF-Token": csrfRef.current } : {},
      }).catch(() => {});
    }
    setBusy(false);
    setVoicePhase("idle");
  };

  const cleanupRecordingNodes = () => {
    try {
      processorRef.current?.disconnect();
    } catch {
      // already disconnected
    }
    try {
      sourceNodeRef.current?.disconnect();
    } catch {
      // already disconnected
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    processorRef.current = null;
    sourceNodeRef.current = null;
    streamRef.current = null;
  };

  const startRecording = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Microphone API is unavailable in this browser context (HTTPS or localhost required).");
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    streamRef.current = stream;
    if (recordCtxRef.current && recordCtxRef.current.state !== "closed") {
      void recordCtxRef.current.close().catch(() => {});
      recordCtxRef.current = null;
    }
    const AudioCtor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtor) throw new Error("Web Audio API is unavailable in this browser.");
    const ctx = new AudioCtor({ sampleRate: 16000 });
    await ctx.resume().catch(() => {});
    recordCtxRef.current = ctx;
    const source = ctx.createMediaStreamSource(stream);
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    chunksRef.current = [];
    processor.onaudioprocess = (event) => {
      chunksRef.current.push(new Float32Array(event.inputBuffer.getChannelData(0)));
    };
    sourceNodeRef.current = source;
    processorRef.current = processor;
    source.connect(processor);
    processor.connect(ctx.destination);
    setVoicePhase("recording");
    if (recordTimerRef.current) window.clearTimeout(recordTimerRef.current);
    recordTimerRef.current = window.setTimeout(() => {
      recordTimerRef.current = null;
      if (streamRef.current) {
        const blob = stopRecordingToBlob();
        void processVoiceTurnRef.current(blob);
      }
    }, 30000);
  };

  const stopRecordingToBlob = (): Blob => {
    const rate = recordCtxRef.current?.sampleRate || 16000;
    if (processorRef.current) processorRef.current.onaudioprocess = null;
    cleanupRecordingNodes();
    const total = chunksRef.current.reduce((acc, c) => acc + c.length, 0);
    const all = new Float32Array(total);
    let offset = 0;
    for (const chunk of chunksRef.current) {
      all.set(chunk, offset);
      offset += chunk.length;
    }
    chunksRef.current = [];
    return encodeWavPCM16(downsampleTo16k(all, rate));
  };

  const playSynthesizedText = async (text: string, gen: number) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    let ctx = recordCtxRef.current;
    if (!ctx || ctx.state === "closed") {
      const AudioCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (AudioCtor) {
        ctx = new AudioCtor({ sampleRate: 16000 });
        recordCtxRef.current = ctx;
      }
    }
    const res = await fetch(apiUrl("/v1/voice/synthesize"), {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        ...(csrfRef.current ? { "X-CSRF-Token": csrfRef.current } : {}),
      },
      body: JSON.stringify({ text: trimmed }),
    });
    if (!res.ok || !res.body) throw new Error(`Voice service HTTP ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const playChunk = async (base64Audio: string) => {
      if (gen !== playbackGenRef.current || !ctx) return;
      try {
        const binary = atob(base64Audio);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
        await ctx.resume().catch(() => {});
        const audioBuffer = await ctx.decodeAudioData(bytes.buffer as ArrayBuffer);
        if (gen !== playbackGenRef.current) return;
        const source = ctx.createBufferSource();
        source.buffer = audioBuffer;
        source.connect(ctx.destination);
        playbackSourceRef.current = source;
        const ended = new Promise<void>((resolve) => {
          source.onended = () => resolve();
        });
        source.start();
        await Promise.race([
          ended,
          new Promise<void>((resolve) =>
            window.setTimeout(resolve, Math.ceil(audioBuffer.duration * 1000) + 4000),
          ),
        ]);
        try {
          source.stop();
        } catch {
          // already ended
        }
        if (playbackSourceRef.current === source) playbackSourceRef.current = null;
      } catch {
        // Skip a bad chunk instead of aborting the whole reply.
      }
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (gen !== playbackGenRef.current) {
        await reader.cancel().catch(() => {});
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      let newline = buffer.indexOf("\n");
      while (newline >= 0) {
        const line = buffer.slice(0, newline).trim();
        buffer = buffer.slice(newline + 1);
        if (line) {
          const chunk = JSON.parse(line) as { error?: string; audio_base64?: string };
          if (chunk.error) throw new Error(chunk.error);
          if (chunk.audio_base64) await playChunk(chunk.audio_base64);
        }
        if (gen !== playbackGenRef.current) break;
        newline = buffer.indexOf("\n");
      }
    }
  };

  const speakReply = async (reply: string) => {
    const text = reply.trim();
    if (!text) return;
    const gen = ++playbackGenRef.current;
    setVoicePhase("speaking");
    try {
      await playSynthesizedText(text, gen);
    } finally {
      if (gen === playbackGenRef.current) {
        setVoicePhase((prev) => (prev === "speaking" ? "idle" : prev));
      }
    }
  };

  const streamGeminiDeltas = async (
    userText: string,
    onDelta: (delta: string) => void,
    gen: number,
  ) => {
    const history = messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .slice(-8)
      .map((m) => ({ role: m.role, text: m.text }));
    history.push({ role: "user", text: userText });
    const res = await fetch(apiUrl("/v1/voice/chat"), {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        ...(csrfRef.current ? { "X-CSRF-Token": csrfRef.current } : {}),
      },
      body: JSON.stringify({ messages: history }),
    });
    if (!res.ok || !res.body) throw new Error(`Voice chat HTTP ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (gen !== playbackGenRef.current) {
        await reader.cancel().catch(() => {});
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      let newline = buffer.indexOf("\n");
      while (newline >= 0) {
        const line = buffer.slice(0, newline).trim();
        buffer = buffer.slice(newline + 1);
        if (line) {
          const chunk = JSON.parse(line) as { delta?: string; error?: string; done?: boolean };
          if (chunk.error) throw new Error(chunk.error);
          if (chunk.delta) onDelta(chunk.delta);
          if (chunk.done) return;
        }
        newline = buffer.indexOf("\n");
      }
    }
  };

  const streamHermesDeltas = async (
    userText: string,
    onDelta: (delta: string) => void,
    gen: number,
  ): Promise<string> => {
    const idempotencyKey =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    const started = await callControlPlane(
      "POST",
      "/v1/hermes/runs",
      { input: userText, mode: "chat", session_id: sessionIdRef.current },
      { "Idempotency-Key": idempotencyKey },
    );
    const runId = started?.run_id as string | undefined;
    if (!runId) throw new Error("Hermes run was not created");
    runIdRef.current = runId;
    const controller = new AbortController();
    streamAbortRef.current = controller;
    let finalText = "";
    try {
      const res = await fetch(apiUrl(`/v1/hermes/runs/${encodeURIComponent(runId)}/events`), {
        credentials: "same-origin",
        signal: controller.signal,
      });
      if (!res.ok || !res.body) throw new Error(`Hermes event stream HTTP ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finished = false;
      while (!finished) {
        const part = await reader.read();
        if (part.done) break;
        if (gen !== playbackGenRef.current) {
          await reader.cancel().catch(() => {});
          break;
        }
        buffer += decoder.decode(part.value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0 && !finished) {
          const raw = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const sseName =
            raw.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim() || "message";
          const data = raw
            .split("\n")
            .filter((line) => line.startsWith("data:"))
            .map((line) => line.slice(5).trim())
            .join("\n");
          if (!data) continue;
          let parsed: Record<string, unknown> = {};
          try {
            parsed = JSON.parse(data) as Record<string, unknown>;
          } catch {
            continue;
          }
          const eventName = typeof parsed.event === "string" ? parsed.event : sseName;
          if (eventName === "response.output_text.delta" || eventName === "message.delta") {
            const delta = String(parsed.text ?? parsed.delta ?? parsed.content ?? "");
            if (delta) onDelta(delta);
          } else if (
            eventName === "run.completed" ||
            eventName === "message.complete" ||
            eventName === "response.completed"
          ) {
            finalText = String(parsed.output ?? parsed.text ?? parsed.message ?? "");
            finished = true;
            await reader.cancel().catch(() => {});
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
    } finally {
      if (streamAbortRef.current === controller) streamAbortRef.current = null;
    }
    return finalText;
  };

  const runVoiceChat = async (userText: string) => {
    const gen = ++playbackGenRef.current;
    setBusy(true);
    setVoicePhase("processing");
    let fullText = "";
    let sentenceBuffer = "";
    let streamingId: string | null = null;
    let chain: Promise<void> = Promise.resolve();
    const enqueueSentence = (sentence: string) => {
      const trimmed = sentence.trim();
      if (trimmed.length < 2) return;
      chain = chain
        .then(() => playSynthesizedText(trimmed, gen))
        .catch(() => {});
    };
    const onDelta = (delta: string) => {
      fullText += delta;
      setMessages((prev) => {
        if (streamingId && prev.some((m) => m.id === streamingId)) {
          return prev.map((m) => (m.id === streamingId ? { ...m, text: fullText } : m));
        }
        streamingId = `assistant-${Date.now()}`;
        return [...prev.slice(-30), { id: streamingId, role: "assistant" as const, text: fullText }];
      });
      sentenceBuffer += delta;
      for (;;) {
        const match = sentenceBuffer.match(/[.!؟?؛](?=\s|$)/);
        if (!match || match.index === undefined) break;
        const cut = match.index + 1;
        enqueueSentence(sentenceBuffer.slice(0, cut));
        sentenceBuffer = sentenceBuffer.slice(cut).trimStart();
      }
      if (sentenceBuffer.length > 180) {
        const cut = sentenceBuffer.lastIndexOf(" ", 180);
        if (cut > 40) {
          enqueueSentence(sentenceBuffer.slice(0, cut));
          sentenceBuffer = sentenceBuffer.slice(cut + 1);
        }
      }
    };
    enqueueSentence("تمام، لحظة واحدة.");
    try {
      try {
        await streamGeminiDeltas(userText, onDelta, gen);
      } catch (err) {
        if (gen !== playbackGenRef.current) return;
        if (fullText.trim()) throw err;
        const finalText = await streamHermesDeltas(userText, onDelta, gen);
        if (finalText && finalText !== fullText) {
          fullText = finalText;
          if (streamingId) {
            const completedText = fullText;
            setMessages((prev) =>
              prev.map((m) => (m.id === streamingId ? { ...m, text: completedText } : m)),
            );
          }
        }
      }
      if (gen !== playbackGenRef.current) return;
      enqueueSentence(sentenceBuffer);
      sentenceBuffer = "";
      setVoicePhase("speaking");
      await chain;
    } catch (err) {
      if (gen === playbackGenRef.current) {
        setErrorMsg(err instanceof Error ? err.message : "Voice chat failed");
        setSheetOpen(true);
      }
    } finally {
      if (gen === playbackGenRef.current) {
        setBusy(false);
        setVoicePhase((prev) => (prev === "processing" || prev === "speaking" ? "idle" : prev));
      }
    }
  };

  const processVoiceTurn = async (wavBlob: Blob) => {
    setBusy(true);
    setVoicePhase("processing");
    try {
      const res = await fetch(apiUrl("/v1/voice/transcribe"), {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "audio/wav",
          ...(csrfRef.current ? { "X-CSRF-Token": csrfRef.current } : {}),
        },
        body: wavBlob,
      });
      const data = (await res.json().catch(() => ({}))) as { text?: string; detail?: string };
      if (!res.ok) throw new Error(data.detail || `Transcription HTTP ${res.status}`);
      const text = String(data.text || "").trim();
      if (!text) {
        setErrorMsg("مسمعتش حاجة، جرّب تاني.");
        return;
      }
      appendMessage("user", text);
      await runVoiceChat(text);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Voice turn failed");
      setSheetOpen(true);
    } finally {
      setBusy(false);
      setVoicePhase((prev) => (prev === "processing" ? "idle" : prev));
    }
  };
  processVoiceTurnRef.current = processVoiceTurn;

  const toggleVoice = async () => {
    setErrorMsg("");
    if (voicePhase === "recording") {
      if (recordTimerRef.current) {
        window.clearTimeout(recordTimerRef.current);
        recordTimerRef.current = null;
      }
      const blob = stopRecordingToBlob();
      void processVoiceTurn(blob);
      return;
    }
    if (voicePhase === "speaking" || voicePhase === "processing") {
      cancelVoiceTurn();
      return;
    }
    if (authStatus !== "ready") {
      setErrorMsg("Sign in first with your owner password below (or open inside Telegram).");
      return;
    }
    try {
      await startRecording();
    } catch (err) {
      cleanupRecordingNodes();
      setErrorMsg(err instanceof Error ? err.message : "Unable to start microphone");
      setSheetOpen(true);
    }
  };
  const sendTextPrompt = async (event: FormEvent) => {
    event.preventDefault();
    const text = prompt.trim();
    if (!text || busy) return;
    if (!isConnected && authStatus !== "ready") {
      setErrorMsg("Sign in first with your owner password below (or open inside Telegram).");
      return;
    }
    setPrompt("");
    setBusy(true);
    setErrorMsg("");
    appendMessage("user", text);
    try {
      if (voicePhase === "speaking") stopPlayback();
      const { reply } = await runHermesAndWait(text, null, "chat");
      appendMessage("assistant", reply);
      await speakReply(reply);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Request failed");
      setSheetOpen(true);
    } finally {
      setBusy(false);
    }
  };

  const visualMode: VoiceVisualMode =
    voicePhase === "speaking"
      ? "speaking"
      : voicePhase === "recording"
        ? "listening"
        : voicePhase === "processing" || busy || isConnecting
          ? "thinking"
          : "idle";

  const headline =
    visualMode === "speaking"
      ? "I'm speaking..."
      : visualMode === "listening"
        ? "Listening to you..."
        : visualMode === "thinking"
          ? "Searching & executing..."
          : "How can I help you today?";

  return (
    <main className="miniapp-shell">
      <div className="miniapp-horizon-glow" aria-hidden="true" />

      <header className="miniapp-topbar">
        <div className="miniapp-pill-badge">
          <span className={`miniapp-dot ${authStatus === "ready" ? "online" : ""}`} />
          <span>{isConnected ? "LIVE VOICE · FULL ACCESS" : authStatus === "ready" ? "M_P_A · TELEGRAM AUTH" : "M_P_A VOICE"}</span>
        </div>
        {onOpenFullDashboard && (
          <button type="button" className="miniapp-ghost-btn" onClick={onOpenFullDashboard}>
            Dashboard
          </button>
        )}
      </header>

      <section className="miniapp-stage">
        <button
          type="button"
          className="miniapp-orb-trigger"
          onClick={() => void toggleVoice()}
          aria-label={isConnected ? "Stop voice session" : "Start voice session"}
        >
          <AuroraWaveCanvas mode={visualMode} level={isConnected ? 0.6 : 0.1} />
        </button>

        <div className="miniapp-hero-copy">
          <p className="miniapp-eyebrow">أهلاً بيك · M_P_A PERSONAL AGENT</p>
          <h1 className="miniapp-headline">{headline}</h1>
          {authStatus === "guest" && (
            <form className="miniapp-guest-auth" onSubmit={handleGuestLogin}>
              <input
                type="password"
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                placeholder="Owner password to unlock voice & chat"
                aria-label="Owner password"
                autoComplete="current-password"
                required
              />
              <button type="submit" disabled={loginBusy}>
                {loginBusy ? "Signing in..." : "Sign in"}
              </button>
            </form>
          )}
          {errorMsg && <p className="miniapp-error">{errorMsg}</p>}
        </div>
      </section>

      {sheetOpen && messages.length > 0 && (
        <section className="miniapp-sheet" aria-label="Conversation results">
          <button
            type="button"
            className="miniapp-sheet-grabber"
            onClick={() => setSheetOpen(false)}
            aria-label="Minimize results"
          />
          <div className="miniapp-sheet-scroll">
            {messages.map((m) => (
              <div key={m.id} className={`miniapp-msg miniapp-msg-${m.role}`}>
                {m.role === "tool" && <span className="miniapp-tool-tag">{m.toolName || "tool"}</span>}
                {m.role === "assistant" ? (
                  <div className="miniapp-markdown">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown>
                  </div>
                ) : (
                  <p>{m.text}</p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <footer className="miniapp-controls">
        <form className={`miniapp-prompt-pill ${busy ? "searching" : ""}`} onSubmit={sendTextPrompt}>
          <input
            type="text"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={busy ? "Searching..." : "Ask anything in Arabic or English..."}
            aria-label="Ask M_P_A anything"
          />
          <button
            type="button"
            className={`miniapp-wave-btn ${isConnected ? "active" : ""}`}
            onClick={() => void toggleVoice()}
            disabled={isConnecting}
            aria-label={isConnected ? "End live voice" : "Start live voice"}
          >
            <span /><span /><span /><span /><span />
          </button>
        </form>

        <div className="miniapp-player-bar">
          <button
            type="button"
            className="miniapp-circle-btn"
            onClick={() => void toggleVoice()}
            aria-label={isConnected ? "Pause or end voice" : "Start voice"}
          >
            {isConnected ? "❚❚" : "▶"}
          </button>
          <button
            type="button"
            className={`miniapp-circle-btn ${muted ? "muted" : ""}`}
            onClick={() => setMuted((m) => !m)}
            aria-label={muted ? "Unmute microphone" : "Mute microphone"}
          >
            {muted ? "🔇" : "🔊"}
          </button>
          <div className="miniapp-progress-track">
            <div className={`miniapp-progress-fill ${isConnected ? "live" : ""}`} />
          </div>
        </div>
      </footer>
    </main>
  );
}
