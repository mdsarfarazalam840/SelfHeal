"""PostgREST access helper shared by the agent and the workflow handlers.

Supabase issues two shapes of server key and they need different headers:

  * legacy ``service_role`` JWT (starts with ``eyJ``): ``apikey`` plus
    ``Authorization: Bearer``.
  * new secret key (``sb_secret_...``): ``apikey`` only. The platform tries to
    parse the ``Authorization`` header as a JWT and rejects opaque keys with
    ``401 Invalid API key``, so sending both breaks the request.

Keeping this in one place means the triage agent, the runbook seeder, and the
policy/remediate handlers all authenticate the same way.
"""

from __future__ import annotations

import os
from typing import Any

import requests


def service_key() -> str:
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is not set")
    return key


def auth_headers(key: str | None = None, **extra: str) -> dict[str, str]:
    """Headers for a trusted server call, valid for both key shapes."""
    key = (key or service_key()).strip()
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    headers.update(extra)
    return headers


def key_shape(key: str | None = None) -> str:
    """Non-secret facts about the configured key, for 401 diagnostics.

    Never includes the key itself: only its length and structural class, which
    is enough to tell a masked paste from a wrong-project or truncated key.
    """
    key = (key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")).strip()
    if not key:
        return "key_missing"
    if key.startswith("sb_secret_"):
        kind = "new_secret"
    elif key.startswith("sb_publishable_"):
        kind = "publishable"
    elif key.startswith("eyJ") and key.count(".") == 2:
        kind = "legacy_jwt"
    else:
        kind = "unknown"
    facts = [f"kind={kind}", f"len={len(key)}"]
    if any(char.isspace() for char in key):
        facts.append("has_whitespace")
    if "\n" in key:
        facts.append(f"newlines={key.count(chr(10))}")
    if "\r" in key:
        facts.append(f"carriage_returns={key.count(chr(13))}")
    if " " in key:
        facts.append(f"spaces={key.count(' ')}")
    if '"' in key or "'" in key:
        facts.append("has_quote")
    if "://" in key:
        facts.append("has_url_scheme")
    if "=" in key:
        facts.append("has_equals")
    if ":" in key:
        facts.append("has_colon")
    if "*" in key or "\u2026" in key:
        facts.append("looks_masked")
    return " ".join(facts)


def rpc(function_name: str, payload: dict[str, Any], timeout: int = 30) -> Any:
    """Call a PostgREST RPC and raise on any non-2xx response."""
    base = os.environ["SUPABASE_URL"].rstrip("/")
    response = requests.post(
        f"{base}/rest/v1/rpc/{function_name}",
        json=payload,
        headers=auth_headers(),
        timeout=timeout,
    )
    if response.status_code >= 300:
        raise RuntimeError(
            f"supabase rpc {function_name} failed: "
            f"{response.status_code} {response.text[:500]} [{key_shape()}]"
        )
    if not response.content:
        return None
    return response.json()
