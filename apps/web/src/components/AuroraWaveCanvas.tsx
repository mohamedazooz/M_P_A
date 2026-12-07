import { useEffect, useRef } from "react";

export type VoiceVisualMode = "idle" | "listening" | "speaking" | "thinking";

interface AuroraWaveCanvasProps {
  mode: VoiceVisualMode;
  level?: number;
}

const WAVE_LAYERS = [
  { color: "rgba(0, 229, 255, 0.72)", glow: "#00e5ff", freq: 2.1, amp: 1.0, speed: 1.4, phase: 0.0 },
  { color: "rgba(155, 44, 255, 0.78)", glow: "#9b2cff", freq: 1.7, amp: 1.15, speed: -1.1, phase: 1.2 },
  { color: "rgba(255, 59, 154, 0.68)", glow: "#ff3b9a", freq: 2.6, amp: 0.85, speed: 1.8, phase: 2.4 },
  { color: "rgba(93, 183, 255, 0.85)", glow: "#5db7ff", freq: 1.4, amp: 0.92, speed: -0.9, phase: 3.7 },
  { color: "rgba(223, 242, 255, 0.62)", glow: "#dff2ff", freq: 3.1, amp: 0.55, speed: 2.1, phase: 5.0 },
];

export function AuroraWaveCanvas({ mode, level = 0 }: AuroraWaveCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const modeRef = useRef<VoiceVisualMode>(mode);
  const levelRef = useRef<number>(level);
  modeRef.current = mode;
  levelRef.current = level;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    let time = 0;
    let smoothAmp = 0.22;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener("resize", resize);

    const draw = () => {
      const width = canvas.clientWidth || 360;
      const height = canvas.clientHeight || 300;
      const cx = width / 2;
      const orbY = height * 0.34;
      const waveY = height * 0.66;

      const curMode = modeRef.current;
      const targetAmp =
        curMode === "speaking"
          ? 0.68 + Math.min(0.32, levelRef.current * 0.6)
          : curMode === "listening"
            ? 0.48 + Math.min(0.35, levelRef.current * 0.7)
            : curMode === "thinking"
              ? 0.55
              : 0.2;
      smoothAmp += (targetAmp - smoothAmp) * 0.08;
      time += curMode === "idle" ? 0.018 : curMode === "thinking" ? 0.036 : 0.032;

      ctx.clearRect(0, 0, width, height);

      // Ambient navy halo behind the 3D orb
      const haloRadius = Math.min(width, height) * 0.42;
      const halo = ctx.createRadialGradient(cx, orbY, 6, cx, orbY, haloRadius);
      halo.addColorStop(0, curMode === "speaking" ? "rgba(47, 124, 255, 0.34)" : "rgba(28, 48, 71, 0.48)");
      halo.addColorStop(0.55, "rgba(15, 25, 32, 0.22)");
      halo.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, orbY, haloRadius, 0, Math.PI * 2);
      ctx.fill();

      // 3D Glassmorphic Luminous Orb (Dribbble reference)
      const orbR = Math.min(width, height) * (0.17 + smoothAmp * 0.028);
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, orbY, orbR, 0, Math.PI * 2);
      ctx.clip();

      const orbBase = ctx.createRadialGradient(cx - orbR * 0.28, orbY - orbR * 0.3, orbR * 0.08, cx, orbY, orbR);
      orbBase.addColorStop(0, "rgba(223, 242, 255, 0.92)");
      orbBase.addColorStop(0.32, "rgba(93, 183, 255, 0.65)");
      orbBase.addColorStop(0.7, "rgba(29, 99, 255, 0.42)");
      orbBase.addColorStop(1, "rgba(10, 20, 42, 0.88)");
      ctx.fillStyle = orbBase;
      ctx.fillRect(cx - orbR, orbY - orbR, orbR * 2, orbR * 2);

      // Internal rotating plasma silk ribbons
      ctx.globalCompositeOperation = "lighter";
      for (let i = 0; i < 3; i++) {
        const angle = time * (0.7 + i * 0.35) + i * 2.1;
        const rx = cx + Math.cos(angle) * orbR * 0.25;
        const ry = orbY + Math.sin(angle * 1.2) * orbR * 0.25;
        const ribbon = ctx.createRadialGradient(rx, ry, 2, rx, ry, orbR * 0.85);
        ribbon.addColorStop(0, i === 0 ? "rgba(0, 229, 255, 0.55)" : i === 1 ? "rgba(155, 44, 255, 0.45)" : "rgba(223, 242, 255, 0.48)");
        ribbon.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.fillStyle = ribbon;
        ctx.beginPath();
        ctx.arc(rx, ry, orbR * 0.85, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      // Razor-sharp glowing orb rim highlight
      ctx.save();
      ctx.strokeStyle = "rgba(223, 242, 255, 0.72)";
      ctx.lineWidth = 1.5;
      ctx.shadowColor = "#5db7ff";
      ctx.shadowBlur = 18;
      ctx.beginPath();
      ctx.arc(cx, orbY, orbR, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Multi-layered Siri-style Cyan/Purple/Magenta Aurora Wave
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      const maxWaveH = Math.min(82, height * 0.24) * smoothAmp;

      for (const layer of WAVE_LAYERS) {
        ctx.beginPath();
        const step = 4;
        for (let x = 0; x <= width; x += step) {
          const nx = x / width;
          const envelope = Math.pow(Math.sin(nx * Math.PI), 2.1);
          const yOffset =
            Math.sin(nx * Math.PI * layer.freq * 2 + time * layer.speed + layer.phase) *
            Math.cos(nx * Math.PI * 1.3 - time * 0.7) *
            maxWaveH *
            layer.amp *
            envelope;
          const y = waveY - Math.abs(yOffset) * 0.75 + yOffset * 0.45;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.lineTo(width, waveY);
        ctx.lineTo(0, waveY);
        ctx.closePath();

        const grad = ctx.createLinearGradient(0, waveY - maxWaveH, 0, waveY + maxWaveH * 0.8);
        grad.addColorStop(0, layer.color);
        grad.addColorStop(0.55, layer.color.replace(/0\.\d+\)$/, "0.28)"));
        grad.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.fillStyle = grad;
        ctx.shadowColor = layer.glow;
        ctx.shadowBlur = 16;
        ctx.fill();

        // Soft downward reflection (matching the uploaded aurora wave image)
        ctx.beginPath();
        for (let x = 0; x <= width; x += step) {
          const nx = x / width;
          const envelope = Math.pow(Math.sin(nx * Math.PI), 2.1);
          const yOffset =
            Math.sin(nx * Math.PI * layer.freq * 2 + time * layer.speed + layer.phase) *
            Math.cos(nx * Math.PI * 1.3 - time * 0.7) *
            maxWaveH *
            layer.amp *
            envelope *
            0.55;
          const y = waveY + Math.abs(yOffset) * 0.8;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.lineTo(width, waveY);
        ctx.lineTo(0, waveY);
        ctx.closePath();
        ctx.fillStyle = layer.color.replace(/0\.\d+\)$/, "0.18)");
        ctx.shadowBlur = 8;
        ctx.fill();
      }

      // Crisp horizon light line
      const lineGrad = ctx.createLinearGradient(0, waveY, width, waveY);
      lineGrad.addColorStop(0, "rgba(155, 44, 255, 0.2)");
      lineGrad.addColorStop(0.35, "rgba(0, 229, 255, 0.85)");
      lineGrad.addColorStop(0.5, "rgba(223, 242, 255, 0.95)");
      lineGrad.addColorStop(0.65, "rgba(155, 44, 255, 0.85)");
      lineGrad.addColorStop(1, "rgba(0, 229, 255, 0.2)");
      ctx.strokeStyle = lineGrad;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(0, waveY);
      ctx.lineTo(width, waveY);
      ctx.stroke();

      ctx.restore();

      rafId = window.requestAnimationFrame(draw);
    };

    rafId = window.requestAnimationFrame(draw);
    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
    };
  }, []);

  return <canvas ref={canvasRef} className="aurora-canvas" aria-hidden="true" />;
}
