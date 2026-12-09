"""Knowledge ingestion: fetch pages via Intiligence MCP, chunk, emit SQL.

Runs inside the Hermes container (only it can resolve intiligence-mcp and
reach Firecrawl with the configured key). For each URL it calls
research_fetch (persistent SHA-256 evidence in Intiligence SQLite); when
Intiligence refuses (robots/challenge), it falls back to firecrawl_scrape.
Text is chunked and written as SQL for knowledge_sources/knowledge_chunks
(see infra/postgres/init/006-knowledge-base.sql) to stdout or --out FILE.

Usage (via scripts/knowledge_ingest.sh on the server):
    knowledge_ingest.py --out /tmp/knowledge.sql https://example.com ...
"""
import argparse
import asyncio
import json
import os
import re
import sys

try:
    from mcp.client.streamable_http import streamablehttp_client
except ImportError:  # newer MCP SDK renamed the client factory
    from mcp.client.streamable_http import streamable_http_client as streamablehttp_client
from mcp import ClientSession

INTILIGENCE_URL = os.environ.get("INTILIGENCE_MCP_URL", "http://intiligence-mcp:8000/mcp")
FIRECRAWL_KEY = os.environ.get("FIRECRAWL_API_KEY", "")
FIRECRAWL_URL = (
    f"https://mcp.firecrawl.dev/{FIRECRAWL_KEY}/v2/mcp" if FIRECRAWL_KEY
    else "https://mcp.firecrawl.dev/v2/mcp"
)
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200


def _text(result) -> str:
    return "".join(
        getattr(block, "text", "") or "" for block in (getattr(result, "content", []) or [])
    )


def _is_error(result) -> bool:
    return bool(getattr(result, "is_error", getattr(result, "isError", False)))


def chunk_text(text: str) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            break_at = text.rfind("\n", start, end)
            if break_at > start + CHUNK_SIZE // 2:
                end = break_at
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return [c for c in chunks if c]


def sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


async def fetch_via_intiligence(session, url: str) -> dict | None:
    result = await asyncio.wait_for(
        session.call_tool("research_fetch", {"url": url}), timeout=120
    )
    if _is_error(result):
        return None
    try:
        payload = json.loads(_text(result))
    except json.JSONDecodeError:
        return None
    if payload.get("status") != "ok" or not payload.get("text"):
        return None
    return {
        "url": payload.get("url", url),
        "text": payload["text"],
        "provider": "intiligence_evidence",
        "evidence_id": payload.get("evidence_id"),
        "content_sha256": payload.get("content_sha256"),
    }


async def fetch_via_firecrawl(url: str) -> dict | None:
    async with streamablehttp_client(FIRECRAWL_URL) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout=30)
            result = await asyncio.wait_for(
                session.call_tool(
                    "firecrawl_scrape",
                    {"url": url, "formats": ["markdown"], "onlyMainContent": True},
                ),
                timeout=120,
            )
            if _is_error(result):
                return None
            try:
                payload = json.loads(_text(result))
            except json.JSONDecodeError:
                return None
            markdown = (payload.get("data") or {}).get("markdown") or payload.get("markdown")
            if not markdown:
                return None
            return {
                "url": url,
                "text": markdown,
                "provider": "firecrawl_web",
                "evidence_id": None,
                "content_sha256": None,
            }


async def collect(urls: list[str]) -> list[dict]:
    pages = []
    async with streamablehttp_client(INTILIGENCE_URL) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout=30)
            for url in urls:
                page = await fetch_via_intiligence(session, url)
                if page is None:
                    print(f"[ingest] intiligence refused {url}; trying firecrawl", file=sys.stderr)
                    page = await fetch_via_firecrawl(url)
                if page is None:
                    print(f"[ingest] FAILED {url}", file=sys.stderr)
                    continue
                page["chunks"] = chunk_text(page["text"])
                print(
                    f"[ingest] {page['provider']} {page['url']} -> {len(page['chunks'])} chunks",
                    file=sys.stderr,
                )
                pages.append(page)
    return pages


def render_sql(pages: list[dict]) -> str:
    lines = ["BEGIN;"]
    for page in pages:
        lines.append(
            "INSERT INTO knowledge_sources (url, provider, evidence_id, content_sha256) "
            f"VALUES ({sql_str(page['url'])}, {sql_str(page['provider'])}, "
            f"{sql_str(page['evidence_id']) if page['evidence_id'] else 'NULL'}, "
            f"{sql_str(page['content_sha256']) if page['content_sha256'] else 'NULL'}) "
            "ON CONFLICT (url) DO UPDATE SET provider=EXCLUDED.provider, "
            "evidence_id=EXCLUDED.evidence_id, content_sha256=EXCLUDED.content_sha256, "
            "fetched_at=now();"
        )
        lines.append(
            "DELETE FROM knowledge_chunks WHERE source_id = "
            f"(SELECT id FROM knowledge_sources WHERE url = {sql_str(page['url'])});"
        )
        for index, chunk in enumerate(page["chunks"]):
            lines.append(
                "INSERT INTO knowledge_chunks (source_id, chunk_index, content, char_count) "
                f"SELECT id, {index}, {sql_str(chunk)}, {len(chunk)} "
                f"FROM knowledge_sources WHERE url = {sql_str(page['url'])} "
                "ON CONFLICT (source_id, chunk_index) DO NOTHING;"
            )
    lines.append("COMMIT;")
    return "\n".join(lines) + "\n"


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--out", default="-", help="SQL output file (default stdout)")
    args = parser.parse_args()

    pages = await collect(args.urls)
    if not pages:
        print("[ingest] no pages collected", file=sys.stderr)
        return 1
    sql = render_sql(pages)
    if args.out == "-":
        sys.stdout.write(sql)
    else:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(sql)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
