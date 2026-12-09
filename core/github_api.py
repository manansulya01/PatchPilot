from __future__ import annotations

import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from .config import get_settings


class GitHubAPIError(RuntimeError):
    def __init__(
        self,
        status_code: int,
        message: str,
        payload: Any = None,
        *,
        retry_after_seconds: float | None = None,
        rate_limit_reset: float | None = None,
        rate_limit_remaining: int | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload
        self.retry_after_seconds = retry_after_seconds
        self.rate_limit_reset = rate_limit_reset
        self.rate_limit_remaining = rate_limit_remaining


class GitHubRateLimitError(GitHubAPIError):
    """GitHub primary or secondary rate limit exceeded for this response."""


class GitHubTimeoutError(GitHubAPIError):
    """GitHub request timed out before a response was received."""


class GitHubTransportError(GitHubAPIError):
    """GitHub request failed at the transport layer (DNS, connection, TLS, ...)."""


def _header_int(headers: Any, name: str) -> int | None:
    value = headers.get(name) if headers is not None else None
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_retry_after(headers: Any) -> float | None:
    raw = headers.get("retry-after") if headers is not None else None
    if raw is None:
        return None
    raw = str(raw).strip()
    try:
        return float(int(raw))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            delta = (when - datetime.now(timezone.utc)).total_seconds()
            return max(0.0, delta)
    except Exception:
        return None
    return None


def _response_message(resp: httpx.Response) -> tuple[str, Any]:
    data: Any = None
    try:
        data = resp.json()
    except Exception:
        data = None
    if isinstance(data, dict) and data.get("message"):
        return str(data["message"])[:500], data
    return (resp.text or "")[:500], data


def _error_from_response(resp: httpx.Response, fallback_message: str | None = None) -> GitHubAPIError:
    message, data = _response_message(resp)
    if not message:
        message = fallback_message or f"GitHub request failed ({resp.status_code})."
    remaining = _header_int(resp.headers, "x-ratelimit-remaining")
    reset_raw = _header_int(resp.headers, "x-ratelimit-reset")
    retry_after = _parse_retry_after(resp.headers)
    lowered = message.lower()
    is_rate_limit = resp.status_code in {403, 429} and (
        remaining == 0
        or retry_after is not None
        or "rate limit" in lowered
        or "secondary rate" in lowered
        or "abuse detection" in lowered
    )
    kwargs: dict[str, Any] = {
        "retry_after_seconds": retry_after,
        "rate_limit_reset": float(reset_raw) if reset_raw is not None else None,
        "rate_limit_remaining": remaining,
    }
    if is_rate_limit:
        detail = "GitHub rate limit exceeded."
        if retry_after is not None:
            detail += f" Retry after {int(retry_after)} seconds."
        elif reset_raw is not None:
            detail += " Retry after the rate-limit reset time returned by GitHub."
        return GitHubRateLimitError(resp.status_code, detail, payload=data, **kwargs)
    return GitHubAPIError(resp.status_code, message, payload=data, **kwargs)


def _raise_for_error_status(resp: httpx.Response, fallback_message: str | None = None) -> None:
    if resp.status_code >= 400:
        raise _error_from_response(resp, fallback_message)


def _wrap_transport_error(exc: Exception) -> GitHubAPIError:
    if isinstance(exc, httpx.TimeoutException):
        return GitHubTimeoutError(504, "GitHub request timed out. Check network connectivity and retry shortly.")
    return GitHubTransportError(502, f"GitHub request failed due to a network error ({type(exc).__name__}). Check network connectivity and retry shortly.")


def _api_timeout() -> float:
    try:
        return float(get_settings().github_api_timeout_seconds)
    except Exception:
        return 20.0


class GitHubClient:
    def __init__(self, token: str | None = None, base_url: str | None = None, transport: httpx.BaseTransport | None = None, timeout: float | None = None, repo_full_name: str | None = None):
        settings = get_settings()
        self.base_url = (base_url or settings.github_api_base).rstrip("/")
        self.token = token
        self.transport = transport
        self.timeout = float(timeout) if timeout is not None else _api_timeout()
        self.repo_full_name = repo_full_name

    def _headers(self) -> dict[str, str]:
        h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "PatchPilot"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _request(self, method: str, path: str, **kwargs) -> Any:
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=True) as client:
                resp = client.request(method, url, headers=self._headers(), **kwargs)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise _wrap_transport_error(exc) from None
        _raise_for_error_status(resp)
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

    def _repo_prefix(self) -> str:
        if not self.repo_full_name:
            raise ValueError("GitHub repository full name is not configured on this client.")
        return f"/repos/{self.repo_full_name}"

    def get_repository(self) -> dict[str, Any]:
        return self._request("GET", self._repo_prefix())

    def get_branch_sha(self, branch: str) -> str | None:
        data = self._request("GET", f"{self._repo_prefix()}/git/ref/heads/{branch}")
        if isinstance(data, dict):
            obj = data.get("object") or {}
            sha = obj.get("sha")
            return str(sha) if sha else None
        return None

    def get_commit_tree_sha(self, commit_sha: str) -> str | None:
        data = self._request("GET", f"{self._repo_prefix()}/git/commits/{commit_sha}")
        if isinstance(data, dict):
            tree = data.get("tree") or {}
            sha = tree.get("sha")
            return str(sha) if sha else None
        return None

    def create_blob(self, content: str) -> str:
        data = self._request("POST", f"{self._repo_prefix()}/git/blobs", json={"content": content, "encoding": "utf-8"})
        return str((data or {}).get("sha") or "")

    def create_tree(self, base_tree_sha: str, entries: list[dict[str, Any]]) -> str:
        data = self._request("POST", f"{self._repo_prefix()}/git/trees", json={"base_tree": base_tree_sha, "tree": entries})
        return str((data or {}).get("sha") or "")

    def create_commit(self, message: str, tree_sha: str, parents: list[str]) -> str:
        data = self._request("POST", f"{self._repo_prefix()}/git/commits", json={"message": message, "tree": tree_sha, "parents": parents})
        return str((data or {}).get("sha") or "")

    def create_ref(self, ref: str, sha: str) -> dict[str, Any]:
        data = self._request("POST", f"{self._repo_prefix()}/git/refs", json={"ref": ref, "sha": sha})
        return data if isinstance(data, dict) else {}

    def create_pull(self, title: str, body: str, head: str, base: str) -> dict[str, Any]:
        data = self._request("POST", f"{self._repo_prefix()}/pulls", json={"title": title, "body": body, "head": head, "base": base})
        return data if isinstance(data, dict) else {}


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
    try:
        with httpx.Client(timeout=_api_timeout(), transport=transport) as client:
            resp = client.post("https://github.com/login/oauth/access_token", data=data, headers={"Accept": "application/json"})
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise _wrap_transport_error(exc) from None
    _raise_for_error_status(resp, "GitHub OAuth token exchange failed.")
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
    try:
        with httpx.Client(timeout=_api_timeout(), transport=transport) as client:
            resp = client.post(url, headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {app_jwt}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "PatchPilot",
            })
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise _wrap_transport_error(exc) from None
    _raise_for_error_status(resp, "GitHub installation token exchange failed.")
    return resp.json()


def list_installation_repos(token: str, transport: httpx.BaseTransport | None = None) -> list[dict[str, Any]]:
    """List repos accessible to an installation token."""
    settings = get_settings()
    base = settings.github_api_base.rstrip("/")
    repos: list[dict[str, Any]] = []
    page = 1
    try:
        with httpx.Client(timeout=_api_timeout(), transport=transport, follow_redirects=True) as client:
            while True:
                resp = client.get(f"{base}/installation/repositories", params={"per_page": 100, "page": page}, headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {token}",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "PatchPilot",
                })
                _raise_for_error_status(resp, "GitHub installation repos failed.")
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
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise _wrap_transport_error(exc) from None
    return repos
