"""Measure registered programs with the unchanged blocking Linux wait4 collector."""
import argparse
from http.server import HTTPServer
import json
import os
from pathlib import Path
import re
import signal
import subprocess


PROBLEMS = ("kmp", "lcs", "bfs_grid", "fenwick")
HEAP_FLAGS = ("InitialHeapSize", "MaxHeapSize", "NewSize", "MaxNewSize",
              "UseSerialGC", "ActiveProcessorCount")


def hotspot_heap_flags(argv):
    """Probe the enrolled launcher's same VM options once, outside measured runs."""
    values = dict.fromkeys(HEAP_FLAGS)
    try:
        prefix = argv[:argv.index("-cp")]
        probe = subprocess.run([*prefix, "-XX:+PrintFlagsFinal", "-version"],
                               stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=15, check=True)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(status="unavailable", flags=values, error=type(exc).__name__)
    for line in probe.stdout.splitlines():
        match = re.match(r"^\s*\w+\s+(\w+)\s*:?=\s*(\S+)", line)
        if not match or match[1] not in values:
            continue
        name, value = match.groups()
        if name == "UseSerialGC" and value in ("true", "false"):
            values[name] = value == "true"
        elif name != "UseSerialGC" and value.isdecimal():
            values[name] = int(value)
    return dict(status="complete" if None not in values.values() else "partial", flags=values)


def build_panel(root):
    import anonymous_guest
    from native_guest import file_sha
    from standard_guest import StandardPanel

    class ComponentPanel(StandardPanel):
        def run(self, key, rep):
            # StandardPanel applies the selected runtime policy. Its parent
            # blocks in wait4 and returns user/system CPU, faults, and peak RSS.
            row = super().run(key, rep)
            case = self.cases[key][2]
            if "source_sha256" in case:
                row["source_sha256"] = case["source_sha256"]
            return row

    root = root.resolve()
    if os.sysconf("SC_PAGE_SIZE") != 4096:
        raise ValueError("the registered clock requires 4096-byte pages")
    panel = ComponentPanel(root)
    # The frozen enrollment helper reads this module-level allowlist. Extend
    # it only during construction, before the worker accepts any requests.
    original = anonymous_guest.PROBLEMS
    try:
        anonymous_guest.PROBLEMS = PROBLEMS
        anonymous_guest.add_contest(panel, root / "contest")
    finally:
        anonymous_guest.PROBLEMS = original
    if len(panel.targets) != 32 or len(set(panel.targets)) != 32:
        raise ValueError("expected 32 distinct registered target cases")
    java = next(panel.cases["default/" + key][0] for key in panel.targets
                if panel.cases["default/" + key][2]["runtime"] == "jvm")
    panel.identity.update(page_size_kib=4, standard_guest_sha256=file_sha(root / "standard_guest.py"),
                          anonymous_guest_sha256=file_sha(root / "anonymous_guest.py"),
                          hotspot_heap_flags=hotspot_heap_flags(java))
    return panel


def main():
    from native_guest import Handler, timed_out

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--batch", choices=["gce"])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    panel = build_panel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    if args.batch:
        if args.out is None or panel.identity["available_affinity"] != [1]:
            raise ValueError("native reference process must start pinned to CPU 1")
        schedule = panel.trial["orders"]["gce"]
        expected = {(case, rep, "default") for case in panel.targets for rep in range(7)}
        if len(schedule) != len(expected) or {tuple(entry) for entry in schedule} != expected:
            raise ValueError("native reference requires seven ordinary repetitions for every target")
        args.out.mkdir(exist_ok=True, parents=True)
        with (args.out / "identity.json").open("x") as stream:
            json.dump(panel.identity, stream, sort_keys=True)
        with (args.out / "trials.jsonl").open("x") as stream:
            if panel.identity["policy_supported"]:
                for case, rep, mode in schedule:
                    print(json.dumps(panel.run(f"{mode}/{case}", rep), sort_keys=True),
                          file=stream, flush=True)
    else:
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
            server.panel = panel
            server.serve_forever()


if __name__ == "__main__":
    main()
