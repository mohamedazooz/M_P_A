#!/usr/bin/env python3
"""Validate an M_P_A .env file against the compose file requirements.

Usage: python scripts/check_env.py [path-to-env] [--compose path-to-compose.yaml]

Exit code 0 when every hard-required variable for the enabled profiles is
present and non-empty, 1 otherwise. Never prints secret values.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV = REPO_ROOT / ".env"
DEFAULT_COMPOSE = REPO_ROOT / "infra" / "compose.yaml"

ALL_PROFILES = ("assistant", "evidence", "observability", "telegram", "vps", "backups")


def parse_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value
    return env


def profile_vars(compose: dict, profile: str) -> set[str]:
    required: set[str] = set()
    for name, service in compose.get("services", {}).items():
        if profile not in service.get("profiles", []):
            continue
        text = yaml_dump({name: service})
        required |= set(re.findall(r"\$\{([A-Z_]+):\?", text))
    return required


def yaml_dump(data: dict) -> str:
    import yaml

    return yaml.dump(data, sort_keys=True)


def value_issues(key: str, value: str) -> list[str]:
    issues: list[str] = []
    if value != value.strip():
        issues.append("leading/trailing whitespace")
    # Allow Docker-Compose-valid single-quoted Argon2id hashes (with or without escaped $)
    if key == "MPA_OWNER_PASSWORD_HASH" and value.startswith("'") and value.endswith("'"):
        inner = value[1:-1]
        if inner.startswith("$argon2") or inner.startswith("\\$argon2"):
            return issues
    # Skip quote check for Argon2id hashes (they contain $ and may be quoted)
    if any(q in value for q in ("'", '"', "\u2018", "\u2019", "\u201c", "\u201d")):
        if "HASH" in key or "SECRET" in key or "KEY" in key or "PASSWORD" in key:
            # But allow Argon2id hashes which legitimately contain $ and may be quoted
            if not (key == "MPA_OWNER_PASSWORD_HASH" and (value.startswith("'$argon2") or value.startswith("'\\$argon2") or value.startswith('"$argon2') or value.startswith('"\\$argon2'))):
                issues.append("contains quote characters")
    if key.endswith("_URL") and value and not value.startswith(("http://", "postgresql")):
        issues.append("URL-like key without a recognized scheme")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_path", nargs="?", default=str(DEFAULT_ENV))
    parser.add_argument("--compose", default=str(DEFAULT_COMPOSE))
    parser.add_argument("--profiles", default="assistant,telegram,observability,evidence", help="comma-separated profiles to check")
    args = parser.parse_args()

    try:
        import yaml
    except ImportError:
        print("PyYAML is required: pip install pyyaml", file=sys.stderr)
        return 1

    env_path = Path(args.env_path)
    if not env_path.exists():
        print(f"MISSING file: {env_path}")
        return 1

    env = parse_env(env_path)
    compose = yaml.safe_load(Path(args.compose).read_text(encoding="utf-8"))
    profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]

    failures = 0
    print(f"env file: {env_path}")
    for profile in profiles:
        if profile not in ALL_PROFILES:
            print(f"unknown profile: {profile}")
            failures += 1
            continue
        for var in sorted(profile_vars(compose, profile)):
            value = env.get(var, "")
            if not value.strip():
                print(f"[MISSING] profile={profile:<13} {var}")
                failures += 1
                continue
            for issue in value_issues(var, value):
                print(f"[SUSPECT] profile={profile:<13} {var}: {issue}")

    for var in ("MPA_OWNER_PASSWORD_HASH", "MPA_SESSION_SECRET", "OPENHANDS_SECRET_KEY"):
        value = env.get(var, "")
        if value and value_issues(var, value):
            for issue in value_issues(var, value):
                print(f"[SUSPECT] {var}: {issue}")

    summary = "FAIL" if failures else "PASS"
    print(f"{summary}: {failures} problem(s) across profiles: {', '.join(profiles)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
