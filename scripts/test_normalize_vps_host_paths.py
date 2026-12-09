"""Unit tests for VPS Windows host-path normalization."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from normalize_vps_host_paths import (
    is_windows_drive_path,
    normalize_env_text,
    write_normalized,
)


class NormalizeEnvTextTests(unittest.TestCase):
    def test_rewrites_only_windows_host_paths(self) -> None:
        source = "\n".join(
            [
                "# keep",
                "MPA_API_TOKEN=secret-value",
                "MPA_PROJECTS_HOST_ROOT=C:/Users/azoozz/Projects/M_P_A_Ecosystem/projects",
                "MPA_ARTIFACTS_HOST_ROOT=C:\\Users\\azoozz\\artifacts",
                "MPA_BACKUPS_HOST_ROOT=/opt/mpa/backups",
                "MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH='D:/keys/app.pem'",
                "UNRELATED=C:/do-not-touch",
                "",
            ]
        )
        updated, changed = normalize_env_text(source)
        self.assertEqual(
            changed,
            [
                "MPA_PROJECTS_HOST_ROOT",
                "MPA_ARTIFACTS_HOST_ROOT",
                "MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH",
            ],
        )
        self.assertIn("MPA_PROJECTS_HOST_ROOT=/opt/mpa/projects\n", updated)
        self.assertIn("MPA_ARTIFACTS_HOST_ROOT=/opt/mpa/artifacts\n", updated)
        self.assertIn("MPA_BACKUPS_HOST_ROOT=/opt/mpa/backups\n", updated)
        self.assertIn(
            "MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH=/opt/mpa/secrets/github-app-private-key.pem\n",
            updated,
        )
        self.assertIn("MPA_API_TOKEN=secret-value\n", updated)
        self.assertIn("UNRELATED=C:/do-not-touch\n", updated)
        self.assertIn("# keep\n", updated)

    def test_linux_file_is_unchanged(self) -> None:
        source = "MPA_PROJECTS_HOST_ROOT=/opt/mpa/projects\n"
        updated, changed = normalize_env_text(source)
        self.assertEqual(updated, source)
        self.assertEqual(changed, [])

    def test_drive_prefix_detection(self) -> None:
        self.assertTrue(is_windows_drive_path("C:/opt"))
        self.assertTrue(is_windows_drive_path('"D:\\keys\\app.pem"'))
        self.assertFalse(is_windows_drive_path("/opt/mpa/projects"))
        self.assertFalse(is_windows_drive_path(""))

    def test_write_backs_up_once_and_rejects_missing_key_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            env_path.write_text(
                "MPA_PROJECTS_HOST_ROOT=C:/projects\nMPA_API_TOKEN=keep\n",
                encoding="utf-8",
            )
            changed = write_normalized(env_path, check_github_key=False)
            self.assertEqual(changed, ["MPA_PROJECTS_HOST_ROOT"])
            backup = root / ".env.before-hostpath-normalize"
            self.assertTrue(backup.is_file())
            self.assertIn("C:/projects", backup.read_text(encoding="utf-8"))
            self.assertIn("MPA_API_TOKEN=keep\n", env_path.read_text(encoding="utf-8"))
            write_normalized(env_path, check_github_key=False)
            self.assertIn("C:/projects", backup.read_text(encoding="utf-8"))

            env_path.write_text(
                "MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH=/tmp/does-not-exist.pem\n",
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit):
                write_normalized(env_path, check_github_key=True)


if __name__ == "__main__":
    unittest.main()
