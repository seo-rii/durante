"""Validate the two branch counters and the process-bound visited-array report."""
import json

if __package__:
    from .observation import _unique, parse_report
else:
    # The guest payload ships the two registered validators next to each other.
    from observation import _unique, parse_report


def parse_combined(raw, pid):
    report = json.loads(raw, object_pairs_hook=_unique)
    if type(report) is not dict or set(report) != {"queue_site", "queue_visits", "fill_site", "fill_visits", "locality"}:
        raise ValueError("invalid combined report fields")
    if any(type(report[k]) is not int for k in ("queue_site", "queue_visits", "fill_site", "fill_visits")):
        raise ValueError("invalid combined report integer")
    if (report["queue_site"], report["fill_site"]) != (16013, 919126):
        raise ValueError("combined report site mismatch")
    # Reuse the validator frozen in the original locality measurement.
    local = parse_report(json.dumps(report["locality"]), pid)
    if not local["reads"] <= report["queue_visits"] < 2**62 or not 0 <= report["fill_visits"] < 2**64 - 1:
        raise ValueError("invalid combined queue or fill count")
    return report
