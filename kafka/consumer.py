"""Bounded Avro consumer for SelfHeal Kafka topics.

Correctness contract:
  * enable.auto.commit=False
  * the handler runs first (Supabase RPC is inside the handler)
  * consumer.commit() runs only after the handler returns without raising
  * a failure exits non-zero without committing, so the message is redelivered

Usage:
    python -m kafka.consumer --topic incidents --group-id selfheal-triage \
        --handler /tmp/handler.py:handle --max-messages 10
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from confluent_kafka import Consumer, KafkaError, KafkaException
from confluent_kafka.schema_registry.avro import AvroDeserializer
from confluent_kafka.serialization import MessageField, SerializationContext

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kafka.producer import build_registry_client, required_env, write_ca_cert

Handler = Callable[[dict[str, Any]], None]


def build_consumer(topic: str, group_id: str) -> Consumer:
    ca_file = write_ca_cert()
    conf = {
        "bootstrap.servers": required_env("KAFKA_BOOTSTRAP_SERVERS"),
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "SCRAM-SHA-256",
        "sasl.username": required_env("KAFKA_USERNAME"),
        "sasl.password": required_env("KAFKA_PASSWORD"),
        "ssl.ca.location": str(ca_file),
        "group.id": group_id,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
        "enable.partition.eof": False,
        "session.timeout.ms": 45000,
        "max.poll.interval.ms": 300000,
        "client.id": f"selfheal-{topic}-consumer",
    }
    consumer = Consumer(conf)
    consumer.subscribe([topic])
    return consumer


def load_handler(spec: str) -> Handler:
    """Accept ``module:func`` or ``/path/to/file.py:func``."""
    module_ref, _, func_name = spec.partition(":")
    if not module_ref or not func_name:
        raise ValueError("handler must be 'module:function' or '/path/file.py:function'")

    if module_ref.endswith(".py"):
        path = Path(module_ref).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"handler module not found: {path}")
        module_spec = importlib.util.spec_from_file_location(
            f"selfheal_handler_{abs(hash(str(path)))}", path
        )
        if module_spec is None or module_spec.loader is None:
            raise ImportError(f"cannot load handler module {path}")
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_spec.name] = module
        module_spec.loader.exec_module(module)
    else:
        module = importlib.import_module(module_ref)

    handler = getattr(module, func_name, None)
    if not callable(handler):
        raise AttributeError(f"{module_ref} has no callable {func_name!r}")
    return handler


def run_bounded(
    topic: str,
    group_id: str,
    handler: Handler,
    max_messages: int = 10,
    poll_timeout: float = 10.0,
) -> int:
    consumer = build_consumer(topic, group_id)
    deserializer = AvroDeserializer(build_registry_client())
    processed = 0

    try:
        while processed < max_messages:
            msg = consumer.poll(poll_timeout)
            if msg is None:
                break
            if msg.error():
                if msg.error().code() == KafkaError._PARTITION_EOF:
                    continue
                raise KafkaException(msg.error())

            event = deserializer(
                msg.value(), SerializationContext(msg.topic(), MessageField.VALUE)
            )
            if event is None:
                raise ValueError("AvroDeserializer returned None; check the registry")

            event_dict = dict(event)
            event_id = event_dict.get("event_id", "unknown")

            try:
                handler(event_dict)
            except Exception:
                # No commit. The workflow fails and the offset stays put.
                print(
                    json.dumps(
                        {
                            "level": "error",
                            "msg": "handler_failed_no_commit",
                            "topic": topic,
                            "event_id": event_id,
                            "partition": msg.partition(),
                            "offset": msg.offset(),
                        },
                        sort_keys=True,
                    )
                )
                raise

            consumer.commit(message=msg, asynchronous=False)
            processed += 1
            print(
                json.dumps(
                    {
                        "level": "info",
                        "msg": "committed",
                        "topic": topic,
                        "event_id": event_id,
                        "partition": msg.partition(),
                        "offset": msg.offset(),
                    },
                    sort_keys=True,
                )
            )
    finally:
        consumer.close()

    print(
        json.dumps(
            {"level": "info", "msg": "consumer_finished", "topic": topic, "processed": processed},
            sort_keys=True,
        )
    )
    return processed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consume a bounded batch of Avro events.")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--group-id", required=True)
    parser.add_argument("--handler", required=True, help="module:function or file.py:function")
    parser.add_argument("--max-messages", type=int, default=10)
    parser.add_argument("--poll-timeout", type=float, default=10.0)
    args = parser.parse_args(argv)

    try:
        handler = load_handler(args.handler)
        run_bounded(
            topic=args.topic,
            group_id=args.group_id,
            handler=handler,
            max_messages=args.max_messages,
            poll_timeout=args.poll_timeout,
        )
    except Exception as exc:  # noqa: BLE001 - workflow needs a clean non-zero exit
        print(
            json.dumps(
                {"level": "error", "msg": "consumer_failed", "error": str(exc)},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        traceback.print_exc()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
