"""Validate the single-process frontier locality counter report."""
import json


def _unique(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate locality report field")
    return record


def parse_report(raw, pid):
    report = json.loads(raw, object_pairs_hook=_unique)
    fields = dict(schema=1, complete=True, cpuid_profile="x86-64-v2", pid=pid, threads=1,
                  read_site=0x3e98, line_bytes=64, sets=512)
    if type(pid) is not int or pid <= 0 or type(report) is not dict or set(report) != fields.keys() | {"reads", "misses"}:
        raise ValueError("invalid locality report fields")
    if any(type(report[k]) is not type(v) or report[k] != v for k, v in fields.items()):
        raise ValueError("locality report metadata mismatch")
    reads, misses = report["reads"], report["misses"]
    if type(reads) is not int or type(misses) is not int or not 0 <= misses <= reads < 2**62 or (reads > 0 and misses == 0):
        raise ValueError("invalid locality counts")
    return report
