"""Verify the supplemental packet and compare worker terminal verdicts."""

import argparse
import base64
import gzip
import json
from pathlib import Path

from prepare import HERE, digest, pretty, registration


def verify(packet, observations):
    source_manifest = (HERE / "registration.json").read_bytes()
    if source_manifest != pretty(registration()):
        raise ValueError("registered sources changed")
    manifest = json.loads((packet / "manifest.json").read_bytes())
    cases = manifest["cases"]
    if manifest["source_registration_sha256"] != digest(source_manifest):
        raise ValueError("packet names a different source registration")
    if len(cases) != len(registration()["cases"]):
        raise ValueError("packet is incomplete")

    seen = {}
    for observation in observations:
        name = observation["case_id"]
        if name in seen:
            raise ValueError(f"duplicate observation for {name}")
        seen[name] = observation
    if set(seen) - {case["case_id"] for case in cases}:
        raise ValueError("observation contains an unregistered case")

    checks = []
    for case, frozen in zip(cases, registration()["cases"], strict=True):
        name = case["case_id"]
        if any(case[k] != v for k, v in frozen.items()):
            raise ValueError(f"{name}: packet metadata differs from the registration")
        raw = gzip.decompress((packet / (name + ".json.gz")).read_bytes())
        request = json.loads(raw)
        binaries = {
            artifact["name"]: digest(base64.b64decode(artifact["data_b64"], validate=True))
            for artifact in request["binaries"]
        }
        if (digest(raw) != case["request_sha256"] or request["problem_id"] != name
                or request["lang"] != case["language"] or request["entry_point"] != case["entry_point"]
                or request["stdin"] != case["stdin"] or request["limits"]["memory_mb"] != case["memory_mb"]
                or binaries != case["artifact_digests"] or len(binaries) != len(request["binaries"])):
            raise ValueError(f"{name}: packet request does not match its manifest")
        observation = seen.get(name, {})
        actual = observation.get("status") if observation.get("transport_ok") is True else None
        bound = observation.get("request_sha256") == case["request_sha256"]
        passed = bound and actual == case["expected_status"]
        checks.append(dict(case_id=name, expected=case["expected_status"], observed=actual, passed=passed,
                           transport_error=observation.get("transport_error"),
                           verdict_source=observation.get("verdict_source"), memory_kb=observation.get("memory_kb")))
    return dict(cases=checks, total=len(checks), passed=sum(c["passed"] for c in checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("observations", type=Path)
    args = parser.parse_args()
    report = verify(args.packet, json.loads(args.observations.read_bytes())["cases"])
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["passed"] != report["total"]:
        raise SystemExit(1)
