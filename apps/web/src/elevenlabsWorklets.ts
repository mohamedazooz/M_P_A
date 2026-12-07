export function getElevenLabsWorkletPaths(): {
  rawAudioProcessor: string;
  audioConcatProcessor: string;
} {
  const rawBase = import.meta.env.BASE_URL || "/";
  const base = rawBase.endsWith("/") ? rawBase : `${rawBase}/`;
  return {
    rawAudioProcessor: `${base}vendor/elevenlabs/rawAudioProcessor.js`,
    audioConcatProcessor: `${base}vendor/elevenlabs/audioConcatProcessor.js`,
  };
}
