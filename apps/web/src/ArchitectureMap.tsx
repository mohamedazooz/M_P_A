import { useState } from "react";

type NodeTone = "blue" | "violet" | "cyan" | "green" | "amber";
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
  { id: "hermes", x: 500, y: 62, title: "HERMES AGENT", sub: "Reasoning · memory · orchestration", tone: "blue", state: "Primary agent", detail: "The primary personal agent. It plans work, chooses MCP tools, uses project memory, and delegates durable coding tasks." },
  { id: "bridge", x: 150, y: 190, title: "M_P_A MCP", sub: "Policy · projects · tasks", tone: "violet", state: "Internal gateway", detail: "Authenticated tool gateway for project registry, scoped memory, durable task lifecycle, and safe tool execution." },
  { id: "exa", x: 385, y: 190, title: "EXA SEARCH", sub: "Semantic web + code search", tone: "cyan", state: "Hosted · keyless limits", detail: "Semantic discovery and page fetching for current documentation, repositories, technical comparisons, and source discovery." },
  { id: "firecrawl", x: 615, y: 190, title: "FIRECRAWL", sub: "Search · scrape · parse", tone: "cyan", state: "Hosted · keyless tools", detail: "Search and extract public pages into clean content. Broader recursive crawl, map, and agent features require a configured account." },
  { id: "browser", x: 850, y: 190, title: "PLAYWRIGHT", sub: "Real browser · JS pages", tone: "cyan", state: "Isolated browser", detail: "Used for dynamic sites, browser interaction, and end-to-end tests. It is not the default tool for ordinary documentation fetches." },
  { id: "memory", x: 150, y: 365, title: "PROJECT MEMORY", sub: "Postgres · isolated scopes", tone: "green", state: "Durable context", detail: "Project-scoped decisions, constraints, architecture, and verified findings. Secrets and unrelated project context are excluded." },
  { id: "DBOS", x: 385, y: 365, title: "DBOS", sub: "Durable task orchestration", tone: "amber", state: "Workflow engine", detail: "Persists long-running workflows, retries, heartbeats, cancellation, and recovery across worker restarts." },
  { id: "openhands", x: 615, y: 365, title: "OPENHANDS", sub: "Code · debug · test", tone: "green", state: "Isolated coding runtime", detail: "Executes coding work in isolated worktrees/containers, runs tests, and returns reviewable artifacts. It cannot push or merge automatically." },
  { id: "realtime", x: 850, y: 365, title: "REALTIME VOICE", sub: "WebRTC · live tools", tone: "blue", state: "Browser voice path", detail: "The HTML5 interface connects through WebRTC using a short-lived client secret. Function calls route through authenticated application APIs." },
];

const edges: [string, string][] = [
  ["hermes", "bridge"], ["hermes", "exa"], ["hermes", "firecrawl"], ["hermes", "browser"],
  ["bridge", "memory"], ["bridge", "DBOS"], ["DBOS", "openhands"],
  ["bridge", "realtime"],
];
const byId = Object.fromEntries(nodes.map((node) => [node.id, node]));

export default function ArchitectureMap() {
  const [selected, setSelected] = useState("hermes");
  const active = byId[selected];

  return (
    <section className="panel architecture-panel">
      <div className="architecture-head">
        <div>
          <p className="eyebrow">HTML5 · SVG · INTERACTIVE 2D TOPOLOGY</p>
          <h2>Agent command map</h2>
          <p className="muted">Select a component to inspect its role and execution boundary.</p>
        </div>
        <span className="map-legend"><i /> configured route</span>
      </div>
      <div className="architecture-canvas" role="group" aria-label="Interactive two-dimensional agent architecture">
        <svg viewBox="0 0 1000 455" preserveAspectRatio="xMidYMid meet">
          <defs>
            <linearGradient id="routeGradient" x1="0" x2="1">
              <stop offset="0%" stopColor="#789bff" /><stop offset="100%" stopColor="#55d6bd" />
            </linearGradient>
            <filter id="nodeGlow"><feGaussianBlur stdDeviation="5" result="blur" /><feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
          </defs>
          {edges.map(([from, to]) => {
            const a = byId[from], b = byId[to];
            const startY = a.y + (from === "hermes" ? 26 : 25);
            const endY = b.y - 25;
            const path = `M ${a.x} ${startY} C ${a.x} ${(startY + endY) / 2}, ${b.x} ${(startY + endY) / 2}, ${b.x} ${endY}`;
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
              className={`map-node ${node.tone} ${selected === node.id ? "selected" : ""}`}
              transform={`translate(${node.x},${node.y})`}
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
          <span className={`integration-dot tone-${active.tone}`} />
          <strong>{active.title}</strong>
          <small>{active.state}</small>
        </div>
        <p>{active.detail}</p>
      </div>
      <div className="integration-grid">
        <div><span className="integration-dot configured" /><strong>MCP Bridge</strong><small>Authenticated project and task tools</small></div>
        <div><span className="integration-dot configured" /><strong>Exa</strong><small>Semantic search and page fetch</small></div>
        <div><span className="integration-dot configured" /><strong>Firecrawl</strong><small>Search, scrape, parse endpoint</small></div>
        <div><span className="integration-dot configured" /><strong>Playwright</strong><small>Isolated browser MCP</small></div>
        <div><span className="integration-dot optional" /><strong>Intiligence</strong><small>Optional evidence registry; not required for web search</small></div>
        <div><span className="integration-dot configured" /><strong>PostgreSQL</strong><small>Project memory and task history</small></div>
        <div><span className="integration-dot configured" /><strong>DBOS</strong><small>Durable task workflow</small></div>
        <div><span className="integration-dot configured" /><strong>OpenHands</strong><small>Isolated code and test execution</small></div>
        <div><span className="integration-dot configured" /><strong>Realtime</strong><small>Browser WebRTC voice and tool calls</small></div>
      </div>
      <p className="map-footnote">Markers show configured integrations, not verified live health. The connection and task panels below show actual session events.</p>
    </section>
  );
}
