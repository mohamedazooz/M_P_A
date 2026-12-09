#!/usr/bin/env python3
"""Rewrite Windows host-path assignments in a VPS .env to the Linux layout.

Docker on the VPS rejects bind mounts whose source is a Windows drive path.
Deploy keeps the existing .env (it is excluded from the release archive), so a
copied developer .env keeps breaking `docker compose up` until these four keys
are Linux paths. Credentials and every other key are left unchanged.

A value is treated as Windows only when it has a drive prefix such as ``C:``
or ``C:/``. Existing absolute Linux paths are kept.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path

CANONICAL_LINUX_PATHS = {
    "MPA_PROJECTS_HOST_ROOT": "/opt/mpa/projects",
    "MPA_ARTIFACTS_HOST_ROOT": "/opt/mpa/artifacts",
    "MPA_BACKUPS_HOST_ROOT": "/opt/mpa/backups",
    "MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH": "/opt/mpa/secrets/github-app-private-key.pem",
}

GITHUB_KEY = "MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH"


def is_windows_drive_path(value: str) -> bool:
    stripped = value.strip().strip('"').strip("'")
    return len(stripped) >= 2 and stripped[0].isalpha() and stripped[1] == ":"


def normalize_env_text(text: str) -> tuple[str, list[str]]:
    """Return rewritten text and the keys whose Windows values were replaced."""
    changed: list[str] = []
    lines: list[str] = []
    for line in text.splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            lines.append(line)
            continue
        key, separator, raw_value = line.partition("=")
        canonical = CANONICAL_LINUX_PATHS.get(key.strip())
        if canonical is None or not is_windows_drive_path(raw_value):
            lines.append(line)
            continue
        lines.append(f"{key}{separator}{canonical}")
        changed.append(key.strip())
    if not text:
        return "", changed
    trailing_newline = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + trailing_newline, changed


def github_key_value(text: str) -> str | None:
    for line in text.splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, _, raw_value = line.partition("=")
        if key.strip() != GITHUB_KEY:
            continue
        return raw_value.strip().strip('"').strip("'")
    return None


def write_normalized(env_path: Path, check_github_key: bool) -> list[str]:
    original = env_path.read_text(encoding="utf-8")
    updated, changed = normalize_env_text(original)
    if changed:
        backup = env_path.with_name(env_path.name + ".before-hostpath-normalize")
        if not backup.exists():
            backup.write_text(original, encoding="utf-8")
            os.chmod(backup, stat.S_IRUSR | stat.S_IWUSR)
        env_path.write_text(updated, encoding="utf-8")
        os.chmod(env_path, stat.S_IRUSR | stat.S_IWUSR)
    if check_github_key:
        key_path = github_key_value(updated if changed else original)
        if key_path:
            destination = Path(key_path)
            if not destination.is_file():
                raise SystemExit(
                    f"{GITHUB_KEY} does not point at a regular file; "
                    "refusing to let Docker create a directory mount"
                )
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_file", type=Path)
    parser.add_argument(
        "--check-github-key",
        action="store_true",
        help="Fail if the GitHub App private-key path is not an existing file",
    )
    args = parser.parse_args(argv)
    if not args.env_file.is_file():
        print(f"missing env file: {args.env_file}", file=sys.stderr)
        return 1
    changed = write_normalized(args.env_file, args.check_github_key)
    if changed:
        print("normalized " + ",".join(changed))
    else:
        print("host paths already linux")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
