# Runtime and UI version review

Reviewed: 2026-11-29

| Component | Reviewed version / source | Adoption status |
|---|---|---|
| Hermes Agent | v0.23.4 stable release (23 Nov 2026) | Configured as the primary runtime; actual container startup and MCP discovery still require the local environment |
| OpenHands Software Agent SDK | v1.64.1 (25 Nov 2026) | Local SDK checkout is used by the task worker; record exact checkout commit before release |
| MCP | 2026-07-28 specification | M_P_A bridge, Exa, Firecrawl, and Playwright use Streamable HTTP; Exa/Firecrawl endpoints passed real tool-call smoke tests |
| Exa MCP | Hosted Streamable HTTP endpoint https://mcp.exa.ai/mcp | Keyless endpoint connected; web_search_exa and web_fetch_exa discovered; real search passed |
| Firecrawl MCP | Hosted Streamable HTTP endpoint https://mcp.firecrawl.dev/v2/mcp | Keyless endpoint connected; search, scrape, and parse discovered; real search and scrape passed |
| Playwright MCP | Microsoft official Playwright MCP package and server docs | Compose uses the official Microsoft container; pin an immutable digest after successful pull and runtime compatibility test |
| React | 19.3.1 | Installed; production build passed |
| Vite | 8.4.0 | Installed; production build passed |
| @vitejs/plugin-react | 6.3.0 | Installed; compatible Vite 8 production build passed |
| TypeScript | 5.9.3 | Last installable version in the configured npm registry; registry advertised 6.3.0 but installation returned ETARGET |
| Node.js | Local Node runtime supports Vite 8 | Production build passed locally and in the web image |

## UI visualization decision

The system topology uses native SVG inside the HTML5 application, animated SVG motion paths, and CSS grid. This is intentional: a service topology is a small vector graph, so SVG provides crisp scalable 2D rendering, keyboard/accessibility labeling, and a much smaller runtime than a WebGL scene or a heavyweight graph editor. No new charting or rendering dependency was added.

## Research capability limits

- Exa's hosted MCP endpoint supports semantic search and page fetch; quota and availability depend on the hosted service.
- Firecrawl's keyless hosted endpoint exposes search, scrape, and parse. Recursive crawl/map and advanced features require an account/key.
- Without the paid crawl tools, Hermes performs a shallow, bounded crawl by scraping a seed page's links and following only same-host, in-scope URLs sequentially (maximum 10 pages, depth 1).
- Playwright remains the fallback for pages that require JavaScript rendering or interaction; it is not the default scraper.

## Version policy

- Do not use floating latest tags as a long-term production pin.
- For container images, resolve and record immutable digests after the first successful pull and test.
- For Python dependencies, add a reproducible lock strategy before production release; current package constraints allow compatible updates.
- Re-run the web build, Python tests, image builds, MCP discovery, and end-to-end smoke tests after version changes.
- A researched upstream version is not proof that the corresponding runtime is installed or running.
