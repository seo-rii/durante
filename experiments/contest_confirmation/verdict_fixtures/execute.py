"""Submit frozen fixtures to a worker and record the actual terminal SSE verdicts."""

import argparse
import gzip
from hashlib import sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import urllib.error
import urllib.request


def terminal(body):
    results = []
    for frame in body.decode().replace("\r\n", "\n").split("\n\n"):
        lines = frame.splitlines()
        if "event: result" in lines:
            data = "\n".join(line.removeprefix("data:").lstrip()
                             for line in lines if line.startswith("data:"))
            results.append(json.loads(data))
    if (len(results) != 1 or not isinstance(results[0], dict)
            or not isinstance(results[0].get("status"), str)):
        raise ValueError("worker returned no unique terminal status")
    return results[0]


def execute(url, packet, row, bearer):
    name = row["case_id"]
    raw = gzip.decompress((packet / (name + ".json.gz")).read_bytes())
    digest = sha256(raw).hexdigest()
    if digest != row["request_sha256"]:
        raise ValueError(f"{name}: request hash differs from the manifest")
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    request = urllib.request.Request(url.rstrip("/") + "/execute", data=raw, headers=headers, method="POST")
    observation = dict(case_id=name, request_sha256=digest)
    try:
        with urllib.request.urlopen(request, timeout=85) as response:
            result = terminal(response.read(4 << 20))
    except (OSError, HTTPException, ValueError) as error:
        observation.update(transport_ok=False, transport_error=type(error).__name__)
    else:
        observation.update(transport_ok=True, status=result["status"], verdict_source=result.get("verdict_source"),
                           exit_code=result.get("exit_code"), memory_kb=result.get("memory_kb"),
                           reason=result.get("reason"))
    return observation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("url")
    parser.add_argument("--bearer-env", help="environment variable holding an optional worker bearer token")
    parser.add_argument("--control-packet", type=Path, help="include expanded native coin and grid accepted controls")
    args = parser.parse_args()
    bearer = os.environ[args.bearer_env] if args.bearer_env else ""
    rows = json.loads((args.packet / "manifest.json").read_bytes())["cases"]
    observations = [execute(args.url, args.packet, row, bearer) for row in rows]
    result = {"cases": observations}
    if args.control_packet:
        controls = json.loads((args.control_packet / "manifest.json").read_bytes())["cases"]
        names = {"expanded-native-coins-1", "expanded-native-grid-1"}
        selected = [row for row in controls if row["case_id"] in names]
        if {row["case_id"] for row in selected} != names:
            raise ValueError("missing registered native controls")
        result["controls"] = [execute(args.url, args.control_packet, row, bearer) for row in selected]
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
