"""Avro producer for SelfHeal Kafka topics.

Rules enforced here (see .github/skills/selfheal-engineering/SKILL.md):
  * SASL_SSL + SCRAM-SHA-256 + ssl.ca.location
  * CA certificate decoded from KAFKA_CA_CERT_BASE64 into /tmp/ca.pem before the
    client is created
  * AvroSerializer through Karapace, never JSON
  * enable.idempotence=True, acks=all
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from confluent_kafka import KafkaException, Producer
from confluent_kafka.schema_registry import (
    Schema,
    SchemaRegistryClient,
    SchemaRegistryError,
)
from confluent_kafka.schema_registry.avro import AvroSerializer
from confluent_kafka.serialization import MessageField, SerializationContext

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SCHEMA_DIR = REPO_ROOT / "schemas"
CA_PATH = Path("/tmp/ca.pem")

# Fixed namespace: changing it changes every derived ID and breaks idempotency.
ID_NAMESPACE = uuid.UUID("2c4d8f0a-6a1f-5d3e-9a77-5f0f3d9b7c11")

TOPIC_SCHEMAS: dict[str, tuple[str, str]] = {
    "incidents": ("incident.avsc", "incidents-value"),
    "plans": ("plan.avsc", "plans-value"),
    "decisions": ("decision.avsc", "decisions-value"),
    "remediations": ("remediation.avsc", "remediations-value"),
}

_producer: Producer | None = None
_serializers: dict[str, AvroSerializer] = {}


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"required environment variable {name} is not set")
    return value


def now_ms() -> int:
    return int(time.time() * 1000)


def stable_id(*parts: str) -> str:
    """Deterministic UUIDv5 so retries reuse the same event_id."""
    return str(uuid.uuid5(ID_NAMESPACE, "|".join(str(part) for part in parts)))


def write_ca_cert() -> Path:
    """Materialise the Aiven CA before any Kafka client exists."""
    encoded = os.environ.get("KAFKA_CA_CERT_BASE64", "").strip()
    if encoded:
        CA_PATH.parent.mkdir(parents=True, exist_ok=True)
        CA_PATH.write_bytes(base64.b64decode(encoded))
        return CA_PATH

    override = os.environ.get("KAFKA_CA_CERT_FILE", "").strip()
    if override and Path(override).is_file():
        return Path(override)

    raise RuntimeError(
        "KAFKA_CA_CERT_BASE64 is not set; refusing to build a non-TLS Kafka client"
    )


def build_registry_client() -> SchemaRegistryClient:
    raw_url = required_env("KARAPACE_URL")
    parsed = urlsplit(raw_url)
    host = parsed.hostname or ""
    netloc = host if parsed.port is None else f"{host}:{parsed.port}"
    url = urlunsplit(
        (parsed.scheme or "https", netloc, parsed.path, parsed.query, parsed.fragment)
    )

    username = os.environ.get("KARAPACE_USERNAME", "").strip() or (parsed.username or "")
    password = os.environ.get("KARAPACE_PASSWORD", "").strip() or (parsed.password or "")

    conf: dict[str, Any] = {"url": url}
    if username and password:
        conf["basic.auth.user.info"] = f"{username}:{password}"
    return SchemaRegistryClient(conf)


def build_producer() -> Producer:
    ca_file = write_ca_cert()
    conf = {
        "bootstrap.servers": required_env("KAFKA_BOOTSTRAP_SERVERS"),
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-256",
        "sasl.username": required_env("KAFKA_USERNAME"),
        "sasl.password": required_env("KAFKA_PASSWORD"),
        "ssl.ca.location": str(ca_file),
        "enable.idempotence": True,
        "acks": "all",
        "retries": 5,
        "linger.ms": 20,
        "client.id": os.environ.get("KAFKA_CLIENT_ID", "selfheal-producer"),
    }
    return Producer(conf)


def get_producer() -> Producer:
    global _producer
    if _producer is None:
        _producer = build_producer()
    return _producer


def serializer_for_topic(topic: str) -> AvroSerializer:
    if topic in _serializers:
        return _serializers[topic]

    if topic not in TOPIC_SCHEMAS:
        raise ValueError(f"unknown topic {topic!r}; expected one of {sorted(TOPIC_SCHEMAS)}")

    filename, subject = TOPIC_SCHEMAS[topic]
    local_schema = (SCHEMA_DIR / filename).read_text(encoding="utf-8")
    client = build_registry_client()

    try:
        schema_str = client.get_latest_version(subject).schema.schema_str
    except SchemaRegistryError as exc:
        if exc.http_status_code != 404:
            raise
        client.register_schema(subject, Schema(local_schema, schema_type="AVRO"))
        schema_str = local_schema

    serializer = AvroSerializer(client, schema_str)
    _serializers[topic] = serializer
    return serializer


def produce_event(
    topic: str,
    value: dict[str, Any],
    key: str | None = None,
    flush_timeout: float = 30.0,
) -> dict[str, Any]:
    """Serialize and deliver one event. Raises when delivery fails."""
    payload = dict(value)
    if not payload.get("event_id"):
        raise ValueError("event payload must carry a stable event_id")

    serializer = serializer_for_topic(topic)
    context = SerializationContext(topic, MessageField.VALUE)
    encoded = serializer(payload, context)

    producer = get_producer()
    delivered: dict[str, Any] = {"topic": topic, "event_id": payload["event_id"]}
    errors: list[str] = []

    def on_delivery(err, msg) -> None:
        if err is not None:
            errors.append(str(err))
            return
        delivered["partition"] = msg.partition()
        delivered["offset"] = msg.offset()

    producer.produce(
        topic=topic,
        key=key.encode("utf-8") if isinstance(key, str) else key,
        value=encoded,
        on_delivery=on_delivery,
    )
    remaining = producer.flush(flush_timeout)
    if remaining:
        raise KafkaException(f"{remaining} message(s) still queued after flush")
    if errors:
        raise KafkaException(f"delivery failed: {errors[0]}")
    return delivered


def _load_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.payload_file:
        raw = Path(args.payload_file).read_text(encoding="utf-8")
    elif args.payload:
        raw = args.payload
    else:
        raw = sys.stdin.read()
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Produce one Avro-encoded SelfHeal event.")
    parser.add_argument("--topic", required=True, choices=sorted(TOPIC_SCHEMAS))
    parser.add_argument("--payload", help="JSON object")
    parser.add_argument("--payload-file", help="path to a JSON object")
    parser.add_argument("--key", default=None)
    args = parser.parse_args(argv)

    payload = _load_payload(args)
    if not payload.get("event_id"):
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        payload["event_id"] = stable_id(args.topic, canonical)
    payload.setdefault("schema_version", "1")
    if args.topic == "incidents":
        payload.setdefault("detected_at", now_ms())
        payload.setdefault("approved", False)
        payload.setdefault("source", "manual")
        payload.setdefault("runbook_hint", "")
        payload.setdefault("reporter", "github-actions")

    result = produce_event(args.topic, payload, key=args.key)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
