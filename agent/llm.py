"""One OpenAI-compatible client for the whole repository.

GitHub Models was retired on 2026-07-30. Its host now answers every request with
HTTP 200, `Content-Type: text/plain` and the body `OK`, and the OpenAI SDKs return
that string instead of raising. A caller that only checks the status code, or only
wraps the call in `try/except`, sees success while no inference happened. That is
how this repository spent months on a deterministic fallback without noticing.

So every model call goes through `complete_json`, which:

1. refuses a retired host before dialling it,
2. refuses a response that is not a real `ChatCompletion`,
3. refuses an empty completion,
4. parses the JSON object or raises.

Callers are expected to catch the exception and fall back, but the fallback is now
visible in the log rather than silent.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

from openai import OpenAI


def log(level: str, msg: str, **kw: Any) -> None:
    print(json.dumps({"level": level, "msg": msg, **kw}, sort_keys=True), flush=True)

# Hosts that no longer serve inference. A 200 from these is not a completion.
RETIRED_HOSTS = frozenset({
    "models.github.ai",
    "models.inference.ai.azure.com",
})

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"

# Free model slugs are retired and repriced without notice, and free tiers are
# rate-limited per minute, so one hard-coded name is a scheduled outage. These are
# tried in order when the preferred model 404s, 429s or returns nothing. Text models
# only: a vision model returns an empty completion for a text prompt.
FALLBACK_MODELS = (
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "recursive/flint-v1.1:free",
    "particle-ai/particle-1:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
)

# Extra passes over the candidate list. A 429 is usually a per-minute window, so a
# short wait is often enough and is cheaper than failing the whole stage.
MAX_PASSES = 2
RETRY_DELAY_SECONDS = 8.0

# First non-empty of these is used as the bearer token.
TOKEN_ENV_ORDER = (
    "SELFHEAL_LLM_TOKEN",
    "OPENROUTER_API_KEY",
    "HF_TOKEN",
    "HUGGINGFACE_TOKEN",
)


def resolve_provider(base_url: str | None = None) -> tuple[str, str]:
    """Return (base_url, token), refusing a retired host or a missing token."""
    resolved = (base_url or os.environ.get("SELFHEAL_LLM_BASE_URL") or DEFAULT_BASE_URL).strip()
    host = resolved.split("//", 1)[-1].split("/", 1)[0]
    if host in RETIRED_HOSTS:
        raise RuntimeError(
            f"{host} was retired on 2026-07-30 and returns a text/plain 'OK' stub; "
            "point SELFHEAL_LLM_BASE_URL at an endpoint that still serves inference"
        )

    token = ""
    for name in TOKEN_ENV_ORDER:
        token = os.environ.get(name, "").strip()
        if token:
            break
    if not token:
        raise RuntimeError(
            "no model token: set OPENROUTER_API_KEY (or SELFHEAL_LLM_TOKEN)"
        )
    return resolved, token


def resolve_model(default: str = DEFAULT_MODEL) -> str:
    return (os.environ.get("SELFHEAL_LLM_MODEL") or default).strip()


def _completion_text(response: Any, base_url: str) -> str:
    if isinstance(response, str):
        raise RuntimeError(
            f"{base_url} returned a plain string, not a completion "
            f"({response[:80]!r}); the endpoint is retired or is not an inference API"
        )
    choices = getattr(response, "choices", None)
    if not choices:
        raise RuntimeError(f"{base_url} returned no choices")
    content = getattr(getattr(choices[0], "message", None), "content", None)
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError(f"{base_url} returned an empty completion")
    return content


def extract_json(text: str) -> dict[str, Any]:
    """Pull the first JSON object out of a model response."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("model response did not contain a JSON object")
    return json.loads(text[start : end + 1])


def complete_json(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
    max_tokens: int = 900,
    temperature: float = 0.1,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Run one chat completion and return the parsed JSON object."""
    resolved_url, token = resolve_provider(base_url)
    client = OpenAI(base_url=resolved_url, api_key=token, timeout=90)

    candidates: list[str] = []
    for name in (model or resolve_model(), *FALLBACK_MODELS):
        if name and name not in candidates:
            candidates.append(name)

    last_error: Exception | None = None
    for attempt in range(MAX_PASSES):
        if attempt:
            time.sleep(RETRY_DELAY_SECONDS)
        for name in candidates:
            try:
                response = client.chat.completions.create(
                    model=name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                parsed = extract_json(_completion_text(response, resolved_url))
                if name != candidates[0]:
                    log("warn", "model_fallback_used", model=name,
                        skipped=candidates[0], attempt=attempt + 1,
                        reason=str(last_error)[:200])
                return parsed
            except Exception as exc:
                last_error = exc
                text = str(exc)
                if "402" in text or "credits" in text.lower():
                    raise RuntimeError(
                        f"{resolved_url} requires payment (402); use a free provider "
                        "such as OpenRouter's :free models or a locally hosted model"
                    ) from exc
                log("warn", "model_attempt_failed", model=name, attempt=attempt + 1,
                    error=text[:200])

    raise RuntimeError(
        f"every candidate model failed on {resolved_url} after {MAX_PASSES} passes: "
        f"{last_error}"
    )
