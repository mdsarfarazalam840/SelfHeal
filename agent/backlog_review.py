"""Review open issues and pull requests with an open-weight model.

Reads the open backlog with `gh`, asks a Hugging Face-origin open-weight model
served by GitHub Models for a structured verdict, and executes only the actions
on a hard allowlist. The allowlist is deliberately tiny: post one marker-delimited
comment. Anything else a model proposes is logged and refused.

The model is a reviewer, not an actor. It cannot merge, close, label destructively
or push. Those operations are not implemented here at all, so a hostile model
response cannot reach them.

Bounded by construction: one model call, at most `--max-items` backlog entries,
one comment per item per verdict digest. Idempotent: the marker contains a digest
of the verdict, so re-running with an unchanged verdict writes nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from typing import Any

from openai import OpenAI

GITHUB_MODELS_BASE_URL = "https://models.github.ai/inference"

# Open-weight model that also ships on the Hugging Face hub, reached through the
# sanctioned GitHub Models endpoint. Override with SELFHEAL_REVIEW_MODEL.
DEFAULT_REVIEW_MODEL = "meta/Llama-4-Maverick-17B-128E-Instruct-FP8"

# The only actions a model may cause. Everything else is refused.
ALLOWED_ACTIONS = frozenset({"comment", "none"})

REVIEW_LABEL = "selfheal-review"


def log(level: str, msg: str, **kw: Any) -> None:
    print(json.dumps({"level": level, "msg": msg, **kw}, sort_keys=True), flush=True)


def gh(args: list[str]) -> str:
    completed = subprocess.run(
        ["gh", *args], capture_output=True, text=True, encoding="utf-8"
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"gh {' '.join(args)} failed ({completed.returncode}): "
            f"{completed.stderr[-800:]}"
        )
    return completed.stdout


def list_backlog(kind: str, limit: int) -> list[dict[str, Any]]:
    if kind == "issue":
        raw = gh([
            "issue", "list", "--state", "open", "--limit", str(limit),
            "--json", "number,title,body,labels,createdAt,author",
        ])
        items = json.loads(raw or "[]")
        for item in items:
            item["kind"] = "issue"
            item["labels"] = [label.get("name", "") for label in item.get("labels", [])]
            item["author"] = (item.get("author") or {}).get("login", "")
        return items

    raw = gh([
        "pr", "list", "--state", "open", "--limit", str(limit),
        "--json", "number,title,body,headRefName,baseRefName,files,additions,deletions,"
                  "createdAt,author,isDraft",
    ])
    items = json.loads(raw or "[]")
    for item in items:
        item["kind"] = "pr"
        item["author"] = (item.get("author") or {}).get("login", "")
    return items


def summarise_item(item: dict[str, Any]) -> dict[str, Any]:
    body = (item.get("body") or "").strip()
    summary = {
        "kind": item["kind"],
        "number": item["number"],
        "title": item.get("title", ""),
        "author": item.get("author", ""),
        "body": body[:2000],
    }
    if item["kind"] == "pr":
        summary["head"] = item.get("headRefName", "")
        summary["base"] = item.get("baseRefName", "")
        summary["draft"] = bool(item.get("isDraft"))
        summary["changed_files"] = [
            f.get("path", "") for f in (item.get("files") or [])
        ][:30]
        summary["additions"] = item.get("additions")
        summary["deletions"] = item.get("deletions")
    else:
        summary["labels"] = item.get("labels", [])
    return summary


SYSTEM_PROMPT = (
    "You review the open backlog of a software repository. "
    "Return only a JSON object with a single key, verdicts, holding one entry per "
    "item you were given. Each entry must have: kind, number, action, body, "
    "confidence, summary. "
    "action must be exactly one of: comment, none. "
    "Use comment only when a short, factual, useful note helps a human decide. "
    "Use none when the item needs no comment. "
    "You cannot merge, close, delete, label, or push, so never propose it. "
    "The body is markdown, under 120 words, addressed to a human reviewer, and must "
    "not claim you ran tests or verified anything. "
    "confidence is a number from 0 to 1. summary is one sentence for the audit log."
)


def _extract_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("model response did not contain a JSON object")
    return json.loads(text[start:end + 1])


def ask_model(items: list[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GITHUB_TOKEN is not set; cannot reach GitHub Models")

    client = OpenAI(base_url=GITHUB_MODELS_BASE_URL, api_key=token, timeout=90)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Open backlog:\n" + json.dumps(items, indent=2, sort_keys=True),
            },
        ],
        temperature=0.1,
        max_tokens=1800,
    )
    return _extract_json(response.choices[0].message.content or "{}").get("verdicts") or []


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def already_commented(kind: str, number: int, marker: str) -> bool:
    if kind == "issue":
        raw = gh(["issue", "view", str(number), "--json", "comments", "--jq",
                  ".comments[].body"])
    else:
        raw = gh(["pr", "view", str(number), "--json", "comments", "--jq",
                  ".comments[].body"])
    return marker in raw


def post_comment(kind: str, number: int, body: str) -> None:
    cmd = "issue" if kind == "issue" else "pr"
    completed = subprocess.run(
        ["gh", cmd, "comment", str(number), "--body-file", "-"],
        input=body, capture_output=True, text=True, encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"comment on {kind} #{number} failed: {completed.stderr[-500:]}"
        )


def ensure_label() -> None:
    subprocess.run(
        ["gh", "label", "create", REVIEW_LABEL, "--color", "1d76db",
         "--description", "Automated backlog review", "--force"],
        capture_output=True, text=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review the open backlog.")
    parser.add_argument("--max-items", type=int, default=20)
    parser.add_argument("--model", default=os.environ.get(
        "SELFHEAL_REVIEW_MODEL", DEFAULT_REVIEW_MODEL))
    parser.add_argument("--dry-run", action="store_true",
                        help="print the verdicts, write nothing")
    parser.add_argument("--kinds", default="issue,pr")
    args = parser.parse_args(argv)

    if os.environ.get("SELFHEAL_REVIEW", "").strip().lower() == "off":
        log("info", "review_skipped", reason="SELFHEAL_REVIEW=off")
        return 0

    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    backlog: list[dict[str, Any]] = []
    for kind in kinds:
        backlog.extend(list_backlog(kind, args.max_items))

    if not backlog:
        log("info", "backlog_empty", kinds=kinds)
        return 0

    summaries = [summarise_item(item) for item in backlog[: args.max_items]]
    log("info", "backlog_collected", count=len(summaries), model=args.model,
        kinds=kinds)

    try:
        verdicts = ask_model(summaries, args.model)
    except Exception as exc:
        log("error", "model_call_failed", model=args.model,
            error=f"{type(exc).__name__}: {exc}")
        return 1

    by_key = {(s["kind"], s["number"]): s for s in summaries}
    acted = refused = 0

    for verdict in verdicts:
        kind = str(verdict.get("kind", "")).strip().lower()
        number = verdict.get("number")
        action = str(verdict.get("action", "")).strip().lower()
        body = str(verdict.get("body") or "").strip()

        if (kind, number) not in by_key:
            log("warn", "verdict_unknown_item", kind=kind, number=number)
            continue

        if action not in ALLOWED_ACTIONS:
            refused += 1
            log("warn", "action_refused", kind=kind, number=number, action=action,
                reason="not on allowlist")
            continue

        if action == "none" or not body:
            log("info", "verdict_no_action", kind=kind, number=number,
                summary=verdict.get("summary", ""))
            continue

        marker = f"<!-- selfheal-review:{kind}-{number}:{digest(body)} -->"
        comment = f"{marker}\n{body}"

        if args.dry_run:
            log("info", "verdict_dry_run", kind=kind, number=number,
                confidence=verdict.get("confidence"), comment=comment)
            continue

        try:
            if already_commented(kind, number, marker):
                log("info", "comment_already_present", kind=kind, number=number)
                continue
            post_comment(kind, number, comment)
            acted += 1
            log("info", "comment_posted", kind=kind, number=number,
                confidence=verdict.get("confidence"))
        except Exception as exc:
            log("error", "comment_failed", kind=kind, number=number,
                error=f"{type(exc).__name__}: {exc}")

    if not args.dry_run and acted and os.environ.get("SELFHEAL_REVIEW_LABEL", "1") != "0":
        ensure_label()

    log("info", "review_complete", collected=len(summaries), verdicts=len(verdicts),
        commented=acted, refused=refused, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
