import { ConversationProvider, useConversation } from "@elevenlabs/react";
import { useEffect, useRef } from "react";
import { createVoiceClientTools } from "./lib/voiceTools";
import { getElevenLabsWorkletPaths } from "./elevenlabsWorklets";

type TranscriptRole = "user" | "assistant";

type Props = {
  csrf: string;
  apiUrl: (path: string) => string;
  onStatusChange: (status: string) => void;
  onError: (message: string) => void;
  onStop: () => void;
  onTranscript: (role: TranscriptRole, text: string, correctionOf?: string) => void;
};

async function responseError(response: Response): Promise<string> {
  try {
    const body = await response.json() as { detail?: string; error?: string };
    return body.detail || body.error || response.statusText || "Request failed";
  } catch {
    return response.statusText || "Request failed";
  }
}

function VoiceSession(props: Props) {
  const propsRef = useRef(props);
  propsRef.current = props;

  const workletPaths = getElevenLabsWorkletPaths();
  const callControlPlane = async (method: string, path: string, body?: unknown) => {
    const headers: Record<string, string> = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (method !== "GET" && propsRef.current.csrf) headers["X-CSRF-Token"] = propsRef.current.csrf;
    const res = await fetch(propsRef.current.apiUrl(path), {
      method,
      credentials: "same-origin",
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    if (!res.ok) throw new Error(text || `HTTP ${res.status}`);
    return text ? JSON.parse(text) : { ok: true };
  };

  const clientTools = createVoiceClientTools(callControlPlane);

  const conversation = useConversation({
    clientTools,
    workletPaths,
    onConnect: () => propsRef.current.onStatusChange("elevenlabs_connected"),
    onDisconnect: () => {
      propsRef.current.onStatusChange("off");
      propsRef.current.onStop();
    },
    onError: (message) => {
      propsRef.current.onError("ElevenLabs voice: " + String(message));
    },
    onMessage: (event) => {
      const item = event as unknown as Record<string, unknown>;
      if (item.type === "user_transcript") {
        const event = item.user_transcription_event as Record<string, unknown> | undefined;
        if (typeof event?.user_transcript === "string") {
          propsRef.current.onTranscript("user", event.user_transcript);
        }
      } else if (item.type === "agent_response") {
        const event = item.agent_response_event as Record<string, unknown> | undefined;
        if (typeof event?.agent_response === "string") {
          propsRef.current.onTranscript("assistant", event.agent_response);
        }
      } else if (item.type === "agent_response_correction") {
        const event = item.agent_response_correction_event as Record<string, unknown> | undefined;
        if (
          typeof event?.original_agent_response === "string"
          && typeof event.corrected_agent_response === "string"
        ) {
          propsRef.current.onTranscript(
            "assistant",
            event.corrected_agent_response,
            event.original_agent_response,
          );
        }
      }
    },
  });

  const conversationRef = useRef(conversation);
  conversationRef.current = conversation;

  useEffect(() => {
    let disposed = false;

    const connect = async () => {
      try {
        propsRef.current.onStatusChange("authorizing");
        const response = await fetch(
          props.apiUrl("/v1/elevenlabs/conversation-token"),
          {
            method: "POST",
            credentials: "same-origin",
            headers: { "X-CSRF-Token": props.csrf },
            cache: "no-store",
          },
        );
        if (!response.ok) throw new Error(await responseError(response));

        const payload = await response.json() as { token?: string };
        if (!payload.token) throw new Error("ElevenLabs did not return a conversation token.");
        if (disposed) return;

        propsRef.current.onStatusChange("connecting");
        await conversationRef.current.startSession({
          conversationToken: payload.token,
          connectionType: "webrtc",
          workletPaths,
        });
      } catch (error) {
        if (disposed) return;
        propsRef.current.onError(
          error instanceof Error ? error.message : "Unable to start ElevenLabs voice.",
        );
        propsRef.current.onStatusChange("off");
        propsRef.current.onStop();
      }
    };

    void connect();
    return () => {
      disposed = true;
      void conversationRef.current.endSession();
    };
  }, [props.apiUrl, props.csrf]);

  return null;
}

export default function ElevenLabsVoice(props: Props) {
  return (
    <ConversationProvider>
      <VoiceSession {...props} />
    </ConversationProvider>
  );
}
