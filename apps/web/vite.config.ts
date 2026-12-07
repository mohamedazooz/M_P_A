import fs from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const ELEVENLABS_WORKLETS = [
  "rawAudioProcessor.js",
  "audioConcatProcessor.js",
  "scribeAudioProcessor.js",
] as const;

function selfHostElevenLabsWorklets(): Plugin {
  const workletsDir = path.resolve(
    import.meta.dirname,
    "node_modules/@elevenlabs/client/worklets",
  );
  const routePrefix = "vendor/elevenlabs/";

  return {
    name: "self-host-elevenlabs-worklets",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const cleanPath = (req.url || "").split("?")[0];
        const idx = cleanPath.indexOf(`/${routePrefix}`);
        if (idx === -1) return next();
        const fileName = cleanPath.slice(idx + routePrefix.length + 1);
        if (!ELEVENLABS_WORKLETS.includes(fileName as (typeof ELEVENLABS_WORKLETS)[number])) {
          return next();
        }
        const filePath = path.join(workletsDir, fileName);
        if (!fs.existsSync(filePath)) return next();
        res.setHeader("Content-Type", "application/javascript; charset=utf-8");
        res.setHeader("Cache-Control", "no-cache");
        res.end(fs.readFileSync(filePath));
      });
    },
    generateBundle() {
      for (const fileName of ELEVENLABS_WORKLETS) {
        const filePath = path.join(workletsDir, fileName);
        if (!fs.existsSync(filePath)) {
          throw new Error(`Missing ElevenLabs worklet asset: ${filePath}`);
        }
        this.emitFile({
          type: "asset",
          fileName: `${routePrefix}${fileName}`,
          source: fs.readFileSync(filePath, "utf8"),
        });
      }
    },
  };
}

export default defineConfig({
  base: process.env.VITE_BASE_PATH || "/",
  plugins: [react(), selfHostElevenLabsWorklets()],
  server: {
    proxy: {
      "/v1": "http://127.0.0.1:8080",
      "/healthz": "http://127.0.0.1:8080",
    },
  },
});
