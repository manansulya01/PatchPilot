from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from .config import get_settings


class GitHubAPIError(RuntimeError):
    def __init__(self, status_code: int, message: str, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class GitHubClient:
    def __init__(self, token: str | None = None, base_url: str | None = None, transport: httpx.BaseTransport | None = None):
        settings = get_settings()
        self.base_url = (base_url or settings.github_api_base).rstrip("/")
        self.token = token
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "PatchPilot"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _request(self, method: str, path: str, **kwargs) -> Any:
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        with httpx.Client(timeout=20.0, transport=self.transport, follow_redirects=True) as client:
            resp = client.request(method, url, headers=self._headers(), **kwargs)
        if resp.status_code >= 400:
            msg = resp.text[:500]
            try:
                data = resp.json()
                if isinstance(data, dict) and data.get("message"):
                    msg = str(data["message"])
            except Exception:
                data = None
            raise GitHubAPIError(resp.status_code, msg, payload=data)
        if resp.status_code == 204:
            return None
        return resp.json()

    def get_authenticated_user(self) -> dict[str, Any]:
        return self._request("GET", "/user")

    def list_repos(self, per_page: int = 100) -> list[dict[str, Any]]:
        repos: list[dict[str, Any]] = []
        page = 1
        while True:
            batch = self._request("GET", "/user/repos", params={"per_page": per_page, "page": page, "sort": "updated"})
            if not isinstance(batch, list) or not batch:
                break
            repos.extend(batch)
            if len(batch) < per_page:
                break
            page += 1
            if page > 10:  # bounded
                break
        return repos

    def get_repo(self, full_name: str) -> dict[str, Any]:
        return self._request("GET", f"/repos/{full_name}")


def build_github_oauth_url(state: str) -> str:
    settings = get_settings()
    if not settings.github_client_id:
        raise ValueError("GitHub OAuth client ID not configured.")
    params = {
        "client_id": settings.github_client_id,
        "state": state,
        "scope": "read:user repo",
    }
    if settings.github_redirect_uri:
        params["redirect_uri"] = settings.github_redirect_uri
    return "https://github.com/login/oauth/authorize?" + urlencode(params)


def exchange_github_oauth_code(code: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    settings = get_settings()
    if not settings.github_client_id or not settings.github_client_secret:
        raise ValueError("GitHub OAuth client credentials not configured.")
    data = {
        "client_id": settings.github_client_id,
        "client_secret": settings.github_client_secret,
        "code": code,
    }
    if settings.github_redirect_uri:
        data["redirect_uri"] = settings.github_redirect_uri
    with httpx.Client(timeout=20.0, transport=transport) as client:
        resp = client.post("https://github.com/login/oauth/access_token", data=data, headers={"Accept": "application/json"})
    if resp.status_code >= 400:
        raise GitHubAPIError(resp.status_code, "GitHub OAuth token exchange failed.")
    payload = resp.json()
    if "error" in payload:
        raise GitHubAPIError(400, str(payload.get("error_description") or payload.get("error")))
    return payload


def generate_github_app_jwt() -> str:
    settings = get_settings()
    if not settings.github_app_id or not settings.github_app_private_key:
        raise ValueError("GitHub App ID/private key not configured.")
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + (9 * 60), "iss": settings.github_app_id}
    key = settings.github_app_private_key.replace("\\n", "\n")
    return jwt.encode(payload, key, algorithm="RS256")


def get_installation_access_token(installation_id: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    settings = get_settings()
    app_jwt = generate_github_app_jwt()
    url = f"{settings.github_api_base.rstrip('/')}/app/installations/{installation_id}/access_tokens"
    with httpx.Client(timeout=20.0, transport=transport) as client:
        resp = client.post(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {app_jwt}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "PatchPilot",
        })
    if resp.status_code >= 400:
        raise GitHubAPIError(resp.status_code, f"GitHub installation token exchange failed: {resp.text[:300]}")
    return resp.json()


def list_installation_repos(token: str, transport: httpx.BaseTransport | None = None) -> list[dict[str, Any]]:
    """List repos accessible to an installation token."""
    settings = get_settings()
    base = settings.github_api_base.rstrip("/")
    repos: list[dict[str, Any]] = []
    page = 1
    with httpx.Client(timeout=20.0, transport=transport, follow_redirects=True) as client:
        while True:
            resp = client.get(f"{base}/installation/repositories", params={"per_page": 100, "page": page}, headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "PatchPilot",
            })
            if resp.status_code >= 400:
                raise GitHubAPIError(resp.status_code, f"GitHub installation repos failed: {resp.text[:300]}")
            data = resp.json()
            batch = data.get("repositories", []) if isinstance(data, dict) else []
            if not batch:
                break
            repos.extend(batch)
            if len(batch) < 100:
                break
            page += 1
            if page > 10:
                break
    return repos
