"""Replay native votes at common absolute deadlines on additional CPUs."""
import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path

from . import contest, crossover_replay as crossover, default_model as model, device
from . import device_replay, long_worker as worker, revision, worker_replay
from collect import require, uint


# Hash the ordered list of all native request digests before measuring.
REQUESTS = {
    "device-memory": "6da5c9ea6e1c46f551723dc7d3917bf1c554f0c360e7de2790c52037fa9f36ae",
    "device": "a88e1c0cfd5f56255b9161b811ec691edbcaffda4d5ae192fb6244bb4b6f6ca4",
    "device-long": "f37e26ce2b41cb4fb9ed1306c88d281602a39918fac7064c9635321bf76a627e",
    "device-clang": "107e5128bfeffabd6e77b65d797fcb5604c1383e7f91f40f3adb176f71be00dc",
    "device-window": "cbbb951237aff441d22f5703470a4bb0adc05230206b1e3c2668b8754146cc96",
}
PINS = {
    ("device-memory", 2): "8f4da0f40c21984048f6bffc29987903d4bc1a208f67eb5d1138e29a6367ad10",
    ("device-memory", 0): "760abb4341a7cee6d398046762d8ed0a5916b9fb69fd5847e8dbaba05661cff1",
    ("device", 2): "28f278ea5aff8b7aa0886f57ee17c37c062dd70c518d08b7b1fd04cf12273f45",
    ("device", 0): "3b6780ff2d9ed517e1019b791ea5bbbc814e53f39684d8c9075bc3e1cecd9d6b",
    ("device-long", 2): "69777a222ce22b4fd065f74da2c098488f087bd745404ffeb4df6f3bae328def",
    ("device-long", 0): "7f3f60d48325a9cfc9a2ba52dcd895e03dc4fd96889a9cc8e716e42b650b38c3",
    ("device-clang", 2): "eef4392bd443e8b1188cda28050573caa216d10711d2bd01eabfc489c5526b4a",
    ("device-clang", 0): "eb42b5d78215de01f642b49cf7d90767986a1697eb25c1aa2fc85b03d7607951",
    ("device-window", 2): "1e40fdc5fbc5843bf80ab5dbf6dd95753165a2c011f452965f513c3cffcf7310",
    ("device-window", 0): "75688b54e01bef68395687dd718ea242b58e3415b0f4b409a6266c463dacac05",
}
LIMITS = worker.FIXED_LIMITS
AC, TLE = contest.AC, contest.TLE


def validate(data, panel=device.STANDARD):
    return validate_trials(data, device.registered(panel), REQUESTS[panel.name])


def validate_trials(data, specs, request_digest, *, deadlines=LIMITS, expected_kernel=None):
    """Check the common worker schedule independently of the choice of programs."""
    counts, hashes = checked_schedule(data, specs, set(), deadlines=deadlines)
    header = dict(meta=data["meta"], rows=[dict(request_sha256=h) for h in hashes])
    worker_replay.check_header(header, count=len(hashes), requests=request_digest, expected_kernel=expected_kernel)
    return counts


def checked_schedule(data, specs, seen, *, deadlines=LIMITS):
    """Check trial receipts. Each campaign also verifies its own server and packet hashes."""
    require(len(specs) > 0 and len(specs) % 2 == 0 and set(data) == {"meta", "rows"}
            and len(data["rows"]) == len(specs) // 2, "missing device pairs")
    counts = defaultdict(Counter)
    requests = {}
    for pair, group in enumerate(data["rows"]):
        require(set(group) == {"pair", "trials"} and uint(group["pair"], "pair") == pair,
                "wrong pair order")
        for (index, ms), trial in zip(worker.fixed_schedule(pair, deadlines), group["trials"], strict=True):
            require(set(trial) == {"index", "limit_ms", "receipt", "elapsed_ns"}
                    and uint(trial["index"], "index") == index and uint(trial["limit_ms"], "limit") == ms,
                    "different common deadline schedule")
            receipt, _, _ = crossover.checked_trial(specs[index], trial, "fixed", ms, seen)
            sha = receipt["request_sha256"]
            require(requests.setdefault((index, ms), sha) == sha, "inconsistent common deadline request")
            counts[index, ms][receipt["result"]["status"]] += 1

    keys = list(product(range(len(specs)), deadlines))
    require(set(counts) == set(keys) and all(sum(v.values()) == 3 for v in counts.values())
            and len(set(requests.values())) == len(keys), "incomplete fixed deadline schedule")
    return counts, [requests[k] for k in keys]


def pair_result(fast, slow):
    """Predicted decisions for the one native finisher and the one timeout."""
    if fast == slow:
        return "both_pass" if fast == AC else "both_timeout"
    return "correct" if fast == AC else "inverted"


def separated(cells):
    """Where one solver passed and the other timed out, distinguish ties from inversions."""
    grouped = defaultdict(list)
    for c in cells:
        grouped[c["pair"], c["limit_ms"]].append(c)
    result = dict(pairs=len(grouped), split=0, equal=0, separated=0, correct=0,
                  both_pass=0, both_timeout=0, inverted=0)
    winners = defaultdict(set)
    for (pair, _), (a, b) in grouped.items():
        if len(a["native"]) != 1 or len(b["native"]) != 1:
            result["split"] += 1
        elif a["native"].keys() == b["native"].keys():
            result["equal"] += 1
        else:
            fast, slow = (a, b) if AC in a["native"] else (b, a)
            winners[pair].add((fast["method"], fast["predicted_ns"], slow["predicted_ns"]))
            result["separated"] += 1
            result[pair_result(fast["predicted"], slow["predicted"])] += 1
    # Different limits can separate the same pair repeatedly. Count one
    # ordering per pair, without using any of the limits to set a new clock.
    order = dict(consistent=0, conflict=0, correct=0, tie=0, inverted=0, gap_at_ms_resolution=0)
    for choices in winners.values():
        if len(choices) != 1:
            order["conflict"] += 1
            continue
        (_, fast, slow), = choices
        order["consistent"] += 1
        order["correct"] += fast < slow
        order["tie"] += fast == slow
        order["inverted"] += fast > slow
        order["gap_at_ms_resolution"] += (fast + 999_999) // 1_000_000 < (slow + 999_999) // 1_000_000
    return dict(result, distinct_separated=len(winners), order=order)


def suite(cells):
    """A whole submission times out if one input always fails, and passes if all always finish."""
    grouped = defaultdict(list)
    for c in cells:
        grouped[c["problem"], c["method"], c["limit_ms"]].append(c)
    combined = []
    for (task, method, ms), group in grouped.items():
        if any(set(c["native"]) == {TLE} for c in group):
            actual = {TLE: 1}
        elif all(set(c["native"]) == {AC} for c in group):
            actual = {AC: 1}
        else:
            actual = {AC: 1, TLE: 1}
        verdict = TLE if any(c["predicted"] == TLE for c in group) else AC
        combined.append(dict(pair=task, method=method, native=actual, predicted=verdict, limit_ms=ms,
                             predicted_ns=max(c["predicted_ns"] for c in group)))
    return dict(submissions=len(combined), unanimous=contest.totals(combined)["unanimous"],
                pairs=separated(combined))


def score_times(specs, counts, times):
    cells, bounds = [], []
    for i, (spec, ns) in enumerate(zip(specs, times, strict=True)):
        for ms in LIMITS:
            native = counts[i, ms]
            if len(native) == 1:
                bounds.append((ns, ms, TLE in native))
            cells.append(dict(pair=spec["input_sha256"], problem=spec["problem"], method=spec["method"],
                              limit_ms=ms, native=native, predicted_ns=ns,
                              predicted=TLE if ns > ms * 1_000_000 else AC))
    return dict(all=contest.totals(cells), paired_limits=separated(cells), suite=suite(cells),
                by_limit={str(ms): contest.totals([c for c in cells if c["limit_ms"] == ms]) for ms in LIMITS},
                best_scale_in_hindsight=contest.scale_bounds(bounds))


def score(data, schedules=None, *, panel=device.STANDARD):
    counts = validate(data, panel)
    specs = device.registered(panel)
    factor = crossover.prior_scale()
    scores = {}
    if schedules is None:
        schedules, _ = device_replay.results(panel)
    require(data["meta"]["cpu"] not in (1, 3), "expected a fresh core for common limits")
    require(set(schedules) == {"forward", "reverse"}, "missing prediction schedule")
    for order, rows in schedules.items():
        require(len(rows) == len(specs) and all(model.exact_object(row["spec"], s)
                                                for row, s in zip(rows, specs, strict=True)),
                "mismatched deadline case")
        estimates = [r["estimates"][0] for r in rows]
        # Same rounding as the earlier host-clock comparison. Native controls
        # use distinct, generous trials and never any of the target votes.
        scaled = [(ns * factor.numerator + factor.denominator // 2) // factor.denominator for ns in estimates]
        twice = [model.native.twice_median(r["references"]) for r in rows]
        scores[order] = dict(ordinary=score_times(specs, counts, estimates),
                             prior_clock=score_times(specs, counts, scaled),
                             native=score_times(specs, counts, [(n + 1) // 2 for n in twice]))

    nonmonotone = [s["case"] for i, s in enumerate(specs)
                   if any(set(counts[i, low]) == {AC} and set(counts[i, high]) == {TLE}
                          for low, high in product(LIMITS, repeat=2) if low < high)]
    return dict(authority="diagnostic_only", model_sha256=model.FROZEN_SHA256, host=data["meta"],
                registration=panel.registration, limits_ms=LIMITS, launches=3 * len(counts),
                prior_clock_factor=float(factor), nonmonotone_unanimous=nonmonotone, predictions=scores)


def read(panel=device.STANDARD, cpu=2):
    suffix = "-cpu0" if cpu == 0 else ""
    data = revision.read(model.HERE / f"{panel.name}-limits{suffix}.json.gz")
    require(model.fingerprint(data) == PINS[panel.name, cpu] and data["meta"]["cpu"] == cpu,
            "different native limits archive")
    return data


def registered_score(panel=device.STANDARD):
    return score(read(panel), panel=panel)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--requests", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pack", type=Path)
    mode.add_argument("--check", type=Path)
    parser.add_argument("--cpu", type=int)
    device.select_panel(parser)
    args = parser.parse_args()
    if args.cpu is not None and (args.cpu < 0 or args.cpu in (1, 3)):
        parser.error("use a different CPU than the two worker schedules")
    if args.check:
        if args.archive or args.requests or args.cpu is None:
            parser.error("--check requires --cpu only")
        require(not device.check(args.check, args.panel), "expected forward registration")
        print("forward", args.panel.registration)
        return
    if args.pack:
        if not args.requests or not args.archive or args.archive.exists():
            parser.error("supply the original --requests and a new --archive")
        require(not device.check(args.requests, args.panel), "expected forward registration")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows)
        require(args.cpu is None or meta["cpu"] == args.cpu, "different CPU")
        result = score(data, panel=args.panel)
        revision.write(args.archive, data)
    elif args.archive or args.requests or args.cpu is not None:
        parser.error("use --pack with an archive or --check with a CPU")
    else:
        result = registered_score(args.panel)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
