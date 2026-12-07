"""Unit tests for Hermes dynamic MCP server management and config merge."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import manage_mcp  # noqa: E402
import sync_config  # noqa: E402


class TestToolManager(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.base = root / "base.yaml"
        self.overlay = root / "custom_mcp_servers.json"
        self.output = root / "config.yaml"
        self.base.write_text(
            yaml.safe_dump(
                {
                    "tools": {"tool_search": {"enabled": "off"}},
                    "mcp_servers": {
                        "intiligence_evidence": {
                            "enabled": True,
                            "url": "http://intiligence-mcp:8000/mcp",
                        },
                        "n8n_automation": {
                            "enabled": False,
                            "url": "https://example.invalid/mcp",
                        },
                    },
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_add_persists_across_base_sync_and_masks_headers(self) -> None:
        fake_probe = {
            "server_info": {"name": "CustomMCP"},
            "tool_count": 1,
            "tools": [{"name": "ping", "description": "Ping tool"}],
        }
        args = mock.MagicMock(
            name="custom_api",
            url="https://mcp.example.org/mcp",
            command=None,
            arg=[],
            header=["Authorization: Bearer super-secret-token"],
            connect_timeout=20,
            timeout=120,
            parallel=False,
            no_probe=False,
        )
        args.name = "custom_api"

        with mock.patch.object(manage_mcp, "probe_mcp_server", return_value=fake_probe):
            res = manage_mcp.cmd_add(args, self.base, self.overlay, self.output)

        self.assertEqual(res["status"], "added")
        self.assertEqual(res["server"]["header_keys"], ["Authorization"])
        self.assertNotIn("super-secret-token", json.dumps(res))

        # Re-run startup sync_config and ensure custom_api survives base config overwrite.
        merged = sync_config.sync_config(self.base, self.overlay, self.output)
        self.assertIn("custom_api", merged["mcp_servers"])
        self.assertIn("intiligence_evidence", merged["mcp_servers"])

    def test_toggle_and_remove_guards(self) -> None:
        toggled = manage_mcp.cmd_toggle("n8n_automation", True, self.base, self.overlay, self.output)
        self.assertTrue(toggled["server"]["enabled"])

        with self.assertRaises(ValueError):
            manage_mcp.cmd_remove("intiligence_evidence", self.base, self.overlay, self.output)

    def test_blocks_unsafe_urls_and_bad_names(self) -> None:
        with self.assertRaises(ValueError):
            manage_mcp.validate_server_name("bad name!")
        for bad_url in (
            "ftp://example.com/mcp",
            "https://user:pass@example.com/mcp",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/mcp",
        ):
            with self.assertRaises(ValueError):
                manage_mcp.validate_mcp_url(bad_url)


if __name__ == "__main__":
    unittest.main()
