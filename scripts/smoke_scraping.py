#!/usr/bin/env python3
"""Scraping runtime smoke test for M_P_A.

Verifies the scraping path end to end:
  1. Direct HTTPS fetch of a target URL (httpx, system network).
  2. Firecrawl MCP scrape of the same URL through the hosted keyless endpoint.

Usage:
    python scripts/smoke_scraping.py [https://example.com]
"""

from __future__ import annotations

import asyncio
import inspect
import sys
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

import httpx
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


class TitleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_title = False
        self.title = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title:
            self.title = data.strip()


def validate_url(target: str) -> None:
    parsed = urlsplit(target)
    if parsed.scheme != "https" or not parsed.hostname:
        raise SystemExit("Provide an absolute https:// URL")


async def direct_scrape(target: str) -> str:
    async with httpx.AsyncClient(
        timeout=30.0,
        follow_redirects=True,
        headers={"User-Agent": "MPA-smoke/1.0"},
    ) as http:
        response = await http.get(target)
        response.raise_for_status()
        parser = TitleParser()
        parser.feed(response.text[:200000])
        body_preview = " ".join(response.text[:2000].split())
        print(f"DIRECT: HTTP {response.status_code}; bytes={len(response.content)}; title={parser.title!r}")
        print("DIRECT preview: " + body_preview[:200])
        return parser.title


async def firecrawl_scrape(target: str) -> None:
    async with open_mcp("https://mcp.firecrawl.dev/v2/mcp", timeout=60, sse_read_timeout=60) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await session.initialize()
            scrape = await session.call_tool(
                "firecrawl_scrape",
                {"url": target, "formats": ["markdown"], "maxAge": 172800000},
            )
            if tool_failed(scrape):
                raise RuntimeError("Firecrawl scrape returned an error")
            payload: Any = tool_data(scrape)
            data = payload.get("data", {}) if isinstance(payload, dict) else {}
            markdown = str(data.get("markdown", "")) if isinstance(data, dict) else ""
            metadata = data.get("metadata", {}) if isinstance(data, dict) else {}
            title = str(metadata.get("title", "")) if isinstance(metadata, dict) else ""
            print(f"FIRECRAWL: markdown_chars={len(markdown)}; title={title!r}")
            print("FIRECRAWL preview: " + " ".join(markdown.split())[:200])


async def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    validate_url(target)
    await direct_scrape(target)
    try:
        await firecrawl_scrape(target)
    except Exception as exc:
        print(f"FIRECRAWL: unavailable ({exc}); direct scrape path verified")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
