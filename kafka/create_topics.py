"""Create the five SelfHeal Kafka topics idempotently.

The Aiven free plan does not enable auto-topic creation, and the workflows depend
on the topics existing. Run this once per Kafka service:

    python -m kafka.create_topics

Existing topics are reported and left unchanged. The command exits non-zero only
when a topic is missing and could not be created.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

from kafka.producer import required_env, write_ca_cert

TOPICS: tuple[str, ...] = (
    "incidents",
    "plans",
    "decisions",
    "remediations",
    "heartbeat",
)
PARTITIONS = 2
REPLICATION_FACTOR = 1


def log(level: str, msg: str, **context: Any) -> None:
    print(json.dumps({"level": level, "msg": msg, **context}), flush=True)


def build_admin() -> AdminClient:
    ca_file = write_ca_cert()
    return AdminClient(
        {
            "bootstrap.servers": required_env("KAFKA_BOOTSTRAP_SERVERS"),
            "security.protocol": "SASL_SSL",
            "sasl.mechanism": "SCRAM-SHA-256",
            "sasl.username": required_env("KAFKA_USERNAME"),
            "sasl.password": required_env("KAFKA_PASSWORD"),
            "ssl.ca.location": str(ca_file),
            "client.id": "selfheal-create-topics",
            "request.timeout.ms": 30000,
        }
    )


def main() -> int:
    admin = build_admin()

    requested = [
        NewTopic(topic, num_partitions=PARTITIONS, replication_factor=REPLICATION_FACTOR)
        for topic in TOPICS
    ]
    futures = admin.create_topics(requested, request_timeout=30)

    failed = False
    for topic, future in futures.items():
        try:
            future.result()
            log("info", "topic_created", topic=topic)
        except KafkaException as exc:
            error = exc.args[0]
            if error.code() == KafkaError.TOPIC_ALREADY_EXISTS:
                log("info", "topic_exists", topic=topic)
                continue
            failed = True
            log("error", "topic_create_failed", topic=topic, error=str(error))

    metadata = admin.list_topics(timeout=15)
    log("info", "topics_listed", topics=sorted(metadata.topics))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
