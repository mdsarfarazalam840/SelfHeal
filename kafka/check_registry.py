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

    candidates: list[str] = [netloc]
    base_host = host.replace(".h.aivencloud.com", ".aivencloud.com")
    for candidate_host in dict.fromkeys([host, base_host]):
        for candidate_port in (17001, 17002):
            candidate = f"{candidate_host}:{candidate_port}"
            if candidate not in candidates:
                candidates.append(candidate)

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

    username = os.environ.get("KARAPACE_USERNAME", "").strip() or parts.username or ""
    password = os.environ.get("KARAPACE_PASSWORD", "").strip() or parts.password or ""
    auth_header = ""
    if username:
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        auth_header = f"Basic {token}"

    statuses: list[int] = []
    for candidate in candidates:
        probe = urllib.parse.urlunsplit(
            (parts.scheme or "https", candidate, f"{path}/subjects", "", "")
        )
        request = urllib.request.Request(probe, method="GET")
        if auth_header:
            request.add_header("Authorization", auth_header)

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                status = response.status
                body = response.read(200)
        except urllib.error.HTTPError as exc:
            status = exc.code
            body = exc.read(200)
        except Exception as exc:  # noqa: BLE001 - diagnostics must report any failure
            print(
                json.dumps(
                    {
                        "level": "error",
                        "msg": "registry_probe_failed",
                        "netloc": candidate,
                        "error": str(exc),
                    }
                )
            )
            continue

        statuses.append(status)
        print(
            json.dumps(
                {
                    "level": "info" if status == 200 else "error",
                    "msg": "registry_probe",
                    "netloc": candidate,
                    "status": status,
                    "body": body.decode("utf-8", "replace"),
                }
            )
        )

    return 0 if 200 in statuses else 1


if __name__ == "__main__":
    sys.exit(main())
