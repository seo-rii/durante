"""Pair the existing C++ and Rust solvers on every shared development problem.

Each registration contributes one original and one recombined pair. Only
the original has a Milan reference. Use the same local worker and CPU
for both implementations when comparing their ratio and ordering.
"""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
from statistics import median
import tarfile

from . import crossover_replay as crossover, default_model as model, long_worker as worker, peer
from . import revision, solver_pairs, worker_inputs, worker_replay
from .archive_panel import verified
from collect import require, uint


LANGUAGES = ("CPP20", "RUST2024")
COUNT = 156
REFERENCE = "48320ffcd2cc8d326e9300b0ec38fdfb0efa95d19902c7268c7c0d2ddecbce47"
REQUESTS = "e1c67f16bbb99a6688af7b657045dd0f87ccdfa2e90145695e94d0ab509c5614"
# Ordered HTTP bodies, including all 624 native runs in each acquisition.
SCHEDULES = ("d358be90eba9c1a97eb5da39357ac2334cc1b12b32b449bfcda306e34952fd21",
             "61b6282ad1a36be1fe49e428f2f0dafe377bdd69bd453af07a1b0900d4532d32")
CAPTURES = (
    (model.HERE / "languages-forward.json.gz", 1, "15f8b054ab5fb9fee271fefd889ed93d79227dc7b6969270c2fc0da73cbea986"),
    (model.HERE / "languages-reverse.json.gz", 3, "4f49875cbfffbdc14a37e66e1d4fb502a793ffd8749f2a8b3a047e35a5f0dba1"),
)


def originals(rows):
    languages = defaultdict(set)
    for row in rows:
        languages[row["problem"]].add(row["language"])
    selected = [row for row in rows if languages[row["problem"]] == set(LANGUAGES)]
    require(2 * len(selected) == COUNT and len({r["input_sha256"] for r in selected}) == len(selected),
            "changed shared inputs")
    return sorted(selected, key=lambda row: row["input_sha256"])


def registration(source, answers):
    binaries = {}
    for row in source:
        key = row["problem"], row["language"]
        require(binaries.setdefault(key, row["binary_sha256"]) == row["binary_sha256"], "ambiguous solver")
    specs = []
    for index, (row, answer) in enumerate(zip(source, answers, strict=True)):
        for lang in (LANGUAGES if index % 2 == 0 else LANGUAGES[::-1]):
            specs.append(dict(case=row["case"] + "/" + lang, source_case=row["case"], language=lang,
                              problem=row["problem"], original=row["language"] == lang,
                              binary_sha256=binaries[row["problem"], lang], input_sha256=row["input_sha256"],
                              expected_sha256=answer))
    require(model.fingerprint(specs) == REFERENCE, "different solver, input or oracle")
    return specs


def prepare(args):
    source = originals(model.training()[1])
    binaries, inputs = {}, {}
    with tarfile.open(args.transfer) as archive:
        for row in source:
            name = row["case"] + ".json.gz"
            if row["panel"] == "transfer":
                with archive.extractfile(name) as entry:
                    packet = entry.read()
            else:
                packet = (getattr(args, row["panel"]) / name).read_bytes()
            body = model.decode_report(verified(gzip.decompress(packet), row["request_sha256"]))
            answer = body["expected_stdout"].encode()
            spec = dict(row, expected_sha256=worker.digest(answer))
            _, binary, stdin = worker_inputs.checked_packet(spec, body)
            binaries[row["binary_sha256"]] = binary
            inputs[row["input_sha256"]] = (stdin, answer)
    specs = registration(source, [worker.digest(answer) for _, answer in inputs.values()])
    packets = ((s, binaries[s["binary_sha256"]], *inputs[s["input_sha256"]]) for s in specs)
    require(worker_inputs.write_requests(args.prepare, packets) == REQUESTS, "wrong language requests")


def verify_packets(path):
    """Bind both execution orders to the complete worker requests."""
    hashes, answers = [], []
    with gzip.open(path, "rb") as stream:
        for line in stream:
            require(line.endswith(b"\n"), "truncated language packet")
            pair = worker.close_requests(line[:-1])
            hashes.append([worker.digest(body) for body in pair])
            answers.append(worker.digest(model.decode_report(pair[0])["expected_stdout"].encode()))
    require(len(hashes) == COUNT and model.fingerprint([h[0] for h in hashes]) == REQUESTS
            and answers[::2] == answers[1::2], "different language packets")
    for reverse in (False, True):
        order = [hashes[i + j][0 if measured else 1]
                 for i in range(0, COUNT, 2) for j, measured in worker.language_order(reverse)]
        require(model.fingerprint(order) == SCHEDULES[reverse], "changed language schedule")
    return answers[::2]


def check_run(data, specs, prices, seen):
    require(set(data) == {"meta", "rows", "answers"} and len(data["rows"]) == COUNT * 6,
            "wrong language capture")
    rows = data["rows"]
    reverse = uint(rows[0]["index"], "first solver") == 1
    batch = dict(meta=data["meta"], rows=[row["receipt"] for row in rows])
    worker_replay.check_header(batch, count=COUNT * 6, requests=SCHEDULES[reverse])
    observations = []
    stream = iter(rows)
    for i in range(0, COUNT, 2):
        # Keep each cost paired with the same solver and execution mode.
        group = [dict(case=s["case"], references=[], estimates=[], work=[], cells=[],
                      costs={"native": [], "metered": []}) for s in specs[i:i + 2]]
        for j, metered in worker.language_order(reverse):
            trial = next(stream)
            require(set(trial) == {"index", "metered", "elapsed_ns", "receipt"}
                    and uint(trial["index"], "solver") == i + j and trial["metered"] is metered,
                    "wrong solver or mode")
            arm = "metered" if metered else "native"
            receipt, cpu, elapsed = crossover.checked_trial(specs[i + j], trial, arm, worker.LIMIT, seen)
            group[j]["costs"][arm].append((cpu, elapsed))
            if metered:
                work = worker_replay.checked_work(specs[i + j], receipt, prices["ordinary"])
                features = model.features(work)
                group[j]["estimates"].append(model.estimate_ns(features, prices["ordinary"]))
                group[j]["work"].append(model.estimate_ns(features, prices["work"]))
            else:
                group[j]["references"].append(cpu)
        for row in group:
            row["costs"] = {arm: list(map(median, zip(*times, strict=True))) for arm, times in row["costs"].items()}
            observations.append(row)
    return reverse, observations


def contrasts(specs, rows, key):
    """Report Rust over C++, even when Rust was registered first."""
    groups = {}
    for spec, row in zip(specs, rows, strict=True):
        group = groups.setdefault(spec["source_case"], {})
        group[spec["language"]] = dict(row, estimates=row[key])
    return solver_pairs.relative((g["CPP20"], g["RUST2024"]) for g in groups.values())


def clock_transfer(source, original):
    """Compare identical executable and input pairs where both clocks are available."""
    groups = defaultdict(list)
    for spec, row in zip(source, original, strict=True):
        require(row["case"] == spec["case"] + "/" + spec["language"], "wrong Milan pairing")
        target = model.native.twice_median(spec["gce_samples_ns"])
        local = model.native.twice_median(row["references"])
        groups[spec["problem"], spec["language"]].append((local / target, 2 * row["estimates"][0] / target))
    result = {}
    for (problem, language), values in sorted(groups.items()):
        ratios, estimates = zip(*values, strict=True)
        result.setdefault(problem, {})[language] = dict(
            n=len(values), median_local_over_milan=median(ratios), median_estimate_over_milan=median(estimates))
    return result


def scale_bounds(rows):
    """Even a scale chosen with both local times cannot change an estimated ratio."""
    native = [model.native.twice_median(r["references"]) for r in rows]
    estimated = [2 * r["estimates"][0] for r in rows]
    result = {}
    for pct in (10, 20, 30):
        covered = worker.scale_coverage(native, estimated, pct)
        # Allow a different factor for each input, shared across its two
        # solvers. This is an optimistic upper bound on achievable coverage.
        both = sum(worker.scale_coverage(native[i:i + 2], estimated[i:i + 2], pct) == 2
                   for i in range(0, len(rows), 2))
        result[str(pct)] = dict(max_solvers_one_scale=covered, max_pairs_input_scale=both)
    return result


def score(data, prices, source, seen):
    specs = registration(source, data["answers"])
    reverse, rows = check_run(data, specs, prices, seen)
    original, recombined = [], []
    for spec, row in zip(specs, rows, strict=True):
        (original if spec["original"] else recombined).append(row)
    order = {"ordinary": "estimates", "work": "work"}
    report = {label: contrasts(specs, rows, key) for label, key in order.items()}
    for problem in sorted({s["problem"] for s in specs}):
        subset = [(s, row) for s, row in zip(specs, rows, strict=True) if s["problem"] == problem]
        report[problem] = contrasts(*zip(*subset, strict=True), "estimates")
    timing = crossover.compare(rows)
    milan = [r["estimates"][0] for r in original]
    ratios = [median(r["references"]) / median(s["gce_samples_ns"])
              for r, s in zip(original, source, strict=True)]
    report.update(authority="diagnostic_only", host=data["meta"], reverse=reverse,
                  launches=len(data["rows"]), costs=timing["costs"],
                  local=timing["timing"], local_by_pair={kind: crossover.compare(subset)["timing"]
                                                        for kind, subset in (("original", original),
                                                                             ("recombined", recombined))},
                  milan_original=peer.compare(source, milan), median_local_over_milan=median(ratios),
                  clock_transfer=clock_transfer(source, original), scale_bounds=scale_bounds(rows))
    return rows, report


def calibration():
    engine, rows = model.training()
    base = model.fit(rows, model.WORK, anchors=model.calibration_walks(engine))
    return dict(ordinary=model.read_model(), work=base), originals(rows)


def registered_scores():
    prices, source = calibration()
    schedules, reports, seen = {}, {}, set()
    for reverse, (path, cpu, digest) in enumerate(CAPTURES):
        data = revision.read(path)
        require(model.fingerprint(data) == digest and data["meta"]["cpu"] == cpu, "different language archive")
        name = f"CPU {cpu}"
        schedules[name], reports[name] = score(data, prices, source, seen)
        require(reports[name]["reverse"] == bool(reverse), "wrong acquisition order")
    keys = ("ordinary", "work", *sorted({row["problem"] for row in source}))
    common = solver_pairs.common_order(list(reports.values()), keys=keys)
    repeat = solver_pairs.repeatability(schedules)
    return dict(authority="diagnostic_only", reference_sha256=REFERENCE, requests_sha256=REQUESTS,
                model_sha256=model.fingerprint(prices["ordinary"]), runs=reports, common_order=common,
                repeatability={k: repeat[k] for k in ("inputs", "estimates", "native_medians")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    ops = parser.add_mutually_exclusive_group()
    for name in ("prepare", "check", "pack"):
        ops.add_argument("--" + name, type=Path)
    for name in ("expanded", "long", "transfer", "requests", "archive"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--order", choices=("forward", "reverse"), help="expected acquisition order for --pack")
    args = parser.parse_args()
    if args.order and not args.pack:
        parser.error("--order requires --pack")
    if args.prepare or args.check:
        if args.prepare:
            if not (args.expanded and args.long and args.transfer):
                parser.error("supply --expanded and --long wire directories and the --transfer request tar")
            prepare(args)
        print(worker_inputs.check_requests(args.prepare or args.check, count=COUNT, expected=REQUESTS))
        return
    if args.pack:
        if not args.requests or not args.archive or args.archive.exists():
            parser.error("supply --requests and a new --archive")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows, answers=verify_packets(args.requests))
        _, report = score(data, *calibration(), set())
        if args.order:
            require(report["reverse"] == (args.order == "reverse"), "wrong acquisition order")
        revision.write(args.archive, data)
    elif args.archive:
        data = revision.read(args.archive)
        pins = {path: digest for path, _, digest in CAPTURES}
        installed = args.archive.parent.resolve() / args.archive.name
        key = installed if installed in pins else args.archive.resolve()
        if key in pins:
            require(model.fingerprint(data) == pins[key], "different language archive")
        elif not args.requests:
            parser.error("supply --requests for a new language archive")
        if args.requests:
            require(verify_packets(args.requests) == data["answers"], "different answer registration")
        _, report = score(data, *calibration(), set())
    else:
        if args.requests:
            parser.error("supply an archive or a capture with --requests")
        report = registered_scores()
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
