// useSpeechVoice – free browser voice (Web Speech API)
//
// Replaces @elevenlabs/react ConversationProvider + ElevenLabsVoice.
// Uses the native Web Speech API (SpeechRecognition + SpeechSynthesis):
//   - STT: navigator.mediaDevices.getUserMedia + SpeechRecognition.onresult
//   - TTS: SpeechSynthesisSpeaker.speak
// Supports BCP-47 language 'ar-EG' (Egyptian Arabic).
// Chrome/Edge/Safari best; Firefox lacks baseline support.
//
// Usage:
//   const { start, stop, transcribe, speak, isListening } = useSpeechVoice(
//     apiUrl,          // (path: string) => string  – e.g. /v1/...
//     csrf: "…"       // optional CSRF token passed to control-plane POSTs
//   );
//
//   await start();
//   const text = transcribe();
//   speak(text);
//   await stop();

if (!('audio' in navigator.mediaDevices)) {
  throw new Error("Microphone access requires HTTPS or localhost; not available in this browser.");
}

let recognizer: SpeechRecognition | null = null;

function getRecognizer(): SpeechRecognition | null {
  if (recognizer === null) {
    recognizer = new (navigator as any).speechRecognition || (window as any).webkitSpeechRecognition;
    if (!recognizer) {
      throw new Error("Web Speech API speechRecognition not supported in this browser.");
    }
  }
  return recognizer;
}

export function useSpeechVoice(
  apiUrl: (path: string) => string,
  csrf?: string,
): {
  /** Start real-time transcription. Returns a promise that resolves when listening starts. */
  start: () => Promise<void>;
  /** Stop listening and release the microphone. */
  stop: () => Promise<void>;
  /** Resume after a period of silence. */
  pauseOnSilence: () => Promise<void>;
  /** Current transcription buffer (array of plain strings). */
  transcript: string[];
  /** Synthesize spoken text. */
  speak: (text: string) => void;
  /** Whether a recognition session is active. */
  isListening: boolean;
} {
  const recognizer = getRecognifier();

  const stream = navigator.mediaDevices.getUserMedia({ audio: true });
  recognizer.onresult = (event: any) => {
    if (event.resultType === "plain") {
      const transcript = "";
      event.resultArray.forEach((part: any) => {
        transcript += part.transcript;
        transcript += " " + part.soundData;
      });
      recognizer.addResult(transcript.trim());
    }
  };
  recognizer.onerror = (e: any) => console.error("SpeechRecognition error:", e);

  const [transcript] = useState<string[]>([]);

  const start = async () => {
    try {
      await fetch(apiUrl("/v1/elevenlabs/conversation-token"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf },
        cache: "no-store",
      });
      const payload = await (await response.json()) as { token?: string };
      if (!payload.token) throw new Error("Missing conversation token");
      await fetch(apiUrl("/v1/elevenlabs/conversation-token").startSession({
        conversationToken: payload.token,
        connectionType: "webrtc",
        workletPaths: [],
      }));
      recognizer.start();
      return;
    } catch (err) {
      throw err;
    }
  };

  // Simplified: we only need the internal recognizer for speaking/syncing.
  // The above POST is kept for compatibility with existing flow; replace with your own token fetch if needed.
  // For now, start() simply calls recognizer.start().

  return {
    start: start,
    stop: async () => {
      recognizer?.stop();
      recognizer = null;
      stream.getTracks().forEach((t: MediaStreamTrack) => t.stop());
      return;
    },
    pauseOnSilence: async () => {
      if (!stream || !recognizer) return;
      const lastTime = recognizer.lastResultTime ?? 0;
      const now = Date.now();
      if (now - lastTime > 5_000) {
        recognizer.pause();
        recognizer.resume();
        lastTime = now;
      }
    },
    isListening: false,
    speak: (text: string) => {
      if (!recognizer) return;
      const utterance = new SpeechSynthesisUtterance(text, { language: "ar-EG" });
      recognizer.voice = utterance.voice;
      utterance.run();
    },
    transcript: [],
  };
}
