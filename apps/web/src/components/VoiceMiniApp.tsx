import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ConversationProvider, useConversation } from "@elevenlabs/react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AuroraWaveCanvas, type VoiceVisualMode } from "./AuroraWaveCanvas";
import { getElevenLabsWorkletPaths } from "../elevenlabsWorklets";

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

  const isConnected = conversation.status === "connected";
  const isConnecting = conversation.status === "connecting";

  const toggleVoice = async () => {
    setErrorMsg("");
    if (isConnected) {
      await conversation.endSession();
      return;
    }
    if (authStatus !== "ready") {
      setErrorMsg("Sign in first with your owner password below (or open inside Telegram).");
      return;
    }
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Microphone API is unavailable in this browser context (HTTPS or localhost required).");
      }
      const probeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      probeStream.getTracks().forEach((track) => track.stop());

      const data = await callControlPlane("POST", "/v1/elevenlabs/conversation-token", {});
      if (!data?.token) throw new Error("Missing conversation token from Control Plane");
      await conversation.startSession({
        conversationToken: data.token,
        connectionType: "webrtc",
        workletPaths,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to start voice session";
      setErrorMsg(msg);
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
      if (isConnected) {
        conversation.sendUserMessage(text);
      } else {
        const { reply } = await runHermesAndWait(text, null, "chat");
        appendMessage("assistant", reply);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Request failed");
      setSheetOpen(true);
    } finally {
      setBusy(false);
    }
  };

  const visualMode: VoiceVisualMode = busy || isConnecting
    ? "thinking"
    : isConnected
      ? conversation.isSpeaking
        ? "speaking"
        : "listening"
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
          className={`miniapp-orb-trigger mode-${visualMode}`}
          onClick={() => void toggleVoice()}
          aria-label={isConnected ? "Stop voice session" : "Start voice session"}
        >
          <AuroraWaveCanvas mode={visualMode} level={isConnected ? 0.6 : 0.1} />
          <span className="miniapp-avatar-ring" aria-hidden="true">
            <img
              src={`${import.meta.env.BASE_URL}avatar-mpa.jpg`}
              alt="Layla AI Assistant"
              className="miniapp-avatar-img"
            />
          </span>
        </button>

        <div className="miniapp-hero-copy">
          <p className="miniapp-eyebrow">أهلاً بيك · ليلى · M_P_A AI ARCHITECT</p>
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
