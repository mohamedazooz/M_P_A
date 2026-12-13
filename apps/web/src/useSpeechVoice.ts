// useSpeechVoice – free browser voice (Web Speech API)
//
// Uses the native Web Speech API (SpeechRecognition + SpeechSynthesis):
//   - STT: SpeechRecognition (Chrome/Edge/Safari; Firefox unsupported)
//   - TTS: window.speechSynthesis.speak
// Supports BCP-47 language 'ar-EG' (Egyptian Arabic).
//
// Note: the live UI currently uses ElevenLabsVoice (server-minted token
// flow). This hook is the dependency-free fallback and is kept type-safe
// so the build stays green.

import { useCallback, useRef, useState } from "react";

interface WebSpeechRecognitionAlternative {
  transcript: string;
}

interface WebSpeechRecognitionResult {
  readonly isFinal: boolean;
  readonly length: number;
  [index: number]: WebSpeechRecognitionAlternative;
}

interface WebSpeechRecognitionEvent extends Event {
  readonly resultIndex: number;
  readonly results: WebSpeechRecognitionResult[];
}

interface WebSpeechRecognitionErrorEvent extends Event {
  readonly error: string;
}

interface WebSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: WebSpeechRecognitionEvent) => void) | null;
  onerror: ((event: WebSpeechRecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type WebSpeechRecognitionConstructor = new () => WebSpeechRecognition;

function getRecognitionConstructor(): WebSpeechRecognitionConstructor | null {
  const nav = window as Window & {
    SpeechRecognition?: WebSpeechRecognitionConstructor;
    webkitSpeechRecognition?: WebSpeechRecognitionConstructor;
  };
  return nav.SpeechRecognition ?? nav.webkitSpeechRecognition ?? null;
}

export function useSpeechVoice(
  _apiUrl: (path: string) => string,
  _csrf?: string,
): {
  start: () => Promise<void>;
  stop: () => Promise<void>;
  pauseOnSilence: () => Promise<void>;
  transcript: string[];
  speak: (text: string) => void;
  isListening: boolean;
} {
  const recognizerRef = useRef<WebSpeechRecognition | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const lastResultAtRef = useRef(0);
  const [transcript, setTranscript] = useState<string[]>([]);
  const [isListening, setIsListening] = useState(false);

  const start = useCallback(async () => {
    const Ctor = getRecognitionConstructor();
    if (!Ctor) {
      throw new Error("Web Speech recognition is not supported in this browser.");
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Microphone access requires HTTPS or localhost.");
    }

    streamRef.current = await navigator.mediaDevices.getUserMedia({ audio: true });

    const recognizer = new Ctor();
    recognizer.continuous = true;
    recognizer.interimResults = false;
    recognizer.lang = "ar-EG";
    recognizer.onresult = (event) => {
      lastResultAtRef.current = Date.now();
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal && result[0]?.transcript) {
          const text = result[0].transcript.trim();
          if (text) setTranscript((prev) => [...prev, text]);
        }
      }
    };
    recognizer.onerror = (event) => {
      console.error("SpeechRecognition error:", event.error);
    };
    recognizer.onend = () => setIsListening(false);

    recognizerRef.current = recognizer;
    lastResultAtRef.current = Date.now();
    recognizer.start();
    setIsListening(true);
  }, []);

  const stop = useCallback(async () => {
    recognizerRef.current?.stop();
    recognizerRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setIsListening(false);
  }, []);

  const pauseOnSilence = useCallback(async () => {
    const recognizer = recognizerRef.current;
    if (!recognizer || !isListening) return;
    if (Date.now() - lastResultAtRef.current > 5_000) {
      // SpeechRecognition has no pause/resume; cycle stop/start instead.
      recognizer.stop();
      recognizer.start();
      lastResultAtRef.current = Date.now();
    }
  }, [isListening]);

  const speak = useCallback((text: string) => {
    if (!("speechSynthesis" in window) || !text.trim()) return;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "ar-EG";
    window.speechSynthesis.speak(utterance);
  }, []);

  return {
    start,
    stop,
    pauseOnSilence,
    transcript,
    speak,
    isListening,
  };
}
