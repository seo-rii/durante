"""Matched v15 live publication costs. Capture with setarch -R, score offline."""
import argparse
import json
import os
from pathlib import Path
import shutil
from statistics import median
import tempfile

from . import benchmark, cost, cross_cpu, default_model as model, independent, native_panel, revision
from collect import require, uint


ARCHIVE = model.HERE / "publication-cost.json.gz"
BEFORE_SOURCE = "4a253153af86a877819c8ce0653dc6f1a106cb84"
BEFORE_CLIENT = "2a019cd0de84b3cd6d19528d7499f2bd732815334fe014a4c2c2577733b1c53e"
# This crossover isolates the publication change. Keep both ends
# fixed when measuring newer clients on the same solver inputs.
AFTER_SOURCE = "1084552646f876d90df7be2a2c878bcbaacb7fbe"
AFTER_CLIENT = "506a654c1d0a7fdc9db1e0c4bcce637ea694bd256b23faa357d10980f12e30d4"
CLIENTS = ("before", "current")
ROUNDS = 6
NO_RANDOMIZE = 0x40000


def references():
    panels = {}
    for key in ("solvers", "expanded"):
        engine, cases = cost.selected(expanded=key == "expanded")
        require(engine == model.read_model()["engine"], "different engine")
        panels[key] = [{k: r[k] for k in model.native.IDENTITY} for r in cases]
    require(len({r["case"] for cases in panels.values() for r in cases}) == 120, "overlapping cohorts")
    return panels


def identity(panels):
    engine = model.read_model()["engine"]
    require(BEFORE_CLIENT != AFTER_CLIENT and BEFORE_SOURCE != AFTER_SOURCE, "need two v15 builds")
    return dict(before=BEFORE_CLIENT, before_source=BEFORE_SOURCE, current=AFTER_CLIENT,
                current_source=AFTER_SOURCE, drrun=engine["drrun"], core=engine["core"],
                reference_sha256=model.fingerprint(panels), rounds=ROUNDS, clock=True, aslr_disabled=True,
                client_options=["-rep_bytes"], engine_options=benchmark.ENGINE.copy())


def schedule(panels):
    for trial in range(ROUNDS):
        for cases in panels.values():
            for i, case in enumerate(cases):
                yield trial + 1, case, CLIENTS if (i + trial) % 2 == 0 else CLIENTS[::-1]


def packets(args, panels):
    # Expanded native timings are already in the pinned reference. Only the
    # original manifest and requests are needed to reconstruct its inputs.
    raw = native_panel.frozen((args.expanded / "manifest.json").read_bytes(), native_panel.MANIFESTS["expanded"])
    sources = {k: native_panel.registrations(args, k) for k in ("fresh", "atlas")}
    sources["expanded"] = {r["case_id"]: r for r in json.loads(raw)["cases"]
                           if r["language"] in ("CPP20", "RUST2024")}
    result = {}
    for cases in panels.values():
        for row in cases:
            name, panel = row["case"], row["panel"]
            spec = sources[panel][name]
            require(all(spec[k] == row[k] for k in ("language", "problem", "request_sha256",
                                                    "input_sha256", "source_sha256"))
                    and spec["artifact_digests"]["Main"] == row["binary_sha256"], "different request " + name)
            folder = args.expanded
            if panel == "fresh":
                folder = args.fresh / "panel/wires"
            elif panel == "atlas":
                folder = args.atlas / spec["algorithm_bank"] / "wires"
            result[name] = (folder / (name + ".json.gz"), spec)
    return result


def capture(args, work):
    panels = references()
    meta = identity(panels)
    inputs = packets(args, panels)
    affinity = os.sched_getaffinity(0)
    require(args.cpu in affinity, "unavailable CPU")
    tools = dict(drrun=args.drrun, core=args.drrun.resolve().parents[1] / "lib64/release/libdynamorio.so",
                 before=work / "a/libdurante.so", current=work / "b/libdurante.so")
    for key, src in zip(CLIENTS, (args.before, args.client), strict=True):
        tools[key].parent.mkdir()
        shutil.copyfile(src, tools[key])

    def verify():
        personality = int(Path("/proc/self/personality").read_text(), 16)
        require(personality & NO_RANDOMIZE, "use setarch -R")
        require(benchmark.CLIENT == meta["client_options"] and benchmark.ENGINE == meta["engine_options"]
                and all(benchmark.overhead.hash_file(p)["sha256"] == meta[k] for k, p in tools.items()),
                "different live installation")
        host = benchmark.overhead.host_identity(args.cpu)
        require(host["affinity"] == [args.cpu], "different CPU")
        return dict(cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"],
                    personality=personality, affinity=host["affinity"])

    rows = []
    limit = benchmark.overhead.MAX_CAPTURE
    try:
        os.sched_setaffinity(0, {args.cpu})
        benchmark.overhead.MAX_CAPTURE = 8 << 20
        host = verify()
        for trial, spec, order in schedule(panels):
            name = spec["case"]
            path, registration = inputs[name]
            case = native_panel.unpack(path.read_bytes(), registration, work / "Main")
            for key in order:
                row = benchmark.measure(name, case, "v15", args.drrun, {"v15": tools[key]}, True,
                                        timeout=900, keep_entries=True)
                rows.append(dict(row, variant=key, round=trial))
        require(verify() == host, "host changed during capture")
    finally:
        benchmark.overhead.MAX_CAPTURE = limit
        os.sched_setaffinity(0, affinity)
    return dict(meta=meta, host=host, rows=rows, sha256=model.fingerprint([meta, host, rows]))


def validate(data, panels):
    require(isinstance(data, dict) and set(data) == {"meta", "host", "rows", "sha256"}, "invalid capture")
    meta, host, rows = data["meta"], data["host"], data["rows"]
    require(model.fingerprint(meta) == model.fingerprint(identity(panels))
            and isinstance(host, dict) and set(host) == {"cpu", "model", "kernel", "personality", "affinity"}
            and all(isinstance(host[k], str) and host[k] for k in ("model", "kernel"))
            and uint(host["personality"], "personality") & NO_RANDOMIZE
            and model.fingerprint(host["affinity"]) == model.fingerprint([uint(host["cpu"], "cpu")])
            and isinstance(rows, list) and len(rows) == 2 * ROUNDS * sum(map(len, panels.values()))
            and data["sha256"] == model.fingerprint([meta, host, rows]), "changed capture or settings")
    result = {}
    observations = iter(rows)
    for trial, spec, order in schedule(panels):
        pair = {}
        for key in order:
            row = next(observations)
            require(isinstance(row, dict)
                    and set(row) == {"case", "arm", "variant", "round", "cpu_ns", "wall_ns", *cross_cpu.RAW}
                    and row["case"] == spec["case"] and row["variant"] == key
                    and uint(row["round"], "round") == trial, "unexpected run or order")
            independent.validate_activity(row, meta[key + "_source"])
            pair[key] = row
        result.setdefault(spec["case"], []).append(pair)
    return result


def timing(group, field):
    """All ratios are current over before. Sum medians before taking the panel ratio."""
    medians = [[model.native.twice_median(p[k][field] for p in pairs) for k in CLIENTS]
               for _, pairs in group]
    before, current = map(sum, zip(*medians))
    solvers = {}
    for (case, _), (a, b) in zip(group, medians, strict=True):
        total = solvers.setdefault(case["binary_sha256"], [0, 0])
        total[0] += a
        total[1] += b

    def omit(groups):
        ratios = [(current - b) / (before - a) for a, b in groups if a < before]
        return [round(min(ratios), 6), round(max(ratios), 6)] if ratios else None

    def ratio(pairs, first=None):
        # Validation inserts each pair in launch order.
        kept = [p for p in pairs if first is None or next(iter(p)) == first]
        if not kept:
            return None
        return round(sum(p["current"][field] for p in kept) / sum(p["before"][field] for p in kept), 6)

    rounds = list(zip(*(pairs for _, pairs in group), strict=True))
    all_pairs = [pair for pairs in rounds for pair in pairs]
    return dict(n=len(group), faster=sum(b < a for a, b in medians), ratio=round(current / before, 6),
                improvement_pct=round(100 * (before - current) / before, 4),
                faster_pairs=sum(p["current"][field] < p["before"][field] for p in all_pairs),
                median_case_paired_ratio=round(median(
                    median(p["current"][field] / p["before"][field] for p in pairs) for _, pairs in group), 6),
                sum_case_medians_ms=dict(before=before / 2e6, current=current / 2e6),
                round_ratios=[ratio(pairs) for pairs in rounds],
                ratio_by_first={k: ratio(all_pairs, k) for k in CLIENTS},
                round_ratios_by_first={k: [ratio(pairs, k) for pairs in rounds] for k in CLIENTS},
                omit_one_range=omit(medians), omit_solver_range=omit(solvers.values()))


def counters(group):
    def difference(a, b):
        return [k for k in cross_cpu.RAW if a[k] != b[k]]

    changes = []
    for case, pairs in group:
        mismatches = [dict(round=i, fields=fields) for i, pair in enumerate(pairs, 1)
                      if (fields := difference(pair["before"], pair["current"]))]
        repeats = [dict(round=i, variant=k, fields=fields) for i, pair in enumerate(pairs, 1) for k in CLIENTS
                   if (fields := difference(pairs[0][k], pair[k]))]
        if mismatches or repeats:
            changes.append(dict(case=case["case"], problem=case["problem"], language=case["language"],
                                threaded=case["problem"].startswith(cross_cpu.THREADS),
                                mismatched_pairs=mismatches, changed_from_first_by_variant=repeats))
    return dict(pairs=len(group) * ROUNDS, mismatched_pairs=sum(len(c["mismatched_pairs"]) for c in changes),
                changed_from_first_by_variant=sum(len(c["changed_from_first_by_variant"]) for c in changes),
                workloads=changes)


def score(data):
    panels = references()
    runs = validate(data, panels)
    result = dict(authority="diagnostic_only", meta=data["meta"], host=data["host"], launches=len(data["rows"]))
    for name, cases in panels.items():
        group = [(case, runs[case["case"]]) for case in cases]
        summary = dict(counters=counters(group))
        for key, language in (("all", None), ("cpp", "CPP20"), ("rust", "RUST2024")):
            subset = [(c, pairs) for c, pairs in group if not language or c["language"] == language]
            summary[key] = dict(cpu=timing(subset, "cpu_ns"), wall=timing(subset, "wall_ns"))
        # Set membership before looking at costs or counters. Keep the
        # complete comparison, but only report the timing for this fixed
        # subset when every pair and repeat has identical raw work.
        single = [(c, pairs) for c, pairs in group if not c["problem"].startswith(cross_cpu.THREADS)]
        changed = sum(not c["threaded"] for c in summary["counters"]["workloads"])
        checked = dict(n=len(single), changed=changed, cpu=None, wall=None, cpu_share_pct=None)
        if single and not changed:
            checked["cpu"] = timing(single, "cpu_ns")
            checked["wall"] = timing(single, "wall_ns")
            totals = summary["all"]["cpu"]["sum_case_medians_ms"]
            checked["cpu_share_pct"] = {
                k: round(100 * checked["cpu"]["sum_case_medians_ms"][k] / totals[k], 4) for k in CLIENTS}
        summary["single_thread"] = checked
        result[name] = summary
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--capture", action="store_true")
    paths = ("before", "client", "drrun", "fresh", "atlas", "expanded")
    for name in paths:
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.archive.exists() or not all(getattr(args, k) for k in paths):
            parser.error("supply a new archive, both clients, launcher and all three input roots")
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args, Path(tmp))
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
