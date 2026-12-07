"""Manage persistent MCP servers during a Hermes conversation."""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from sync_config import (  # noqa: E402
    DEFAULT_BASE_CONFIG,
    DEFAULT_OUTPUT_CONFIG,
    DEFAULT_OVERLAY_PATH,
    load_overlay,
    load_yaml_dict,
    save_overlay,
    sync_config,
)

SERVER_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
BLOCKED_HOSTS = {"metadata.google.internal", "metadata"}
PROBE_USER_AGENT = "Mozilla/5.0 (compatible; MPA-Hermes-MCP-Probe/1.0)"


def validate_server_name(name: str) -> str:
    cleaned = name.strip()
    if not SERVER_NAME_RE.fullmatch(cleaned):
        raise ValueError("Server name must match ^[a-z0-9][a-z0-9_-]{0,63}$")
    return cleaned


def validate_mcp_url(url: str) -> str:
    """Validate an MCP HTTP(S) endpoint while blocking credentials and cloud metadata IPs."""
    cleaned = url.strip()
    parts = urlsplit(cleaned)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("MCP URL must use http:// or https:// with a hostname")
    if parts.username is not None or parts.password is not None:
        raise ValueError("MCP URL must not embed credentials")
    host = parts.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTS:
        raise ValueError(f"Blocked metadata host: {host}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return cleaned
    if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
        raise ValueError(f"Blocked unsafe IP address: {host}")
    return cleaned


def parse_headers(raw_headers: list[str]) -> dict[str, str]:
    """Parse 'Key: Value' CLI header arguments."""
    headers: dict[str, str] = {}
    for item in raw_headers:
        key, sep, value = item.partition(":")
        key = key.strip()
        value = value.strip()
        if not sep or not key or not value:
            raise ValueError(f"Invalid header format (expected 'Key: Value'): {item!r}")
        headers[key] = value
    return headers


def _parse_mcp_payload(raw: str) -> dict[str, Any]:
    if "data:" in raw:
        for line in raw.splitlines():
            if line.startswith("data:"):
                try:
                    return json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
    return json.loads(raw)


def _post_mcp(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    *,
    timeout: float,
) -> tuple[dict[str, str], dict[str, Any]]:
    host = (urlsplit(url).hostname or "").lower()
    use_direct = host in {"localhost", "127.0.0.1", "::1"} or "." not in host
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if use_direct
        else urllib.request.build_opener()
    )
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with opener.open(req, timeout=timeout) as resp:
        resp_headers = {k.lower(): v for k, v in resp.headers.items()}
        raw = resp.read().decode("utf-8", errors="replace")
    return resp_headers, _parse_mcp_payload(raw)


def probe_mcp_server(
    url: str,
    headers: dict[str, str] | None = None,
    *,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Connect to an HTTP/Streamable-HTTP MCP server and list its tools."""
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": PROBE_USER_AGENT,
    }
    if headers:
        req_headers.update(headers)
    init_headers, init_data = _post_mcp(
        url,
        req_headers,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "mpa-tool-manager", "version": "1.0"},
            },
        },
        timeout=timeout,
    )
    if "error" in init_data:
        raise RuntimeError(f"MCP initialize failed: {init_data['error']}")
    session_id = init_headers.get("mcp-session-id")
    if session_id:
        req_headers["mcp-session-id"] = session_id
    try:
        _post_mcp(
            url,
            req_headers,
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            timeout=timeout,
        )
    except Exception:
        pass
    _, tools_data = _post_mcp(
        url,
        req_headers,
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        timeout=timeout,
    )
    if "error" in tools_data:
        raise RuntimeError(f"MCP tools/list failed: {tools_data['error']}")
    tools = tools_data.get("result", {}).get("tools", [])
    return {
        "server_info": init_data.get("result", {}).get("serverInfo", {}),
        "tool_count": len(tools),
        "tools": [
            {
                "name": t.get("name"),
                "description": (t.get("description") or "").strip()[:160],
            }
            for t in tools
            if isinstance(t, dict) and t.get("name")
        ],
    }


def _sanitized_server_summary(name: str, cfg: dict[str, Any], *, is_custom: bool) -> dict[str, Any]:
    headers = cfg.get("headers") if isinstance(cfg.get("headers"), dict) else {}
    return {
        "name": name,
        "enabled": cfg.get("enabled", True) is not False,
        "url": cfg.get("url"),
        "command": cfg.get("command"),
        "header_keys": sorted(headers.keys()),
        "custom": is_custom,
    }


def cmd_list(base_path: Path, overlay_path: Path, output_path: Path) -> dict[str, Any]:
    base = load_yaml_dict(base_path)
    overlay = load_overlay(overlay_path)
    active = load_yaml_dict(output_path) if output_path.exists() else base
    mcp_servers = active.get("mcp_servers") or {}
    return {
        "status": "ok",
        "servers": [
            _sanitized_server_summary(name, cfg, is_custom=(name in overlay))
            for name, cfg in mcp_servers.items()
            if isinstance(cfg, dict)
        ],
    }


def cmd_add(
    args: argparse.Namespace,
    base_path: Path,
    overlay_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    name = validate_server_name(args.name)
    entry: dict[str, Any] = {
        "enabled": True,
        "connect_timeout": args.connect_timeout,
        "timeout": args.timeout,
        "supports_parallel_tool_calls": bool(args.parallel),
    }
    probe_result: dict[str, Any] | None = None
    if args.url:
        url = validate_mcp_url(args.url)
        headers = parse_headers(args.header or [])
        entry["url"] = url
        if headers:
            entry["headers"] = headers
        if not args.no_probe:
            probe_result = probe_mcp_server(url, headers, timeout=float(args.connect_timeout))
    elif args.command:
        entry["command"] = args.command.strip()
        if args.arg:
            entry["args"] = list(args.arg)
    else:
        raise ValueError("Provide either --url or --command")

    overlay = load_overlay(overlay_path)
    overlay[name] = entry
    save_overlay(overlay_path, overlay)
    sync_config(base_path, overlay_path, output_path)
    return {
        "status": "added",
        "server": _sanitized_server_summary(name, entry, is_custom=True),
        "probe": probe_result,
        "reload_note": (
            "Saved persistently across restarts. Gateway reconciles every ~60s, "
            "or send /reload-mcp in chat for immediate tool activation."
        ),
    }


def cmd_toggle(
    name: str,
    enabled: bool,
    base_path: Path,
    overlay_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    cleaned = validate_server_name(name)
    base_mcp = (load_yaml_dict(base_path).get("mcp_servers") or {})
    overlay = load_overlay(overlay_path)
    if cleaned not in base_mcp and cleaned not in overlay:
        raise ValueError(f"Unknown MCP server: {cleaned}")
    entry = dict(overlay.get(cleaned) or {})
    entry["enabled"] = enabled
    overlay[cleaned] = entry
    save_overlay(overlay_path, overlay)
    merged = sync_config(base_path, overlay_path, output_path)
    final_cfg = (merged.get("mcp_servers") or {}).get(cleaned, {})
    return {
        "status": "updated",
        "server": _sanitized_server_summary(cleaned, final_cfg, is_custom=True),
        "reload_note": "Send /reload-mcp in chat for immediate effect or wait ~60s.",
    }


def cmd_remove(
    name: str,
    base_path: Path,
    overlay_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    cleaned = validate_server_name(name)
    base_mcp = (load_yaml_dict(base_path).get("mcp_servers") or {})
    overlay = load_overlay(overlay_path)
    if cleaned not in overlay:
        if cleaned in base_mcp:
            raise ValueError(f"{cleaned} is a built-in base server; use 'disable --name {cleaned}' instead.")
        raise ValueError(f"Custom MCP server not found: {cleaned}")
    overlay.pop(cleaned)
    save_overlay(overlay_path, overlay)
    sync_config(base_path, overlay_path, output_path)
    return {
        "status": "removed",
        "name": cleaned,
        "reload_note": "Removed persistently. Send /reload-mcp in chat or wait ~60s.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage persistent MCP servers for Hermes.")
    parser.add_argument("--base", type=Path, default=DEFAULT_BASE_CONFIG)
    parser.add_argument("--overlay", type=Path, default=DEFAULT_OVERLAY_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_CONFIG)
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("list", help="List active MCP servers")

    p_probe = sub.add_parser("probe", help="Probe an HTTP/Streamable-HTTP MCP URL")
    p_probe.add_argument("--url", required=True)
    p_probe.add_argument("--header", action="append", default=[])
    p_probe.add_argument("--timeout", type=float, default=20.0)

    p_add = sub.add_parser("add", help="Add or update a persistent MCP server")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--url")
    p_add.add_argument("--command")
    p_add.add_argument("--arg", action="append", default=[])
    p_add.add_argument("--header", action="append", default=[])
    p_add.add_argument("--connect-timeout", type=int, default=20)
    p_add.add_argument("--timeout", type=int, default=120)
    p_add.add_argument("--parallel", action="store_true")
    p_add.add_argument("--no-probe", action="store_true")

    p_enable = sub.add_parser("enable", help="Enable a configured MCP server")
    p_enable.add_argument("--name", required=True)

    p_disable = sub.add_parser("disable", help="Disable a configured MCP server")
    p_disable.add_argument("--name", required=True)

    p_remove = sub.add_parser("remove", help="Remove a custom MCP server")
    p_remove.add_argument("--name", required=True)

    args = parser.parse_args()
    try:
        if args.action == "list":
            result = cmd_list(args.base, args.overlay, args.output)
        elif args.action == "probe":
            url = validate_mcp_url(args.url)
            headers = parse_headers(args.header)
            result = {"status": "ok", **probe_mcp_server(url, headers, timeout=args.timeout)}
        elif args.action == "add":
            result = cmd_add(args, args.base, args.overlay, args.output)
        elif args.action == "enable":
            result = cmd_toggle(args.name, True, args.base, args.overlay, args.output)
        elif args.action == "disable":
            result = cmd_toggle(args.name, False, args.base, args.overlay, args.output)
        elif args.action == "remove":
            result = cmd_remove(args.name, args.base, args.overlay, args.output)
        else:
            raise ValueError(f"Unsupported action: {args.action}")
    except (ValueError, RuntimeError, urllib.error.URLError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
