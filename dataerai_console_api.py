"""Small compatibility client for Console fields missing from the beta SDK.

The published beta CLI remains the source of authentication.  This module only
reads its existing credential entry long enough to call Console endpoints that
the current Python SDK does not yet expose (collection creation and asset
``record_type`` updates).  Tokens are never printed or written by this module.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


_GO_KEYRING_PREFIX = "go-keyring-base64:"


class DataeraiConsoleError(RuntimeError):
    """A sanitized Console API failure that never includes credentials."""


def _decode_credentials(raw: str) -> dict[str, Any]:
    value = raw.strip()
    if value.startswith(_GO_KEYRING_PREFIX):
        encoded = value.removeprefix(_GO_KEYRING_PREFIX)
        value = base64.b64decode(encoded).decode("utf-8")
    payload = json.loads(value)
    if not isinstance(payload, dict):
        raise ValueError("Dataerai credentials must be a JSON object")
    if not payload.get("access_token") or not payload.get("server_url"):
        raise ValueError("Dataerai credentials are missing access_token or server_url")
    return payload


def _credential_file_candidates() -> list[Path]:
    candidates: list[Path] = []
    if os.getenv("XDG_CONFIG_HOME"):
        candidates.append(Path(os.environ["XDG_CONFIG_HOME"]) / "dataerai" / "credentials")
    candidates.extend(
        [
            Path.home() / ".config" / "dataerai" / "credentials",
            Path.home() / "Library" / "Application Support" / "dataerai" / "credentials",
        ]
    )
    return candidates


def load_cli_credentials() -> dict[str, Any]:
    """Load the CLI credential entry without exposing its token to the caller UI."""

    env_value = os.getenv("DATAERAI_CREDENTIALS_JSON")
    if env_value:
        return _decode_credentials(env_value)

    if sys.platform == "darwin":
        completed = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-s",
                "dataerai",
                "-a",
                "auth",
                "-w",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            return _decode_credentials(completed.stdout)

    for path in _credential_file_candidates():
        if path.is_file():
            return _decode_credentials(path.read_text(encoding="utf-8"))

    raise RuntimeError(
        "Could not read the Dataerai CLI credential store. Run `dataerai auth "
        "login`, or provide DATAERAI_CREDENTIALS_JSON in a headless environment."
    )


class DataeraiConsoleAPI:
    """Authenticated subset of the Console API needed by notebook capture."""

    def __init__(self) -> None:
        self._credentials = load_cli_credentials()

    def _reload_credentials(self) -> None:
        self._credentials = load_cli_credentials()

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        query: dict[str, str] | None = None,
    ) -> Any:
        for attempt in range(2):
            server = str(self._credentials["server_url"]).rstrip("/")
            url = f"{server}{path}"
            if query:
                url = f"{url}?{urlencode(query)}"
            body = None
            headers = {
                "Authorization": f"Bearer {self._credentials['access_token']}",
                "Accept": "application/json",
            }
            if payload is not None:
                body = json.dumps(payload).encode("utf-8")
                headers["Content-Type"] = "application/json"
            request = Request(url, data=body, headers=headers, method=method)
            try:
                with urlopen(request, timeout=30) as response:
                    raw = response.read()
                return json.loads(raw) if raw else None
            except HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    self._reload_credentials()
                    continue
                detail = exc.read().decode("utf-8", errors="replace")[:1000]
                raise DataeraiConsoleError(
                    f"{method} {path}: HTTP {exc.code}: {detail}"
                ) from exc
            except URLError as exc:
                raise DataeraiConsoleError(f"{method} {path}: {exc.reason}") from exc
        raise AssertionError("unreachable")

    def find_owned_project(
        self,
        name: str,
        *,
        owner_id: str,
        description: str,
    ) -> dict[str, Any] | None:
        payload = self._request(
            "GET",
            "/api/projects/",
            query={"access_scope": "home", "q": name},
        )
        items = payload.get("results", []) if isinstance(payload, dict) else payload
        exact = [
            item
            for item in (items or [])
            if item.get("name") == name and str(item.get("owner_id")) == owner_id
        ]
        marked = [item for item in exact if item.get("description") == description]
        candidates = marked or exact
        return min(candidates, key=lambda item: item.get("created_at", "")) if candidates else None

    def create_collection(
        self,
        *,
        title: str,
        description: str,
        tags: list[str],
        owner_type: str = "project",
        owner_id: str | None = None,
        project_id: str | None = None,
        parent_id: str | None = None,
        types: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a collection owned by a project or by a user.

        ``project_id`` is the original project-only signature, kept so existing
        callers do not change. A Collection is owned by exactly one of a user or
        a project (the ``collection_owner_xor`` constraint), and ``parent_id`` is
        optional -- a user-owned collection with no parent is a valid top-level
        grouping root, which is what a per-notebook collection wants to be.
        """

        if project_id is not None:
            owner_type, owner_id = "project", project_id
        if not owner_id:
            raise ValueError("create_collection requires owner_id (or project_id)")

        payload: dict[str, Any] = {
            "title": title,
            "description": description,
            "tags": tags,
            "type": list(types) if types is not None else ["notebook-run", "simulation"],
            "owner_type": owner_type,
            "owner_id": owner_id,
        }
        if parent_id is not None:
            payload["parent_id"] = parent_id
        return self._request("POST", "/api/collections/", payload=payload)

    def find_collection(self, title: str, *, owner_id: str) -> dict[str, Any] | None:
        """Find an existing collection by exact title under one owner.

        Keeps a per-notebook collection stable across runs: the second run must
        land in the first run's collection, not create a near-duplicate beside it.
        """

        payload = self._request("GET", "/api/collections/", query={"q": title})
        items = payload.get("results", []) if isinstance(payload, dict) else payload
        exact = [
            item
            for item in (items or [])
            if item.get("title") == title and str(item.get("owner_id")) == str(owner_id)
        ]
        return min(exact, key=lambda item: item.get("created_at", "")) if exact else None

    def set_record_type(self, asset_id: str, record_type: str) -> None:
        self._request(
            "PATCH",
            f"/api/assets/{asset_id}/",
            payload={"record_type": record_type},
        )


__all__ = ["DataeraiConsoleAPI", "DataeraiConsoleError", "load_cli_credentials"]
