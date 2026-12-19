"""Replay the full native arm of the 54-request judge transfer.

One execution per solver/input supplies every deadline. Compare stdout
separately so a timeout predicted to finish can still be a wrong answer.
This extends the six-input boundary study and includes those same limits.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import json
import os
from pathlib import Path
import tempfile

from . import boundary_panel as boundary, default_model as model, independent, limit_coverage, validation
from .archive_panel import check, digest, git, verified


ARCHIVE = model.HERE / "contest.json.gz"
IDENTITY = (*boundary.IDENTITY, "role", "held_out", "oracle_sha256")
REFERENCE = "0f1c78352b721919efd6dd7a618f6ce4510df1ee9de8bea4e103c7072bd70da4"
AC, WA, TLE = "Accepted", "Wrong Answer", "Time Limit Exceeded"


def registered(aonohako, payload, *, with_oracle=False):
    registry, member, cases, freeze, corpus, options = boundary.registrations(aonohako, payload)
    plan = registry["plan"]
    sources = {k: digest(git(aonohako, boundary.PILOT + "corpus/" + k + ".cpp"))
               for k in boundary.PROBLEMS}
    inputs = []
    for item in cases:
        problem = item["problem"]
        stdin = verified(item["stdin"].encode(), item["stdin_sha256"])
        answer = verified(item["expected_stdout"].encode(), item["stdout_sha256"])
        verified(item["solver_stdout"].encode(), item["solver_stdout_sha256"])
        held = item["split"] == "held_out"
        for role in ([item["role"]] if held else ["reference", "fast", "wrong", "slow"]):
            stem = problem + "-" + role
            binary = verified(member("pilot/corpus/" + stem), corpus[problem]["elf_sha256"][role])
            name = item["case_id"] if held else stem
            oracle = item["stdout_sha256"]
            if held:
                frozen = freeze["deadlines"][name]
                limits = [("low", frozen["low_ms"]), ("high", frozen["high_ms"]), ("ample", 30000)]
                expected = item["solver_stdout_sha256"]
            else:
                frozen = freeze["candidate"]["cases"][problem]
                labels = {"reference": ["low", "high"], "fast": ["contest", "stress"]}.get(role, ["contest"])
                limits = [(label, frozen[label + "_ms"]) for label in labels]
                # Only the calibration input's 'wrong' binary lacks a
                # separately registered output. Verify it against all
                # completed historical executions of this request below.
                expected = None if role == "wrong" else oracle
            if role == item["role"]:
                check(digest(binary) == item["binary_sha256"], "different registered solver")
            requests = boundary.requests(plan, options, item, binary, name, limits)
            spec = dict(case=name, problem=problem, language="CPP20", panel="contest", role=role,
                        source_sha256=sources[problem], input_sha256=digest(stdin), binary_sha256=digest(binary),
                        expected_sha256=expected, oracle_sha256=oracle, limits=requests, held_out=held)
            inputs.append((spec, binary, stdin, answer) if with_oracle else (spec, binary, stdin))

    specs = [packet[0] for packet in inputs]
    names = {"v12/native/" + t["cell"] for r in specs for t in r["limits"]}
    check(len(names) == 54 and names == {k for k in plan["request_hashes"] if k.startswith("v12/native/")},
          "incomplete native request set")
    boundary.attach_trials(aonohako, registry, specs, include_cpu=True)
    for row in specs:
        completed = {t["stdout_sha256"] for c in row["limits"] for t in c["trials"] if t["status"] in (AC, WA)}
        if row["expected_sha256"] is None:
            check(len(completed) == 1, "unverified solver output")
            row["expected_sha256"], = completed
        check(completed <= {row["expected_sha256"]}, "native completed outputs differ")
    return inputs


def reference(rows):
    return model.fingerprint([{k: r[k] for k in IDENTITY} for r in rows])


def contract():
    return dict(independent.contract(), panels=["contest"], reference_sha256=REFERENCE)


def validate(data):
    meta, rows = data["meta"], data["rows"]
    independent.validate_pairs(meta, rows, contract(), IDENTITY)
    check(reference(rows) == REFERENCE and len(rows) == 24, "changed contest receipts")
    return rows


def read(path=ARCHIVE):
    return validate(json.loads(gzip.decompress(path.read_bytes()), object_pairs_hook=model.unique))


def decisions(rows, prices):
    cells = []
    for row, estimate in zip(rows, validation.times(rows, {"price": prices})["price"], strict=True):
        output = AC if row["expected_sha256"] == row["oracle_sha256"] else WA
        for cell in row["limits"]:
            limit = cell["limit_ms"] * 1_000_000
            prediction = TLE if estimate > limit else output
            trials = cell["trials"]
            check(len(trials) == 6 and all(
                (t["status"] == TLE and t["verdict_source"] in ("cpu_time", "cpu_time_final"))
                or (t["status"] == output and t["verdict_source"] == "stdout"
                    and t["stdout_sha256"] == row["expected_sha256"]) for t in trials),
                "invalid reference verdict or output")
            actual = Counter(t["status"] for t in trials)
            cells.append(dict(cell=cell["cell"], predicted=prediction, predicted_ns=estimate,
                              limit_ms=cell["limit_ms"], boundary=cell["boundary"],
                              role=row["role"], held_out=row["held_out"], native=dict(actual)))
    return cells


def band_counts(decisions, frozen):
    """Separate time decisions by where the *development* band falls.

    Check the threshold after pricing and use the same inclusive limit as
    --report. Neither group has guaranteed coverage on a new problem.
    """
    groups = {"one_side": [], "straddles": []}
    for estimate, limit_ms, timeout in decisions:
        low, high = model.development_band(estimate, frozen)
        limit = limit_ms * 1_000_000
        group = "straddles" if low <= limit < high else "one_side"
        groups[group].append((timeout, estimate > limit))
    return {name: model.verdict_errors(rows) for name, rows in groups.items()}


def scale_bounds(decisions):
    """Optimistic error counts with one positive multiplier chosen in hindsight."""
    events = defaultdict(Counter)
    misses = 0
    for ns, limit_ms, timeout in decisions:
        events[Fraction(limit_ms * 1_000_000, ns)][timeout] += 1
        misses += timeout
    # All finish for sufficiently small multipliers. At a threshold the
    # tie still passes. Just above it every decision at that ratio flips.
    false_timeouts = 0
    outcomes = [(misses, false_timeouts)]
    for _, counts in sorted(events.items()):
        misses -= counts[True]
        false_timeouts += counts[False]
        outcomes.append((misses, false_timeouts))
    return dict(min_errors=min(m + f for m, f in outcomes),
                min_false_timeouts_without_misses=min(f for m, f in outcomes if not m),
                min_misses_without_false_timeouts=min(m for m, f in outcomes if not f))


def distinct_limits(rows, cells, *, frozen=None, price_keys=(), coverage=False):
    """One CPU decision per ELF, input and limit across IDs and output oracles."""
    runs = ((row, test) for row in rows for test in row["limits"])
    predictions = {}
    votes = {}
    labels = defaultdict(list)
    for (row, test), cell in zip(runs, cells, strict=True):
        program = (row["binary_sha256"], row["input_sha256"])
        limit = test["limit_ms"]
        ns = cell["predicted_ns"]
        model.require(cell["cell"] == test["cell"] and cell["limit_ms"] == limit
                      and predictions.get(program, ns) == ns, "inconsistent deadline prediction")
        predictions[program] = ns
        labels[program, limit].append(test["cell"])
        votes.setdefault((program, limit), set()).update(status == TLE for status in cell["native"])
    # Only group by the development band after merging all native replies.
    # AC and WA both finished. A single contrary timeout splits the limit.
    unanimous = [(predictions[program], limit, next(iter(actual)))
                 for (program, limit), actual in votes.items() if len(actual) == 1]
    decisions = [(actual, ns > limit * 1_000_000) for ns, limit, actual in unanimous]
    result = dict(model.verdict_errors(decisions), split=len(votes) - len(unanimous))
    if coverage:
        result["coverage"] = limit_coverage.score(rows, votes, predictions)
    if price_keys:
        charges = {}
        for row in rows:
            data = model.features(row)
            charges[row["binary_sha256"], row["input_sha256"]] = {
                k: model.priced_units(data, k) for k in price_keys}
        result["nonnegative_prices"] = model.native.charge_conflicts(
            (labels[program, limit][0], charges[program],
             limit if True in actual else None, limit if False in actual else None)
            for (program, limit), actual in votes.items() if len(actual) == 1)
    if frozen is not None:
        result["by_development_band"] = band_counts(unanimous, frozen)
        result["scale_bounds"] = scale_bounds(unanimous)
        result["distance_to_limit_pct"] = model.deadline_distances(unanimous)
        result["mistakes"] = []
        for (program, limit), actual in votes.items():
            ns = predictions[program]
            difference = ns - limit * 1_000_000
            if len(actual) == 1 and (difference > 0) not in actual:
                result["mistakes"].append(dict(cells=labels[program, limit], native_timeout=True in actual,
                                               limit_ms=limit, predicted_ns=ns, difference_ns=difference))
    return result


def totals(cells):
    unanimous = [c for c in cells if len(c["native"]) == 1]

    def matrix(pairs):
        counts = Counter(pairs)
        return dict(n=sum(counts.values()), correct=sum(n for (a, p), n in counts.items() if a == p),
                    missed_timeouts=sum(n for (a, p), n in counts.items() if a == TLE and p != TLE),
                    false_timeouts=sum(n for (a, p), n in counts.items() if a != TLE and p == TLE),
                    actual_to_predicted={a: {p: counts[a, p] for p in (AC, WA, TLE)} for a in (AC, WA, TLE)})

    return dict(cells=len(cells), split_cells=len(cells) - len(unanimous),
                unanimous=matrix((next(iter(c["native"])), c["predicted"]) for c in unanimous),
                trials=matrix((status, c["predicted"]) for c in cells for status, n in c["native"].items()
                              for _ in range(n)))


def score(rows, prices):
    cells = decisions(rows, prices)
    tight = [c for c in cells if c["boundary"] in ("low", "high")]
    ample = []
    for row in rows:
        if row["held_out"]:
            trial, = [c for c in row["limits"] if c["boundary"] == "ample"]
            ample.append(dict(row, gce_samples_ns=[t["cpu_ns"] for t in trial["trials"]]))
    times = validation.times(ample, {"ordinary": prices})["ordinary"]
    return dict(all=totals(cells), tight=totals(tight),
                held_out_tight=totals([c for c in tight if c["held_out"]]),
                original_tight=totals([c for c in tight if not c["held_out"]]),
                contest=totals([c for c in cells if c["boundary"] == "contest"]),
                ample_timing=model.evaluate(ample, {"ordinary": times})["scores"]["ordinary"]["all"], cells=cells)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("payload", "aonohako", "client", "drrun", "v14"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--timeout", type=int, default=900)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if args.capture or args.verify_only:
        if not args.payload or not args.aonohako:
            parser.error("supply --payload and --aonohako")
        inputs = registered(args.aonohako, args.payload)
        check(reference([r for r, _, _ in inputs]) == REFERENCE, "different contest registrations")
        if args.verify_only:
            print(REFERENCE)
            return
        if (not all((args.client, args.drrun, args.v14)) or args.archive.exists()
                or args.timeout <= 0 or args.cpu not in os.sched_getaffinity(0)):
            parser.error("supply both clients, launcher, new archive and valid CPU and timeout")
        with tempfile.TemporaryDirectory() as tmp:
            meta, rows = independent.measure_pairs(args, Path(tmp), inputs, contract())
        data = dict(meta=meta, rows=rows)
        validate(data)
        with args.archive.open("xb") as out:
            out.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    rows = read(args.archive)
    print(json.dumps({name: score(rows, prices) for name, prices in validation.candidates().items()}, indent=2))


if __name__ == "__main__":
    main()
