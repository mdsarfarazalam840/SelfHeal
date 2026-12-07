"""SelfHeal Kafka package.

All events are Avro-encoded through Karapace Schema Registry. Import the helpers
from ``kafka.producer`` and ``kafka.consumer``; both modules materialise the Aiven
CA certificate at /tmp/ca.pem before they create a Kafka client.
"""

__all__ = ["producer", "consumer", "register_schemas"]
__version__ = "1.0.0"
