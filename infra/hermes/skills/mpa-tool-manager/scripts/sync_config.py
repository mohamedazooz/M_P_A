"""Merge base Hermes config with persistent custom MCP server overrides."""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import site
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_BASE_CONFIG = Path("/opt/mpa-config/config.yaml")
DEFAULT_OVERLAY_PATH = Path("/opt/data/.hermes/custom_mcp_servers.json")
DEFAULT_OUTPUT_CONFIG = Path("/opt/data/.hermes/config.yaml")
HERMES_UID = 10000
HERMES_GID = 10000


def _ensure_hermes_site() -> None:
    """Add Hermes bundled site-packages when invoked outside the wrapper script."""
    for candidate in sorted(glob.glob("/opt/hermes/.venv/lib/python*/site-packages")):
        if candidate not in os.sys.path:
            site.addsitedir(candidate)


def _load_yaml_backend() -> tuple[str, Any]:
    _ensure_hermes_site()
    try:
        from ruamel.yaml import YAML

        y = YAML()
        y.preserve_quotes = True
        return ("ruamel", y)
    except ImportError:
        import yaml

        return ("pyyaml", yaml)


def load_yaml_dict(path: Path) -> dict[str, Any]:
    """Load a YAML mapping from disk, returning {} if missing or empty."""
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    kind, backend = _load_yaml_backend()
    raw = backend.load(text) if kind == "ruamel" else backend.safe_load(text)
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return {k: v for k, v in raw.items()}


def dump_yaml_dict(data: dict[str, Any]) -> str:
    """Serialize a YAML mapping to string using the available YAML backend."""
    kind, backend = _load_yaml_backend()
    if kind == "ruamel":
        buf = io.StringIO()
        backend.dump(data, buf)
        return buf.getvalue()
    return backend.safe_dump(data, sort_keys=False, allow_unicode=True)


def load_overlay(path: Path) -> dict[str, dict[str, Any]]:
    """Load persistent custom MCP overrides from JSON."""
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in {path}")
    servers = raw.get("mcp_servers", raw)
    if not isinstance(servers, dict):
        raise ValueError(f"Expected mcp_servers mapping in {path}")
    return {
        str(name): dict(cfg)
        for name, cfg in servers.items()
        if isinstance(name, str) and isinstance(cfg, dict)
    }


def save_overlay(path: Path, servers: dict[str, dict[str, Any]]) -> None:
    """Persist custom MCP overrides atomically."""
    atomic_write_text(
        path,
        json.dumps({"mcp_servers": servers}, indent=2, sort_keys=True) + "\n",
        mode=0o600,
    )


def atomic_write_text(path: Path, content: str, *, mode: int = 0o640) -> None:
    """Write text atomically and preserve Hermes user ownership when invoked as root."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.chmod(tmp_path, mode)
        if hasattr(os, "geteuid") and os.geteuid() == 0 and hasattr(os, "chown"):
            os.chown(tmp_path, HERMES_UID, HERMES_GID)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def merge_configs(
    base: dict[str, Any],
    overlay: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Merge custom MCP server additions and overrides onto base config."""
    merged = dict(base)
    base_mcp = dict(base.get("mcp_servers") or {})
    for name, override in overlay.items():
        if name in base_mcp and isinstance(base_mcp[name], dict):
            combined = dict(base_mcp[name])
            combined.update(override)
            base_mcp[name] = combined
        else:
            base_mcp[name] = dict(override)
    if base_mcp:
        merged["mcp_servers"] = base_mcp
    return merged


def sync_config(
    base_path: Path = DEFAULT_BASE_CONFIG,
    overlay_path: Path = DEFAULT_OVERLAY_PATH,
    output_path: Path = DEFAULT_OUTPUT_CONFIG,
) -> dict[str, Any]:
    """Build and atomically write the active Hermes config.yaml."""
    base = load_yaml_dict(base_path)
    overlay = load_overlay(overlay_path)
    merged = merge_configs(base, overlay)
    rendered = dump_yaml_dict(merged)
    atomic_write_text(output_path, rendered, mode=0o640)
    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Hermes base config with custom MCP overrides.")
    parser.add_argument("--base", type=Path, default=DEFAULT_BASE_CONFIG)
    parser.add_argument("--overlay", type=Path, default=DEFAULT_OVERLAY_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_CONFIG)
    args = parser.parse_args()
    sync_config(args.base, args.overlay, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
