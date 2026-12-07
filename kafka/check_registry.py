"""Print sanitized Karapace Schema Registry diagnostics.

Never prints the full URL or credentials. Reports only scheme, host, port, path,
whether userinfo is embedded, and the HTTP status of GET /subjects.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def main() -> int:
    raw = os.environ.get("KARAPACE_URL", "").strip()
    if not raw:
        print(json.dumps({"level": "error", "msg": "KARAPACE_URL is not set"}))
        return 1

    parts = urllib.parse.urlsplit(raw)
    host = parts.hostname or ""
    port = parts.port
    netloc = host if port is None else f"{host}:{port}"
    path = parts.path.rstrip("/")
    probe = urllib.parse.urlunsplit((parts.scheme or "https", netloc, f"{path}/subjects", "", ""))

    print(
        json.dumps(
            {
                "level": "info",
                "msg": "registry_url_parsed",
                "scheme": parts.scheme,
                "host": host,
                "port": port,
                "path": path,
                "has_userinfo": bool(parts.username),
                "length": len(raw),
            }
        )
    )

    request = urllib.request.Request(probe, method="GET")
    if parts.username:
        token = base64.b64encode(
            f"{parts.username}:{parts.password or ''}".encode("utf-8")
        ).decode("ascii")
        request.add_header("Authorization", f"Basic {token}")

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = response.status
            body = response.read(200)
    except urllib.error.HTTPError as exc:
        status = exc.code
        body = exc.read(200)
    except Exception as exc:  # noqa: BLE001 - diagnostics must report any failure
        print(json.dumps({"level": "error", "msg": "registry_probe_failed", "error": str(exc)}))
        return 1

    print(
        json.dumps(
            {
                "level": "info" if status == 200 else "error",
                "msg": "registry_probe",
                "status": status,
                "body": body.decode("utf-8", "replace"),
            }
        )
    )
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
