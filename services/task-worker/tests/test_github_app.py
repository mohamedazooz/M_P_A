import asyncio
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from mpa_task_worker import activities

from mpa_task_worker.github_app import (
    GitHubAppClient,
    GitHubChange,
    repository_parts,
    validate_change,
)


def test_repository_parts_accepts_https_git_urls() -> None:
    assert repository_parts("https://github.com/acme/project.git") == (
        "acme",
        "project",
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/acme/project",
        "https://github.com/acme/project/issues",
        "https://user:token@github.com/acme/project",
        "https://github.com/acme/project?token=secret",
        "https://github.com:8443/acme/project",
        "https://github.com:invalid/acme/project",
    ],
)
def test_repository_parts_rejects_non_repository_urls(url: str) -> None:
    with pytest.raises(ValueError):
        repository_parts(url)


def test_validate_change_accepts_safe_text_file() -> None:
    validate_change(
        GitHubChange(path="src/main.py", status="UPDATED", content="print('safe')\n")
    )


@pytest.mark.parametrize(
    "path",
    [
        "../outside.txt",
        "/etc/passwd",
        r"C:\Windows\system.ini",
        ".env",
        "config/.env.production",
        "config/.env.staging",
        ".secrets/api.json",
        "certs/server.pem",
        ".github/workflows/deploy.yml",
        ".ssh/config",
        ".npmrc",
        ".netrc",
        "id_ed25519",
    ],
)
def test_validate_change_rejects_unsafe_paths(path: str) -> None:
    with pytest.raises(ValueError):
        validate_change(GitHubChange(path=path, status="ADDED", content="safe"))


@pytest.mark.parametrize(
    "secret",
    [
        "OPENROUTER_API_KEY=" + "sk-or-v1-" + "A" * 24,
        "GITHUB_TOKEN=" + "ghp_" + "A" * 24,
        "PRIVATE_KEY=" + "-----BEGIN " + "PRIVATE KEY-----",
        "AWS_ACCESS_KEY_ID=" + "AKIA" + "A" * 16,
        "SLACK_TOKEN=" + "xoxb-" + "A" * 24,
        "OPENROUTER_API_KEY=" + "private-value-" + "A" * 24,
    ],
)
def test_validate_change_rejects_common_secret_patterns(secret: str) -> None:
    with pytest.raises(ValueError):
        validate_change(GitHubChange(path="config/settings.txt", status="UPDATED", content=secret))


def test_deleted_file_does_not_require_content() -> None:
    validate_change(GitHubChange(path="old.txt", status="DELETED", content=None))


class FakeGitHubAppClient(GitHubAppClient):
    def __init__(self, existing_pr: bool = False) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.existing_pr = existing_pr

    async def installation_token(self, repository: str) -> str:
        assert repository == "project"
        return "short-lived-test-token"

    async def request(
        self, method: str, path: str, token: str, **kwargs: Any
    ) -> Any:
        self.calls.append((method, path, kwargs))
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "a" * 40}}
        if path.endswith("/pulls") and method == "GET":
            if self.existing_pr:
                return [{"number": 17, "html_url": "https://github.com/acme/project/pull/17"}]
            return []
        if "/git/ref/heads/mpa/agent-" in path and method == "GET":
            request = httpx.Request("GET", "https://api.github.com" + path)
            response = httpx.Response(404, request=request)
            raise httpx.HTTPStatusError("not found", request=request, response=response)
        if path.endswith("/git/commits/" + "a" * 40):
            return {"tree": {"sha": "b" * 40}}
        if path.endswith("/git/blobs"):
            return {"sha": "c" * 40}
        if path.endswith("/git/trees"):
            return {"sha": "d" * 40}
        if path.endswith("/git/commits") and method == "POST":
            return {"sha": "e" * 40}
        if path.endswith("/git/refs") and method == "POST":
            return {"ref": "refs/heads/mpa/agent-test"}
        if path.endswith("/pulls") and method == "POST":
            return {"number": 18, "html_url": "https://github.com/acme/project/pull/18"}
        raise AssertionError(f"Unexpected GitHub API request: {method} {path}")


def test_create_pull_request_uses_scoped_branch_and_never_merges() -> None:
    client = FakeGitHubAppClient()
    result = asyncio.run(client.create_pull_request(
        repository_url="https://github.com/acme/project",
        base_branch="main",
        base_commit="a" * 40,
        task_id="12345678-1234-1234-1234-123456789012",
        title="Automated task",
        summary="Unit-tested implementation",
        changes=[GitHubChange(path="src/app.py", status="UPDATED", content="print('ok')\n")],
    ))
    methods = [method for method, _, _ in client.calls]
    assert result["status"] == "created"
    assert result["url"] == "https://github.com/acme/project/pull/18"
    assert "POST" in methods
    assert not any("/merges" in path for _, path, _ in client.calls)


def test_existing_pull_request_is_reused_without_new_commit() -> None:
    client = FakeGitHubAppClient(existing_pr=True)
    result = asyncio.run(client.create_pull_request(
        repository_url="https://github.com/acme/project",
        base_branch="main",
        base_commit="a" * 40,
        task_id="12345678-1234-1234-1234-123456789012",
        title="Automated task",
        summary="Unit-tested implementation",
        changes=[GitHubChange(path="src/app.py", status="UPDATED", content="print('ok')\n")],
    ))
    assert result["reused"] is True
    assert result["number"] == 17
    assert not any(path.endswith("/git/blobs") for _, path, _ in client.calls)



def test_validate_change_rejects_oversized_file() -> None:
    with pytest.raises(ValueError, match="2 MiB"):
        validate_change(
            GitHubChange(
                path="artifacts/large.txt",
                status="ADDED",
                content="x" * (2 * 1024 * 1024 + 1),
            )
        )



def test_env_example_template_is_allowed() -> None:
    validate_change(
        GitHubChange(
            path=".env.example",
            status="UPDATED",
            content="OPENROUTER_API_KEY=\\n",
        )
    )


def test_github_git_auth_accepts_mounted_private_key_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    key_path = tmp_path / "github-app.pem"
    key_path.write_text("test-private-key", encoding="utf-8")
    settings = SimpleNamespace(
        github_app_id="12345",
        github_app_installation_id="67890",
        github_app_private_key=SecretStr(""),
        github_app_private_key_path=key_path,
    )
    monkeypatch.setattr(activities, "get_settings", lambda: settings)

    class FileBackedGitHubAppClient:
        async def installation_token(self, repository: str) -> str:
            assert repository == "project"
            return "short-lived-test-token"

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(activities, "GitHubAppClient", FileBackedGitHubAppClient)

    result = asyncio.run(
        activities._github_git_auth_env("https://github.com/acme/project.git")
    )

    assert result is not None
    assert result["GIT_CONFIG_COUNT"] == "1"
    assert result["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert "short-lived-test-token" in __import__("base64").b64decode(
        result["GIT_CONFIG_VALUE_0"].split("basic ", 1)[1]
    ).decode()


def test_github_git_auth_fails_clearly_for_missing_configured_key_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    settings = SimpleNamespace(
        github_app_id="12345",
        github_app_installation_id="67890",
        github_app_private_key=SecretStr(""),
        github_app_private_key_path=tmp_path / "missing.pem",
    )
    monkeypatch.setattr(activities, "get_settings", lambda: settings)

    with pytest.raises(RuntimeError, match="private-key file does not exist"):
        asyncio.run(
            activities._github_git_auth_env("https://github.com/acme/project.git")
        )
