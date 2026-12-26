import { useState } from "react";

type NodeTone = "blue" | "violet" | "cyan" | "green" | "amber";
type SystemStatus = {
  overall: string;
  checked_at: string;
  services: Record<string, string>;
  inference: { provider: string; model?: string; ready: boolean };
  github: { app_ready: boolean };
  realtime: { ready: boolean; model: string };
  voice: { ready: boolean; provider: string; model?: string; voice?: string; stt_ready: boolean; tts_ready: boolean; service_status: string };
  worker: { concurrency: number };
};
type AgentNode = {
  id: string;
  x: number;
  y: number;
  title: string;
  sub: string;
  tone: NodeTone;
  state: string;
  detail: string;
};

const nodes: AgentNode[] = [
  { id: "hermes", x: 500, y: 62, title: "HERMES AGENT", sub: "Reasoning · memory · orchestration", tone: "blue", state: "Primary agent", detail: "The primary personal agent. It plans work, chooses skills and MCP tools, uses project memory, and delegates durable coding tasks." },
  { id: "bridge", x: 150, y: 190, title: "M_P_A MCP", sub: "Policy · projects · tasks", tone: "violet", state: "Internal gateway", detail: "Authenticated tool gateway for project registry, scoped memory, durable task lifecycle, and safe tool execution." },
  { id: "exa", x: 385, y: 190, title: "EXA SEARCH", sub: "Semantic web + code search", tone: "cyan", state: "Hosted research provider", detail: "Semantic discovery and page fetching for current documentation, repositories, technical comparisons, and source discovery." },
  { id: "firecrawl", x: 615, y: 190, title: "FIRECRAWL", sub: "Search · scrape · parse", tone: "cyan", state: "Hosted research provider", detail: "Search and extract public pages into clean content. Bounded crawling is used within provider limits." },
  { id: "browser", x: 850, y: 190, title: "PLAYWRIGHT", sub: "Real browser · JS pages", tone: "cyan", state: "Isolated browser", detail: "Used for dynamic sites, browser interaction, and end-to-end tests. It is not the default tool for ordinary documentation fetches." },
  { id: "memory", x: 150, y: 365, title: "PROJECT MEMORY", sub: "Postgres · isolated scopes", tone: "green", state: "Durable context", detail: "Project-scoped decisions, constraints, architecture, and verified findings. Secrets and unrelated project context are excluded." },
  { id: "DBOS", x: 385, y: 365, title: "DBOS", sub: "Durable task orchestration", tone: "amber", state: "Workflow engine", detail: "Persists workflow checkpoints, retries, heartbeats, cancellation, and recovery across worker restarts." },
  { id: "openhands", x: 615, y: 365, title: "OPENHANDS", sub: "Code · debug · test", tone: "green", state: "Isolated coding runtime", detail: "Executes coding work in isolated Git worktrees/containers, runs tests, and returns reviewable artifacts." },
  { id: "realtime", x: 850, y: 365, title: "GPT-LIVE + HERMES", sub: "WebRTC · Yomna · sideband delegation", tone: "blue", state: "Primary live voice channel", detail: "Native GPT-Live 1.2 handles full-duplex Egyptian Arabic speech with the Yomna feminine voice. A trusted server-side sideband connection delegates research, project memory, MCP and coding tasks to Hermes. The permanent OpenAI key never reaches the browser." },
  { id: "openrouter", x: 125, y: 535, title: "OPENROUTER", sub: "Free-only model routing", tone: "violet", state: "Selected inference gateway", detail: "Hermes and OpenHands use Particle-1 free. No alternate-model fallback is configured; the worker fails closed if this free endpoint is unavailable." },
  { id: "helmet", x: 375, y: 535, title: "HERMES HELMET", sub: "Issue intake · review · repair", tone: "amber", state: "Installed · activation pending", detail: "Hermes Helmet 1.1.4 and its six skills are installed. Autonomous issue execution still requires a separate worker GitHub identity and OpenRouter credentials." },
  { id: "github", x: 625, y: 535, title: "GITHUB PR BROKER", sub: "App token · branch · PR", tone: "green", state: "Implemented · credentials pending", detail: "The task worker can use a short-lived, repository-scoped GitHub App token to publish an isolated task result as a branch and pull request. It never merges." },
  { id: "factory", x: 875, y: 535, title: "AGENTIC FACTORY", sub: "Downloaded · research only", tone: "amber", state: "Alternative not active", detail: "The open-source Rust Agentic Software Factory was downloaded and reviewed as an alternative. It is not running alongside DBOS/Hermes Helmet to avoid duplicate orchestration on the small host." },
];

const edges: [string, string][] = [
  ["hermes", "bridge"], ["hermes", "exa"], ["hermes", "firecrawl"], ["hermes", "browser"], ["hermes", "openrouter"],
  ["bridge", "memory"], ["bridge", "DBOS"], ["hermes", "realtime"],
  ["DBOS", "openhands"], ["DBOS", "helmet"], ["openhands", "github"], ["helmet", "github"],
];
const byId = Object.fromEntries(nodes.map((node) => [node.id, node]));

export default function ArchitectureMap({ status }: { status: SystemStatus | null }) {
  const [selected, setSelected] = useState("hermes");
  const active = byId[selected];

  const serviceMap: Record<string, string | undefined> = {
    hermes: status?.services.hermes,
    bridge: status?.services.mcp_bridge,
    memory: status?.services.postgresql,
    DBOS: status?.services.task_worker,
    openhands: status?.services.openhands,
  };
  let liveState = active.state;
  if (!status) liveState = "Waiting for health probe";
  else if (active.id === "openrouter") liveState = status.inference.ready ? "ready · " + (status.inference.model || "Particle-1") : "OpenRouter key missing";
  else if (active.id === "github") liveState = status.github.app_ready ? "ready" : "GitHub App credentials missing";
  else if (active.id === "realtime") liveState = status.voice.ready ? "ready · " + status.voice.provider + " · " + (status.voice.voice || "Yomna") : "OpenAI API key missing";
  else if (serviceMap[active.id]) liveState = serviceMap[active.id] as string;

  const healthItems: [string, string][] = [
    ["Control Plane", status?.services.control_plane || "checking"],
    ["PostgreSQL", status?.services.postgresql || "checking"],
    ["DBOS Worker", status?.services.task_worker || "checking"],
    ["Hermes", status?.services.hermes || "checking"],
    ["OpenHands", status?.services.openhands || "checking"],
    ["MCP Bridge", status?.services.mcp_bridge || "checking"],
    ["OpenRouter", status ? (status.inference.ready ? "ready" : "key missing") : "checking"],
    ["GitHub App", status ? (status.github.app_ready ? "ready" : "setup required") : "checking"],
    ["GPT-Live 1.2 voice", status ? (status.voice.ready ? "ready · " + (status.voice.voice || "Yomna") : "OpenAI key required") : "checking"],
    ["ElevenLabs (optional)", status ? (status.realtime.ready ? "ready" : "not configured") : "checking"],
  ];
  const healthTone = (value: string) =>
    value === "ok" || value === "ready" ? "health-ok" :
    value === "unavailable" ? "health-down" : "health-warn";

  return (
    <section className="panel architecture-panel">
      <div className="architecture-head">
        <div>
          <p className="eyebrow">HTML5 · SVG · INTERACTIVE 2D TOPOLOGY</p>
          <h2>Agent command map</h2>
          <p className="muted">Select a component to inspect its role, model route, and execution boundary.</p>
        </div>
        <span className={"map-legend " + (status?.overall === "healthy" ? "health-ok" : "health-warn")}>
          <i /> {status?.overall || "checking"} · {status ? "updated " + new Date(status.checked_at).toLocaleTimeString() : "waiting for status"}
        </span>
      </div>
      <div className="system-health-strip" aria-live="polite">
        {healthItems.map(([label, value]) => (
          <div className="system-health-item" key={label}>
            <span className={"health-dot " + healthTone(value)} />
            <strong>{label}</strong>
            <small>{value}</small>
          </div>
        ))}
      </div>
      <div className="architecture-canvas" role="group" aria-label="Interactive two-dimensional agent architecture">
        <svg viewBox="0 0 1000 610" preserveAspectRatio="xMidYMid meet">
          <defs>
            <filter id="nodeGlow"><feGaussianBlur stdDeviation="5" result="blur" /><feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
          </defs>
          {edges.map(([from, to]) => {
            const a = byId[from], b = byId[to];
            const startY = a.y + 27;
            const endY = b.y - 27;
            const path = "M " + a.x + " " + startY + " C " + a.x + " " + ((startY + endY) / 2) + ", " + b.x + " " + ((startY + endY) / 2) + ", " + b.x + " " + endY;
            return <g key={from + to}>
              <path className="map-route" d={path} />
              <circle r="3.5" fill="#7da8ff" filter="url(#nodeGlow)">
                <animateMotion dur="3.8s" repeatCount="indefinite" path={path} />
              </circle>
            </g>;
          })}
          {nodes.map((node) => (
            <g
              key={node.id}
              className={"map-node " + node.tone + (selected === node.id ? " selected" : "") + (node.id === "factory" ? " inactive" : "")}
              transform={"translate(" + node.x + "," + node.y + ")"}
              role="button"
              tabIndex={0}
              aria-label={node.title + ": " + node.detail}
              aria-pressed={selected === node.id}
              onClick={() => setSelected(node.id)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  setSelected(node.id);
                }
              }}
            >
              <rect x="-104" y="-25" width="208" height="52" rx="13" />
              <circle cx="-86" cy="1" r="4" />
              <text x="-72" y="-3" className="node-title">{node.title}</text>
              <text x="-72" y="13" className="node-sub">{node.sub}</text>
            </g>
          ))}
        </svg>
      </div>
      <div className="node-inspector" aria-live="polite">
        <div className="node-inspector-heading">
          <span className={"integration-dot tone-" + active.tone} />
          <strong>{active.title}</strong>
          <small>{liveState}</small>
        </div>
        <p>{active.detail}</p>
      </div>
      <div className="integration-grid">
        <div><span className="integration-dot configured" /><strong>OpenRouter</strong><small>Free-only inference; key required</small></div>
        <div><span className="integration-dot configured" /><strong>Hermes Helmet</strong><small>Issue, review, and repair skills installed</small></div>
        <div><span className="integration-dot configured" /><strong>GitHub App</strong><small>Scoped token broker; credentials pending</small></div>
        <div><span className="integration-dot configured" /><strong>DBOS</strong><small>Durable PostgreSQL workflows</small></div>
        <div><span className="integration-dot configured" /><strong>OpenHands</strong><small>Isolated coding runtime</small></div>
        <div><span className="integration-dot configured" /><strong>PostgreSQL</strong><small>Project memory and task history</small></div>
        <div><span className="integration-dot configured" /><strong>Exa + Firecrawl</strong><small>Research and crawling providers</small></div>
        <div><span className="integration-dot optional" /><strong>Agentic Factory</strong><small>Downloaded for evaluation, not active</small></div>
      </div>
      <p className="map-footnote">Service health is probed every 20 seconds through the authenticated Control Plane. OpenRouter and GitHub App readiness reflect credential presence only, not a successful model call or a live GitHub write test. The optional Agentic Factory clone is not part of the running execution path.</p>
    </section>
  );
}
