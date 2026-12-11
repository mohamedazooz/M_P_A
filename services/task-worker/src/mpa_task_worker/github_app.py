from __future__ import annotations

import re
import time
from dataclasses import dataclass
from urllib.parse import quote, urlsplit
from typing import Any

import httpx
import jwt

from .config import get_settings


_GITHUB_API = "https://api.github.com"
_BLOCKED_PATH_PARTS = {".git", ".github", ".ssh", ".secrets", "secrets"}
_MAX_GITHUB_FILE_BYTES = 2 * 1024 * 1024
_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bsk-or-v1-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bsk-(?:proj-|ant-|live_)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    re.compile(
        r"(?im)^\s*(?:OPENAI_API_KEY|OPENROUTER_API_KEY|ANTHROPIC_API_KEY|"
        r"GEMINI_API_KEY|GROQ_API_KEY|"
        r"GITHUB_TOKEN|GITHUB_APP_PRIVATE_KEY|AWS_SECRET_ACCESS_KEY|"
        r"SLACK_TOKEN|STRIPE_SECRET_KEY)\s*[:=]\s*['\"]?"
        r"(?!\$\{|your[-_]|replace[-_]|change[-_]|example|placeholder|<)"
        r"[A-Za-z0-9_./+=-]{16,}"
    ),
)


@dataclass(frozen=True)
class GitHubChange:
    path: str
    status: str
    content: str | None


def repository_parts(repository_url: str) -> tuple[str, str]:
    parsed = urlsplit(repository_url)
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid GitHub repository URL port.") from exc
    parts = parsed.path.strip("/").removesuffix(".git").split("/")
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or port not in (None, 443)
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or len(parts) != 2
    ):
        raise ValueError("Only HTTPS GitHub owner/repository URLs are supported.")
    owner, repo = parts
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", owner) or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,100}", repo
    ):
        raise ValueError("Invalid GitHub repository owner or name.")
    return owner, repo


def validate_change(change: GitHubChange) -> None:
    raw_path = change.path.replace("\\", "/")
    if raw_path.startswith("/") or re.match(r"^[A-Za-z]:", raw_path):
        raise ValueError(f"Refusing absolute changed-file path: {change.path}")
    path = raw_path
    parts = path.split("/")
    filename = parts[-1].lower() if parts else ""
    blocked_env_file = filename == ".env" or (
        filename.startswith(".env.") and filename != ".env.example"
    )
    if (
        not path
        or any(part in {"", ".", ".."} for part in parts)
        or any(part.lower() in _BLOCKED_PATH_PARTS for part in parts)
        or blocked_env_file
        or filename in {
            ".npmrc", ".pypirc", ".netrc", ".dockerconfigjson",
            "id_rsa", "id_ed25519", "credentials", "authorized_keys", "known_hosts",
        }
        or parts[-1].lower().endswith(
            (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
        )
    ):
        raise ValueError(f"Refusing unsafe or secret-bearing path: {change.path}")
    if change.status not in {"ADDED", "UPDATED", "DELETED"}:
        raise ValueError(f"Unsupported GitHub change status: {change.status}")
    if change.status != "DELETED":
        content = change.content or ""
        if len(content.encode("utf-8")) > _MAX_GITHUB_FILE_BYTES:
            raise ValueError(f"Changed file exceeds the 2 MiB PR safety limit: {change.path}")
        if any(pattern.search(content) for pattern in _SECRET_PATTERNS):
            raise ValueError(f"Potential secret detected in changed file: {change.path}")


class GitHubAppClient:
    """Short-lived, repository-scoped GitHub App installation client."""

    def __init__(self) -> None:
        settings = get_settings()
        self.app_id = settings.github_app_id.strip()
        self.installation_id = settings.github_app_installation_id.strip()
        self.private_key = settings.github_app_private_key.get_secret_value()
        if settings.github_app_private_key_path:
            key_path = settings.github_app_private_key_path
            if not key_path.is_file():
                raise RuntimeError("Configured GitHub App private-key file does not exist.")
            self.private_key = key_path.read_text(encoding="utf-8")
        if not (self.app_id and self.installation_id and self.private_key):
            raise RuntimeError(
                "GitHub App is not configured; set GITHUB_APP_ID, "
                "GITHUB_APP_INSTALLATION_ID, and a private-key value or path."
            )
        self.private_key = self.private_key.replace("\\n", "\n")
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        # Reuse one connection pool across all GitHub calls in a PR: creating a
        # client (and TLS handshake) per blob is prohibitively slow on a small
        # VPS when a task touches dozens of files.
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=45.0)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def __aenter__(self) -> "GitHubAppClient":
        return self

    async def __aexit__(self, *_args: object) -> None:
        await self.aclose()

    def app_jwt(self) -> str:
        now = int(time.time())
        return jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": self.app_id},
            self.private_key,
            algorithm="RS256",
        )

    async def installation_token(self, repository: str) -> str:
        response = await self._http().post(
            f"{_GITHUB_API}/app/installations/{self.installation_id}/access_tokens",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.app_jwt()}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json={"repositories": [repository]},
            timeout=20.0,
        )
        response.raise_for_status()
        token = response.json().get("token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("GitHub did not return an installation token.")
        return token

    async def request(self, method: str, path: str, token: str, **kwargs: Any) -> Any:
        response = await self._http().request(
            method, _GITHUB_API + path,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            **kwargs,
        )
        response.raise_for_status()
        if not response.content:
            return {}
        result = response.json()
        if not isinstance(result, (dict, list)):
            raise RuntimeError("GitHub returned an invalid API response.")
        return result

    async def create_pull_request(
        self, *, repository_url: str, base_branch: str, base_commit: str,
        task_id: str, title: str, summary: str, changes: list[GitHubChange],
    ) -> dict[str, Any]:
        owner, repo = repository_parts(repository_url)
        if not changes:
            return {"status": "no_changes"}
        for change in changes:
            validate_change(change)
        token = await self.installation_token(repo)
        repo_path = f"/repos/{owner}/{repo}"
        base_ref = await self.request(
            "GET", repo_path + "/git/ref/heads/" + quote(base_branch, safe="/"), token
        )
        default_branch_sha = str(base_ref.get("object", {}).get("sha") or "")
        task_base_sha = base_commit or default_branch_sha
        if not re.fullmatch(r"[0-9a-f]{40}", task_base_sha):
            raise RuntimeError("GitHub did not return a valid task base commit SHA.")
        branch = "mpa/agent-" + re.sub(r"[^a-f0-9]", "", task_id.lower())[:16]
        existing = await self.request(
            "GET", repo_path + "/pulls", token,
            params={"state": "open", "head": f"{owner}:{branch}"},
        )
        if isinstance(existing, list) and existing:
            first = existing[0]
            return {
                "status": "created", "number": first.get("number"),
                "url": first.get("html_url"), "branch": branch, "reused": True,
            }
        branch_exists = False
        try:
            branch_ref = await self.request(
                "GET", repo_path + "/git/ref/heads/" + quote(branch, safe="/"), token
            )
            parent_sha = str(branch_ref.get("object", {}).get("sha") or "")
            if not re.fullmatch(r"[0-9a-f]{40}", parent_sha):
                raise RuntimeError("GitHub did not return a valid existing branch commit SHA.")
            branch_exists = True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            parent_sha = task_base_sha
        base_commit_data = await self.request("GET", repo_path + "/git/commits/" + parent_sha, token)
        base_tree_sha = str(base_commit_data.get("tree", {}).get("sha") or "")
        if not re.fullmatch(r"[0-9a-f]{40}", base_tree_sha):
            raise RuntimeError("GitHub did not return a valid task base tree SHA.")
        tree_entries: list[dict[str, Any]] = []
        for change in changes:
            path = change.path.replace("\\", "/").strip("/")
            if change.status == "DELETED":
                tree_entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
                continue
            blob = await self.request(
                "POST", repo_path + "/git/blobs", token,
                json={"content": change.content or "", "encoding": "utf-8"},
            )
            blob_sha = blob.get("sha")
            if not isinstance(blob_sha, str):
                raise RuntimeError(f"GitHub did not create a blob for {path}.")
            tree_entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob_sha})
        tree = await self.request(
            "POST", repo_path + "/git/trees", token,
            json={"base_tree": base_tree_sha, "tree": tree_entries},
        )
        tree_sha = tree.get("sha")
        if not isinstance(tree_sha, str):
            raise RuntimeError("GitHub did not create the task tree.")
        commit = await self.request(
            "POST", repo_path + "/git/commits", token,
            json={"message": title[:120], "tree": tree_sha, "parents": [parent_sha]},
        )
        commit_sha = commit.get("sha")
        if not isinstance(commit_sha, str):
            raise RuntimeError("GitHub did not create the task commit.")
        if branch_exists:
            await self.request(
                "PATCH", repo_path + "/git/refs/heads/" + quote(branch, safe="/"), token,
                json={"sha": commit_sha, "force": False},
            )
        else:
            await self.request(
                "POST", repo_path + "/git/refs", token,
                json={"ref": "refs/heads/" + branch, "sha": commit_sha},
            )
        body = (
            "## Automated implementation\n\n" + summary[:12000]
            + "\n\n## M_P_A execution record\n"
            + f"- Task: {task_id}\n- Task base commit: {task_base_sha}\n"
            + f"- Commit parent: {parent_sha}\n- Worker branch: {branch}\n"
            + f"- Changed files: {len(changes)}\n\n"
            + "This pull request was created by the M_P_A worker. "
            + "CI and human review are required. No merge was performed."
        )
        pull = await self.request(
            "POST", repo_path + "/pulls", token,
            json={"title": title[:240], "head": branch, "base": base_branch, "body": body, "draft": False},
        )
        return {
            "status": "created", "number": pull.get("number"), "url": pull.get("html_url"),
            "branch": branch, "commit_sha": commit_sha, "base_sha": task_base_sha,
            "commit_parent_sha": parent_sha, "reused": False,
        }
