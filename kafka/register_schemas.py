"""Register every Avro schema under its Karapace subject.

Idempotent: an already-registered schema with the same definition is left alone, so
workflows can run this on every execution without creating versions.

Usage:
    python -m kafka.register_schemas
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from confluent_kafka.schema_registry import Schema, SchemaRegistryError

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kafka.producer import SCHEMA_DIR, TOPIC_SCHEMAS, build_registry_client


def register_all() -> list[dict]:
    client = build_registry_client()
    results: list[dict] = []

    for topic, (filename, subject) in TOPIC_SCHEMAS.items():
        path = SCHEMA_DIR / filename
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw)

        if parsed.get("type") != "record":
            raise ValueError(f"{filename}: root type must be 'record'")
        if parsed.get("name") != topic_to_record_name(topic):
            raise ValueError(f"{filename}: record name does not match topic {topic}")

        try:
            latest = client.get_latest_version(subject)
        except SchemaRegistryError as exc:
            if exc.http_status_code != 404:
                raise
            latest = None

        if latest is not None and json.loads(latest.schema.schema_str) == parsed:
            results.append(
                {
                    "topic": topic,
                    "subject": subject,
                    "version": latest.version,
                    "schema_id": latest.schema_id,
                    "status": "unchanged",
                }
            )
            continue

        registered = client.register_schema(
            subject, Schema(raw, schema_type="AVRO")
        )
        latest_after = client.get_latest_version(subject)
        results.append(
            {
                "topic": topic,
                "subject": subject,
                "version": latest_after.version,
                "schema_id": registered.schema_id,
                "status": "registered",
            }
        )

    return results


def topic_to_record_name(topic: str) -> str:
    return {
        "incidents": "Incident",
        "plans": "Plan",
        "decisions": "Decision",
        "remediations": "Remediation",
    }[topic]


def main() -> int:
    for row in register_all():
        print(json.dumps(row, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
