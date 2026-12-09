"""Live smoke test for Intiligence MCP: connect, list tools, real calls.

Unlike a health check, this performs actual tool invocations
(research_check_robots + research_fetch) so a parked or tool-less server
fails loudly. Run inside the Hermes container (it can resolve
intiligence-mcp:8000) or anywhere the MCP URL is reachable:

    python scripts/smoke_intiligence_mcp.py [MCP_URL] [TARGET_URL]

Exit code 0 only when every required tool exists and both calls succeed.
"""
import asyncio
import json
import sys

try:
    from mcp.client.streamable_http import streamablehttp_client
except ImportError:  # newer MCP SDK renamed the client factory
    from mcp.client.streamable_http import streamable_http_client as streamablehttp_client
from mcp import ClientSession

REQUIRED_TOOLS = {
    "research_fetch",
    "research_check_robots",
    "research_register_source",
    "research_get_evidence",
    "research_extract_indicators",
    "research_find_indicator",
    "research_inspect_github_repository",
    "research_create_claim",
    "research_review_claim",
}


def _result_text(result) -> str:
    parts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "".join(parts)


def _is_error(result) -> bool:
    return bool(getattr(result, "is_error", getattr(result, "isError", False)))


async def main() -> int:
    mcp_url = sys.argv[1] if len(sys.argv) > 1 else "http://intiligence-mcp:8000/mcp"
    target = sys.argv[2] if len(sys.argv) > 2 else "https://example.com"

    async with streamablehttp_client(mcp_url) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout=30)
            names = {tool.name for tool in (await session.list_tools()).tools}
            missing = REQUIRED_TOOLS - names
            if missing:
                print(f"FAIL: missing tools {sorted(missing)}; have {sorted(names)}")
                return 1
            print(f"OK: connected to {mcp_url}; {len(names)} tools present")

            robots = await asyncio.wait_for(
                session.call_tool("research_check_robots", {"url": target}), timeout=60
            )
            if _is_error(robots):
                print(f"FAIL: research_check_robots error: {_result_text(robots)[:300]}")
                return 1
            print(f"OK: research_check_robots -> {_result_text(robots).strip()[:200]}")

            fetched = await asyncio.wait_for(
                session.call_tool("research_fetch", {"url": target}), timeout=90
            )
            if _is_error(fetched):
                print(f"FAIL: research_fetch error: {_result_text(fetched)[:300]}")
                return 1
            payload = json.loads(_result_text(fetched))
            if payload.get("status") != "ok":
                print(f"FAIL: research_fetch status={payload.get('status')}")
                return 1
            print(
                "OK: research_fetch stored evidence "
                f"evidence_id={payload.get('evidence_id')} "
                f"sha256={str(payload.get('content_sha256'))[:16]}..."
            )
            return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
