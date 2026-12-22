import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

type VoicePhase = "idle" | "connecting" | "connected" | "working";

type Caption = {
  id: string;
  role: "user" | "assistant";
  text: string;
};

interface VoiceMiniAppProps {
  apiUrl: (path: string) => string;
  onOpenFullDashboard?: () => void;
  projectSlug?: string;
  sessionId?: string;
  mode?: "chat" | "plan_execute";
}

async function responseError(response: Response): Promise<string> {
  try {
    const body = await response.json() as { detail?: string; error?: string };
    return body.detail || body.error || response.statusText || "Request failed";
  } catch {
    return response.statusText || "Request failed";
  }
}

function waitForIceGathering(peer: RTCPeerConnection, timeoutMs = 5000): Promise<void> {
  if (peer.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    let settled = false;
    let timeout: number | undefined;
    const finish = () => {
      if (settled) return;
      settled = true;
      if (timeout !== undefined) window.clearTimeout(timeout);
      peer.removeEventListener("icegatheringstatechange", onChange);
      resolve();
    };
    const onChange = () => {
      if (peer.iceGatheringState === "complete") finish();
    };
    timeout = window.setTimeout(finish, timeoutMs);
    peer.addEventListener("icegatheringstatechange", onChange);
  });
}

export function VoiceMiniApp({
  apiUrl,
  onOpenFullDashboard,
  projectSlug,
  sessionId,
  mode = "chat",
}: VoiceMiniAppProps) {
  const [authStatus, setAuthStatus] = useState<"checking" | "ready" | "guest">("checking");
  const [csrf, setCsrf] = useState("");
  const [password, setPassword] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [phase, setPhase] = useState<VoicePhase>("idle");
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState("");
  const [activity, setActivity] = useState("اضغطي على ابدأ المحادثة واتكلمي بشكل طبيعي.");
  const [captions, setCaptions] = useState<Caption[]>([]);
  const [userCaption, setUserCaption] = useState("");
  const [assistantCaption, setAssistantCaption] = useState("");
  const userCaptionRef = useRef("");
  const assistantCaptionRef = useRef("");
  const closeWaiterRef = useRef<(() => void) | null>(null);
  const peerRef = useRef<RTCPeerConnection | null>(null);
  const channelRef = useRef<RTCDataChannel | null>(null);
  const microphoneRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const csrfRef = useRef("");
  csrfRef.current = csrf;

  const appendCaption = useCallback((role: Caption["role"], text: string) => {
    const value = text.trim();
    if (!value) return;
    setCaptions((items) => [
      ...items.slice(-19),
      { id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, role, text: value },
    ]);
  }, []);

  useEffect(() => {
    let active = true;
    const authenticate = async () => {
      try {
        const existing = await fetch(apiUrl("/v1/auth/me"), { credentials: "same-origin" });
        let result: { user_id?: string; csrf_token?: string } | null =
          existing.ok ? await existing.json() as { user_id?: string; csrf_token?: string } : null;

        const initData = window.Telegram?.WebApp?.initData || "";
        if ((!result || result.user_id !== "owner") && initData) {
          const telegramLogin = await fetch(apiUrl("/v1/auth/telegram"), {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ init_data: initData }),
          });
          if (telegramLogin.ok) {
            result = await telegramLogin.json() as { user_id?: string; csrf_token?: string };
          }
        }

        if (!active) return;
        if (result?.user_id === "owner") {
          setCsrf(result.csrf_token || "");
          setAuthStatus("ready");
        } else {
          setAuthStatus("guest");
        }
      } catch {
        if (active) setAuthStatus("guest");
      }
    };

    const telegram = window.Telegram?.WebApp;
    telegram?.ready();
    telegram?.expand();
    void authenticate();
    return () => {
      active = false;
    };
  }, [apiUrl]);

  const stopSession = useCallback(async () => {
    const channel = channelRef.current;
    if (channel && channel.readyState === WebSocket.OPEN) {
      await new Promise<void>((resolve) => {
        let settled = false;
        let timeout: number | undefined;
        const finish = () => {
          if (settled) return;
          settled = true;
          if (timeout !== undefined) window.clearTimeout(timeout);
          if (closeWaiterRef.current === finish) closeWaiterRef.current = null;
          resolve();
        };
        closeWaiterRef.current = finish;
        timeout = window.setTimeout(finish, 3500);
        setActivity("بأنهي جلسة GPT-Live وبحفظ حالة المحادثة...");
        try {
          channel.send(JSON.stringify({ type: "session.close" }));
        } catch {
          finish();
        }
      });
    }
    if (userCaptionRef.current) appendCaption("user", userCaptionRef.current);
    if (assistantCaptionRef.current) appendCaption("assistant", assistantCaptionRef.current);
    userCaptionRef.current = "";
    assistantCaptionRef.current = "";
    channelRef.current = null;
    if (channel && channel.readyState !== WebSocket.CLOSED) channel.close();

    const peer = peerRef.current;
    peerRef.current = null;
    if (peer) {
      peer.ontrack = null;
      peer.onconnectionstatechange = null;
      peer.close();
    }

    microphoneRef.current?.getTracks().forEach((track) => track.stop());
    microphoneRef.current = null;
    if (audioRef.current) audioRef.current.srcObject = null;
    setPhase("idle");
    setMuted(false);
    setUserCaption("");
    setAssistantCaption("");
    setActivity("انتهت جلسة الصوت.");
  }, [appendCaption]);

  useEffect(() => () => { void stopSession(); }, [stopSession]);

  const handleLiveEvent = useCallback((raw: string) => {
    let event: Record<string, unknown>;
    try {
      event = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }

    const eventType = String(event.type || "");
    if (eventType === "session.started") {
      setPhase("connected");
      setActivity("أنا معاكي. اتكلمي براحتك، وتقدري تقاطعيني في أي وقت.");
    } else if (eventType === "session.input_transcript.delta") {
      const delta = typeof event.delta === "string" ? event.delta : "";
      if (delta) {
        if (!userCaptionRef.current && assistantCaptionRef.current) {
          appendCaption("assistant", assistantCaptionRef.current);
          assistantCaptionRef.current = "";
          setAssistantCaption("");
        }
        userCaptionRef.current += delta;
        setUserCaption(userCaptionRef.current);
      }
    } else if (eventType === "session.output_transcript.delta") {
      const delta = typeof event.delta === "string" ? event.delta : "";
      if (delta) {
        assistantCaptionRef.current += delta;
        setAssistantCaption(assistantCaptionRef.current);
        setPhase((value) => value === "working" ? "connected" : value);
      }
    } else if (eventType === "session.delegation.created") {
      setPhase("working");
      setActivity("ليلى بتحوّل الطلب إلى Hermes عشان تستخدم أدوات M_P_A والذاكرة والمهام.");
      if (userCaptionRef.current) appendCaption("user", userCaptionRef.current);
      userCaptionRef.current = "";
      assistantCaptionRef.current = "";
      setUserCaption("");
      setAssistantCaption("");
    } else if (eventType === "session.commentary.appended") {
      setPhase("connected");
      setActivity("وصلت نتيجة من وكيل التنفيذ.");
    } else if (eventType === "session.closed") {
      closeWaiterRef.current?.();
      setPhase("idle");
      setActivity("الجلسة انتهت واتحفظت بيانات الاستخدام النهائية.");
    } else if (eventType === "error") {
      const details = event.error && typeof event.error === "object"
        ? (event.error as { message?: string }).message
        : undefined;
      setError(details || (typeof event.message === "string" ? event.message : "حدث خطأ في جلسة GPT-Live."));
      setPhase("connected");
    }
  }, [appendCaption]);

  const login = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!password.trim() || loginBusy) return;
    setLoginBusy(true);
    setError("");
    try {
      const response = await fetch(apiUrl("/v1/auth/login"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json() as { csrf_token?: string };
      setCsrf(result.csrf_token || "");
      setPassword("");
      setAuthStatus("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل الدخول.");
    } finally {
      setLoginBusy(false);
    }
  };

  const startSession = async () => {
    if (phase !== "idle") return;
    if (authStatus !== "ready" || !csrfRef.current) {
      setError("سجّلي الدخول الأول لفتح جلسة الصوت.");
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) {
      setError("المتصفح يحتاج HTTPS ودعم WebRTC والميكروفون.");
      return;
    }

    setError("");
    setPhase("connecting");
    setActivity("بجهّز الاتصال الآمن والميكروفون...");
    let peer: RTCPeerConnection | null = null;
    let microphone: MediaStream | null = null;

    try {
      microphone = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      microphoneRef.current = microphone;

      peer = new RTCPeerConnection();
      peerRef.current = peer;
      microphone.getAudioTracks().forEach((track) => peer?.addTrack(track, microphone as MediaStream));

      peer.ontrack = (event) => {
        const audio = audioRef.current;
        if (!audio) return;
        audio.srcObject = event.streams[0] || new MediaStream([event.track]);
        void audio.play().catch(() => {
          setActivity("الاتصال جاهز. اضغطي تشغيل الصوت لو المتصفح منع التشغيل التلقائي.");
        });
      };
      peer.onconnectionstatechange = () => {
        if (!peer || peerRef.current !== peer) return;
        if (peer.connectionState === "connected") {
          setPhase("connected");
          setActivity("اتصلنا بـ GPT-Live. تقدري تتكلمي وتقاطعيني بشكل طبيعي.");
        } else if (["failed", "disconnected", "closed"].includes(peer.connectionState)) {
          setPhase("idle");
          if (peer.connectionState === "failed") {
            setError("اتصال الصوت انقطع. افحصي الشبكة أو إعدادات WebRTC ثم أعيدي المحاولة.");
          }
        }
      };

      const channel = peer.createDataChannel("oai-events");
      channelRef.current = channel;
      channel.onmessage = (message) => {
        if (typeof message.data === "string") handleLiveEvent(message.data);
      };
      channel.onerror = () => setError("حصل خطأ في قناة أحداث الصوت.");
      channel.onopen = () => {
        setActivity("قناة التحكم اتفتحت. جاري توصيل الصوت...");
      };

      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      await waitForIceGathering(peer);
      const localSdp = peer.localDescription?.sdp;
      if (!localSdp) throw new Error("المتصفح لم ينشئ SDP offer صالحًا.");

      const response = await fetch(apiUrl("/v1/live/sessions"), {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfRef.current,
        },
        body: JSON.stringify({
          sdp: localSdp,
          ...(projectSlug ? { project_slug: projectSlug } : {}),
          ...(sessionId ? { mpa_session_id: sessionId } : {}),
          mode,
        }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      const result = await response.json() as { session_id?: string; sdp?: string };
      if (!result.session_id || !result.sdp) throw new Error("خدمة GPT-Live رجّعت إجابة WebRTC غير مكتملة.");

      await peer.setRemoteDescription({ type: "answer", sdp: result.sdp });
      setActivity("تم فتح جلسة GPT-Live بصوت ليلى.");
    } catch (err) {
      if (peerRef.current === peer) peerRef.current = null;
      peer?.close();
      microphone?.getTracks().forEach((track) => track.stop());
      if (microphoneRef.current === microphone) microphoneRef.current = null;
      channelRef.current?.close();
      channelRef.current = null;
      setPhase("idle");
      setError(err instanceof Error ? err.message : "تعذر تشغيل الصوت.");
    }
  };

  const toggleMute = () => {
    const nextMuted = !muted;
    microphoneRef.current?.getAudioTracks().forEach((track) => {
      track.enabled = !nextMuted;
    });
    setMuted(nextMuted);
  };

  if (authStatus === "checking") {
    return <main className="center-screen"><section className="panel">بجهّز جلسة M_P_A…</section></main>;
  }

  if (authStatus === "guest") {
    return (
      <main className="center-screen">
        <form className="login panel" onSubmit={login}>
          <div className="brand-mark">M</div>
          <p className="eyebrow">M_P_A · GPT-LIVE</p>
          <h1>دخول المساعد الصوتي</h1>
          <p className="muted">سجّلي الدخول لفتح جلسة صوت خاصة.</p>
          <label htmlFor="voice-owner-password">كلمة مرور المالك</label>
          <input
            id="voice-owner-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
          <button className="primary" type="submit" disabled={loginBusy}>
            {loginBusy ? "جاري الدخول…" : "تسجيل الدخول"}
          </button>
          {error && <p className="error">{error}</p>}
        </form>
      </main>
    );
  }

  return (
    <main className="center-screen" style={{ padding: 20 }}>
      <section
        className="panel"
        style={{
          width: "min(760px, 100%)",
          padding: "clamp(22px, 5vw, 44px)",
          display: "grid",
          gap: 22,
        }}
      >
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
          <div>
            <p className="eyebrow">M_P_A · NATIVE GPT-LIVE</p>
            <h1 style={{ margin: "6px 0" }}>ليلى</h1>
            <p className="muted" style={{ margin: 0 }}>صوت Yomna المصري · GPT-Live 1.2 · Hermes tools</p>
          </div>
          <span
            aria-label={phase}
            style={{
              width: 12,
              height: 12,
              borderRadius: "50%",
              background: phase === "connected" || phase === "working" ? "#16a34a" : phase === "connecting" ? "#d97706" : "#94a3b8",
              flex: "0 0 auto",
            }}
          />
        </header>

        <div style={{ borderRadius: 18, padding: 18, background: "var(--panel-muted, rgba(127,127,127,.08))" }}>
          <p style={{ margin: 0, fontWeight: 600 }}>{activity}</p>
          {projectSlug && <p className="muted" style={{ margin: "8px 0 0" }}>المشروع المحدد: {projectSlug}</p>}
        </div>

        <div aria-live="polite" style={{ display: "grid", gap: 12, minHeight: 140, maxHeight: 320, overflowY: "auto" }}>
          {captions.map((caption) => (
            <article key={caption.id} style={{ justifySelf: caption.role === "user" ? "end" : "start", maxWidth: "92%" }}>
              <small className="muted">{caption.role === "user" ? "أنت" : "ليلى"}</small>
              <p style={{ margin: "4px 0 0", whiteSpace: "pre-wrap" }}>{caption.text}</p>
            </article>
          ))}
          {userCaption && (
            <article style={{ justifySelf: "end", maxWidth: "92%" }}>
              <small className="muted">أنت · مباشر</small>
              <p style={{ margin: "4px 0 0", whiteSpace: "pre-wrap" }}>{userCaption}</p>
            </article>
          )}
          {assistantCaption && (
            <article style={{ justifySelf: "start", maxWidth: "92%" }}>
              <small className="muted">ليلى · مباشر</small>
              <p style={{ margin: "4px 0 0", whiteSpace: "pre-wrap" }}>{assistantCaption}</p>
            </article>
          )}
          {!captions.length && !userCaption && !assistantCaption && (
            <p className="muted" style={{ textAlign: "center", alignSelf: "center" }}>
              المحادثة هتظهر هنا كنص أثناء الكلام.
            </p>
          )}
        </div>

        <audio ref={audioRef} autoPlay playsInline controls style={{ width: "100%" }} />

        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: 10 }}>
          {phase === "idle" ? (
            <button className="primary" type="button" onClick={() => void startSession()}>
              ابدأ المحادثة
            </button>
          ) : (
            <>
              <button className="ghost" type="button" onClick={toggleMute}>
                {muted ? "تشغيل الميكروفون" : "كتم الميكروفون"}
              </button>
              <button className="primary" type="button" onClick={() => void stopSession()}>
                إنهاء الجلسة
              </button>
            </>
          )}
          {onOpenFullDashboard && (
            <button className="ghost" type="button" onClick={onOpenFullDashboard}>
              لوحة التحكم
            </button>
          )}
        </div>

        {error && <p className="error" role="alert">{error}</p>}
        <p className="muted" style={{ margin: 0, textAlign: "center", fontSize: 12 }}>
          ليلى تستخدم Hermes للبحث والذاكرة والمهام وMCP من خلال صلاحيات M_P_A.
        </p>
      </section>
    </main>
  );
}
