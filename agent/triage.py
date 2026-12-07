"""LangGraph triage agent.

incident -> retrieve runbook context -> draft plan (GitHub Models) -> validate plan
-> write incident_read_model (idempotent RPC) -> produce Plan event.

The Kafka consumer calls :func:`handle`. Run ``python agent/triage.py --seed-runbooks``
once to embed the markdown files under ``runbooks/`` into Supabase.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

import requests
from langgraph.graph import END, StateGraph
from openai import OpenAI

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kafka.producer import now_ms, produce_event, stable_id

GITHUB_MODELS_BASE_URL = "https://models.github.ai/inference"
GITHUB_MODELS_MODEL = os.environ.get("GITHUB_MODELS_MODEL", "openai/gpt-4o-mini")
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
EMBEDDING_DIM = 384
AGENT_VERSION = "triage-1.0.0"
ALLOWED_ACTIONS = ("comment_on_issue", "open_runbook_pr")
RUNBOOK_DIR = REPO_ROOT / "runbooks"

_embedder = None


class TriageState(TypedDict, total=False):
    incident: dict[str, Any]
    context: list[dict[str, Any]]
    plan: dict[str, Any]
    notes: list[str]


# ---------------------------------------------------------------------------
# Infrastructure helpers
# ---------------------------------------------------------------------------


def supabase_rpc(function_name: str, payload: dict[str, Any]) -> Any:
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    response = requests.post(
        f"{base}/rest/v1/rpc/{function_name}",
        json=payload,
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        timeout=30,
    )
    if response.status_code >= 300:
        raise RuntimeError(
            f"supabase rpc {function_name} failed: "
            f"{response.status_code} {response.text[:500]}"
        )
    if not response.content:
        return None
    return response.json()


def embed_text(text: str) -> list[float]:
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer

        _embedder = SentenceTransformer(EMBEDDING_MODEL, device="cpu")
    vector = _embedder.encode([text], normalize_embeddings=True)[0]
    if len(vector) != EMBEDDING_DIM:
        raise RuntimeError(f"embedding dimension {len(vector)} != {EMBEDDING_DIM}")
    return [float(value) for value in vector]


def vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.6f}" for value in vector) + "]"


def iso_ms(value: int) -> str:
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Graph nodes
# ---------------------------------------------------------------------------


def retrieve_context(state: TriageState) -> TriageState:
    incident = state["incident"]
    notes = list(state.get("notes", []))
    query = f"{incident.get('title', '')}. {incident.get('description', '')}".strip()
    try:
        embedding = embed_text(query or incident.get("service", "incident"))
        result = supabase_rpc(
            "match_runbooks",
            {
                "query_embedding": vector_literal(embedding),
                "match_count": 3,
                "filter_service": incident.get("service"),
            },
        )
        return {"context": result or [], "notes": notes}
    except Exception as exc:  # context is helpful, not fatal
        notes.append(f"retrieval_failed: {type(exc).__name__}")
        return {"context": [], "notes": notes}


def _fallback_plan(incident: dict[str, Any], context: list[dict[str, Any]]) -> dict[str, Any]:
    runbook_slug = context[0]["slug"] if context else ""
    action = "open_runbook_pr" if runbook_slug else "comment_on_issue"
    return {
        "action": action,
        "target": (incident.get("environment") or "staging").lower(),
        "rationale": "Deterministic fallback: no model response available.",
        "confidence": 0.35,
        "runbook_slug": runbook_slug,
        "comment_body": (
            f"Incident {incident.get('incident_id')} on {incident.get('service')}: "
            f"{incident.get('title')}. Manual review required."
        ),
    }


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("model response did not contain a JSON object")
    return json.loads(text[start : end + 1])


def draft_plan(state: TriageState) -> TriageState:
    incident = state["incident"]
    context = state.get("context", [])
    notes = list(state.get("notes", []))
    token = os.environ.get("GITHUB_TOKEN", "").strip()

    if not token:
        notes.append("github_models_skipped: GITHUB_TOKEN missing")
        return {"plan": _fallback_plan(incident, context), "notes": notes}

    context_block = "\n\n".join(
        f"[runbook:{item.get('slug')}] {item.get('title')}\n{item.get('content', '')[:1200]}"
        for item in context
    ) or "No runbook matched."

    system_prompt = (
        "You are SelfHeal's triage agent for a software operations team. "
        "Return only a JSON object with keys: action, target, rationale, confidence, "
        "runbook_slug, comment_body. "
        "action must be exactly one of: comment_on_issue, open_runbook_pr. "
        "Never propose destructive operations, restarts, scaling, or cloud API calls. "
        "target is the deployment target and must be one of: production, staging, development. "
        "confidence is a number from 0 to 1. Keep rationale under 80 words."
    )
    user_prompt = (
        f"Incident:\n{json.dumps(incident, indent=2, sort_keys=True)}\n\n"
        f"Matched runbooks:\n{context_block}\n"
    )

    try:
        client = OpenAI(base_url=GITHUB_MODELS_BASE_URL, api_key=token, timeout=60)
        response = client.chat.completions.create(
            model=GITHUB_MODELS_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            max_tokens=700,
            response_format={"type": "json_object"},
        )
        draft = _extract_json(response.choices[0].message.content or "{}")
        notes.append("github_models_ok")
        return {"plan": draft, "notes": notes}
    except Exception as exc:
        notes.append(f"github_models_failed: {type(exc).__name__}")
        return {"plan": _fallback_plan(incident, context), "notes": notes}


def validate_plan(state: TriageState) -> TriageState:
    incident = state["incident"]
    draft = state.get("plan") or _fallback_plan(incident, state.get("context", []))

    action = str(draft.get("action", "")).strip().lower()
    if action not in ALLOWED_ACTIONS:
        action = "comment_on_issue"

    target = str(draft.get("target") or incident.get("environment") or "staging").strip().lower()
    if target not in ("production", "staging", "development"):
        target = "staging"

    try:
        confidence = float(draft.get("confidence", 0.3))
    except (TypeError, ValueError):
        confidence = 0.3
    confidence = max(0.0, min(1.0, confidence))

    plan_id = stable_id("plan", incident["incident_id"], AGENT_VERSION)
    plan = {
        "event_id": stable_id("plan-event", plan_id),
        "plan_id": plan_id,
        "incident_id": incident["incident_id"],
        "service": incident.get("service", "unknown"),
        "environment": (incident.get("environment") or "staging").lower(),
        "action": action,
        "target": target,
        "rationale": str(draft.get("rationale") or "No rationale returned.")[:2000],
        "confidence": confidence,
        "runbook_slug": str(draft.get("runbook_slug") or "")[:200],
        "comment_body": str(draft.get("comment_body") or "")[:8000],
        "approved": bool(incident.get("approved", False)),
        "agent_version": AGENT_VERSION,
        "schema_version": "1",
        "created_at": now_ms(),
    }
    return {"plan": plan, "notes": list(state.get("notes", []))}


def build_graph():
    graph = StateGraph(TriageState)
    graph.add_node("retrieve_context", retrieve_context)
    graph.add_node("draft_plan", draft_plan)
    graph.add_node("validate_plan", validate_plan)
    graph.set_entry_point("retrieve_context")
    graph.add_edge("retrieve_context", "draft_plan")
    graph.add_edge("draft_plan", "validate_plan")
    graph.add_edge("validate_plan", END)
    return graph.compile()


_GRAPH = None


def triage_incident(incident: dict[str, Any]) -> dict[str, Any]:
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    result = _GRAPH.invoke({"incident": incident, "notes": []})
    return result["plan"]


# ---------------------------------------------------------------------------
# Consumer entry point
# ---------------------------------------------------------------------------


def handle(incident: dict[str, Any]) -> None:
    """Called by kafka.consumer. Must not return until Supabase write succeeds."""
    plan = triage_incident(incident)

    supabase_rpc(
        "write_incident_read_model",
        {
            "p": {
                "event_id": incident["event_id"],
                "incident_id": incident["incident_id"],
                "service": incident.get("service", "unknown"),
                "severity": incident.get("severity", "sev4"),
                "title": incident.get("title", ""),
                "environment": (incident.get("environment") or "staging").lower(),
                "detected_at": int(incident.get("detected_at") or now_ms()),
                "triage_summary": plan["rationale"],
                "runbook_slug": plan["runbook_slug"],
                "plan_id": plan["plan_id"],
            }
        },
    )

    delivered = produce_event("plans", plan, key=plan["incident_id"])
    print(
        json.dumps(
            {
                "level": "info",
                "msg": "triage_complete",
                "incident_id": plan["incident_id"],
                "plan_id": plan["plan_id"],
                "action": plan["action"],
                "target": plan["target"],
                "offset": delivered.get("offset"),
            },
            sort_keys=True,
        )
    )


# ---------------------------------------------------------------------------
# Runbook seeding
# ---------------------------------------------------------------------------


def seed_runbooks() -> None:
    if not RUNBOOK_DIR.is_dir():
        raise RuntimeError(f"runbook directory not found: {RUNBOOK_DIR}")

    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

    for path in sorted(RUNBOOK_DIR.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        first_line = content.splitlines()[0].strip() if content.splitlines() else path.stem
        title = first_line.lstrip("# ").strip() or path.stem
        embedding = embed_text(f"{title}\n{content}")
        body = {
            "slug": path.stem,
            "title": title,
            "service": "*",
            "environment": "*",
            "content": content,
            "embedding": vector_literal(embedding),
        }
        response = requests.post(
            f"{base}/rest/v1/runbooks?on_conflict=slug",
            json=body,
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
            timeout=60,
        )
        if response.status_code >= 300:
            raise RuntimeError(
                f"runbook seed failed for {path.name}: "
                f"{response.status_code} {response.text[:400]}"
            )
        print(json.dumps({"level": "info", "msg": "runbook_seeded", "slug": path.stem}))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SelfHeal triage agent")
    parser.add_argument("--seed-runbooks", action="store_true")
    parser.add_argument("--embed-check", action="store_true")
    args = parser.parse_args(argv)

    if args.embed_check:
        print(json.dumps({"model": EMBEDDING_MODEL, "dim": len(embed_text("selfheal"))}))
        return 0
    if args.seed_runbooks:
        seed_runbooks()
        return 0
    parser.error("nothing to do: pass --seed-runbooks or --embed-check; runtime entry is handle()")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
