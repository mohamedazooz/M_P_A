from __future__ import annotations

import asyncio
import inspect
import os
import sys
from typing import Any
from urllib.parse import urldefrag, urlsplit

from dotenv import load_dotenv
from mcp import ClientSession

try:
    from mcp.client.streamable_http import streamablehttp_client
except ImportError:  # newer MCP SDK renamed the client factory
    from mcp.client.streamable_http import streamable_http_client as streamablehttp_client


def open_mcp(url: str, **kwargs):
    """Pass only the keyword arguments this installed MCP SDK accepts."""
    kwargs.setdefault("max_sse_event_size", 8_000_000)
    accepted = inspect.signature(streamablehttp_client).parameters
    return streamablehttp_client(url, **{key: value for key, value in kwargs.items() if key in accepted})


def tool_failed(result: object) -> bool:
    return bool(getattr(result, "is_error", getattr(result, "isError", False)))


def tool_data(result: object) -> Any:
    payload = getattr(result, "structured_content", None)
    if payload is None:
        payload = getattr(result, "structuredContent", None)
    return payload or {}

# Load .env so FIRECRAWL_API_KEY is available to this standalone script
load_dotenv()


async def main() -> int:
    query = " ".join(sys.argv[1:]).strip() or "official documentation for MCP and AI coding agents"
    required = {
        "exa_search": {"web_search_exa", "web_fetch_exa"},
        "firecrawl_web": {"firecrawl_search", "firecrawl_scrape", "firecrawl_parse"},
    }
    results: dict[str, Any] = {}

    async with open_mcp("https://mcp.exa.ai/mcp", timeout=45, sse_read_timeout=45) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            missing = required["exa_search"] - names
            if missing:
                raise RuntimeError(f"Exa missing tools: {sorted(missing)}")
            search = await session.call_tool(
                "web_search_exa",
                {
                    "query": query,
                    "objective": "Find current, reliable sources relevant to the user's engineering research request.",
                    "numResults": 3,
                },
            )
            if tool_failed(search):
                raise RuntimeError("Exa search returned an error")
            results["exa_result_blocks"] = len(search.content)
            print("EXA: connected; tools verified; search call passed")
    api_key = os.getenv("FIRECRAWL_API_KEY")
    if not api_key:
        print("SKIP: FIRECRAWL_API_KEY not set, cannot run Firecrawl smoke test")
        return 0
    url = f"https://mcp.firecrawl.dev/{api_key}/v2/mcp"
    async with open_mcp(url, timeout=60, sse_read_timeout=60) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            missing = required["firecrawl_web"] - names
            if missing:
                raise RuntimeError(f"Firecrawl missing tools: {sorted(missing)}")
            search = await session.call_tool(
                "firecrawl_search",
                {
                    "query": query,
                    "limit": 3,
                    "sources": [{"type": "web"}],
                    "objective": "Find current public pages relevant to the user's engineering research request.",
                },
            )
            if tool_failed(search):
                raise RuntimeError("Firecrawl search returned an error")
            payload = tool_data(search)
            data = payload.get("data", {}) if isinstance(payload, dict) else {}
            pages = data.get("web", []) if isinstance(data, dict) else []
            seed_url = next((page.get("url") for page in pages if isinstance(page, dict) and page.get("url")), None)
            if not seed_url:
                raise RuntimeError("Firecrawl search returned no page URL to scrape")

            seed = urldefrag(seed_url).url
            seed_parts = urlsplit(seed)
            first = await session.call_tool(
                "firecrawl_scrape",
                {
                    "url": seed,
                    "formats": ["markdown", "links"],
                    "onlyMainContent": True,
                    "objective": "Read the selected public source and return its outbound links for a bounded same-host crawl.",
                },
            )
            if tool_failed(first):
                raise RuntimeError("Firecrawl seed scrape returned an error")

            scraped_urls = [seed]
            links = tool_data(first).get("links", []) if isinstance(tool_data(first), dict) else []
            candidates: list[str] = []
            for raw in links if isinstance(links, list) else []:
                if not isinstance(raw, str):
                    continue
                candidate = urldefrag(raw).url
                parts = urlsplit(candidate)
                if (
                    parts.scheme in {"http", "https"}
                    and parts.hostname == seed_parts.hostname
                    and candidate not in scraped_urls
                    and candidate not in candidates
                ):
                    candidates.append(candidate)

            # Keyless Firecrawl does not expose crawl/map. Verify the same
            # bounded, sequential depth-1 strategy used by the Hermes skill.
            for candidate in candidates[:2]:
                fetched = await session.call_tool(
                    "firecrawl_scrape",
                    {
                        "url": candidate,
                        "formats": ["markdown"],
                        "onlyMainContent": True,
                        "objective": "Fetch one same-host child page in a bounded documentation crawl.",
                    },
                )
                if tool_failed(fetched):
                    raise RuntimeError(f"Firecrawl child scrape failed: {candidate}")
                scraped_urls.append(candidate)

            if len(scraped_urls) < 2:
                raise RuntimeError("Firecrawl returned no same-host child page for the bounded crawl smoke test")
            results["firecrawl_search_results"] = len(pages)
            results["bounded_crawl_pages"] = len(scraped_urls)
            results["crawl_urls"] = scraped_urls
            print("FIRECRAWL: connected; search, seed scrape, and bounded same-host crawl passed")

    print(f"RESEARCH MCP SMOKE TEST PASSED: {results}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
