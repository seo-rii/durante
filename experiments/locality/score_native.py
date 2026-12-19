#!/usr/bin/env python3
"""Check the registered native panel and score one common price per feature."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from time_features import nnls

# Canonical projection of the three original registrations and seven
# independent timings per input. No measured v15 field enters this digest.
REFERENCE = "5b90a626eb1e41ca71d01c7506f0241dae10e5c775d0913698dd1ac11ece61d5"
FRESH = "d27ebde5b767e67531a84322ddf163b9d3d6564f64d4217b5b2160dbb5408da1"
ATLAS = "2c319606c080a60fbc579d7efd85434cecd10755620d0b9d0b015dedecdd239f"
REFINE = "87340a3c2b371da9671e08846b508d5a25de0f308885f7ec5a729ee9aedd903d"
PARALLEL = "e034623903dbb59e5aac190ba5ea0ab53b96ff8e2c290b68f4ae775e908783f7"
IDENTITY = ("panel", "problem", "language", "case", "request_sha256", "input_sha256",
            "binary_sha256", "source_sha256", "gce_samples_ns")
BASE = ("instructions", "movs_bytes", "stos_bytes")
# Aonohako's historical C++ trial, from docs/durante/cloud-run-cpp20-v10-performance.json.
TRIAL_NUMERATORS = (233_273_561, 38_663_059, 71_296_759)
COUNTERS = {"version", "serial_pairs", "serial_far", "parallel_pairs", "parallel_far"}
EARLY_ACTIVITY = ("blocks", "branch_pairs", "changes", "divides", "indirect", "excess_x4", "addresses", "regions")
ACTIVITY = (*EARLY_ACTIVITY, "pressure_x128")
REP_LOCALITY = ("movs_wide_bytes", "movs_stream_bytes", "stos_wide_bytes", "stos_stream_bytes")
REP_ENTRIES = ("movs_entries", "stos_entries")
REP_FIELDS = ("rep_locality", *REP_ENTRIES)
MODELS = {"work": BASE, "startup_work": ("launch", *BASE),
          "startup_work_locality": ("launch", *BASE, "serial_near", "serial_far",
                                    "parallel_near", "parallel_far")}


def work(instructions, movs_bytes, stos_bytes, obs):
    """Only terminal counters enter the model. Local timings are separate."""
    if (not isinstance(obs, dict) or set(obs) != COUNTERS or obs["version"] != 1
            or not all(type(v) is int and 0 <= v < 2**64 for v in
                       (*obs.values(), instructions, movs_bytes, stos_bytes)) or not instructions):
        raise ValueError("invalid work or locality counters")
    data = dict(launch=1, instructions=instructions, movs_bytes=movs_bytes, stos_bytes=stos_bytes)
    for bucket in ("serial", "parallel"):
        far = obs[bucket + "_far"]
        near = obs[bucket + "_pairs"] - far
        if near < 0:
            raise ValueError("more far samples than pairs")
        data[bucket + "_near"] = near
        data[bucket + "_far"] = far
    return data


def features(row):
    if (row["arm"] != "v15" or
            not all(type(v) is int and 0 < v < 2**64 for v in (row["cpu_ns"], row["wall_ns"]))):
        raise ValueError(f"{row['case']}: invalid work or measurement")
    return work(row["instructions"], row["movs_bytes"], row["stos_bytes"], row["locality"])


def activity(sample, *, early=False, serial_far=0):
    # Only the pinned preview and original footprint archives predate
    # pressure. Never synthesize zero for an unavailable measurement.
    fields = EARLY_ACTIVITY if early else ACTIVITY
    v2 = not early and isinstance(sample, dict) and sample.get("version") == 2
    if v2:
        fields = (*fields, "periodic_changes", "write_evictions", "load_delay_x4",
                  "overlapped_divides", "bounded_hops")
    if (not isinstance(sample, dict) or set(sample) != {"version", *fields}
            or not all(type(v) is int and 0 <= v < 2**64 for v in sample.values())
            or sample["version"] != (2 if v2 else 1)
            or sample.get("periodic_changes", 0) > sample["changes"]
            or not sample["changes"] <= sample["branch_pairs"] <= sample["blocks"]
            or not sample["regions"] <= sample["addresses"] <= sample["blocks"]
            or sample.get("write_evictions", 0) > sample["blocks"] - sample["addresses"]
            or sample.get("overlapped_divides", 0) > sample["divides"]
            or sample.get("bounded_hops", 0) > min(sample["blocks"], serial_far)
            or max(sample["divides"], sample["indirect"]) > 3 * sample["blocks"]
            or sample["excess_x4"] > 127 * sample["blocks"]
            or (not early and max(sample["pressure_x128"], sample.get("load_delay_x4", 0))
                > 2048 * sample["blocks"])):
        raise ValueError("invalid activity sample")
    return {k: sample[k] for k in fields}


def rep_locality(sample, totals):
    if (not isinstance(sample, dict) or set(sample) != {"version", *REP_LOCALITY}
            or not all(type(v) is int and 0 <= v < 2**64 for v in sample.values())
            or sample["version"] != 1 or any(
                not sample[op + "_stream_bytes"] <= sample[op + "_wide_bytes"] <= totals[op + "_bytes"]
                for op in ("movs", "stos"))):
        raise ValueError("invalid REP locality")
    # A zero-count instruction still has an entry. Earlier benchmark
    # projections kept the bytes alone, so never invent their entry counts.
    if any(type(totals.get(k)) is not int or not 0 <= totals[k] < 2**64 for k in REP_ENTRIES) or (
            sum(totals[k] for k in REP_ENTRIES) >= 2**64 or any(
                totals[op + "_bytes"] and not totals[op + "_entries"] for op in ("movs", "stos"))):
        raise ValueError("invalid REP entry counts")
    # A span starts empty. Its first nonempty request cannot count if
    # it fits. Any positive coverage includes an entire crossing request.
    # Each other entry can leave at most one span unmarked.
    for op in ("movs", "stos"):
        size, entries = totals[op + "_bytes"], totals[op + "_entries"]
        for width, limit in (("wide", 1 << 20), ("stream", 16 << 20)):
            covered = sample[op + "_" + width + "_bytes"]
            max_unmarked = (entries - int(covered > 0)) * limit
            if size - covered > max_unmarked or (covered == size and 0 < size <= limit):
                raise ValueError("inconsistent REP locality and entry counts")
    return {**{k: sample[k] for k in REP_LOCALITY}, **{k: totals[k] for k in REP_ENTRIES}}


def all_features(row, *, early=False):
    result = features(row)
    result.update(activity(row["activity"], early=early, serial_far=result["serial_far"]))
    if any(k in row for k in REP_FIELDS):
        result.update(rep_locality(row.get("rep_locality"), row))
    return result


def load(path, group="native", *, randomized=False):
    with path.open() as stream:
        meta = json.loads(next(stream))
        return validate(meta, map(json.loads, stream), group, randomized=randomized)


def validate(meta, observations, group, *, randomized=False):
    rows = sorted(observations, key=lambda r: r["case"])
    expected, panels, keys = {
        "native": (REFERENCE, ["expanded", "long", "transfer"], IDENTITY),
        "fresh": (FRESH, ["fresh"], (*IDENTITY, "tier")),
        "atlas": (ATLAS, ["atlas"], (*IDENTITY, "tier", "split")),
        "refine": (REFINE, ["refine"], (*IDENTITY, "tier", "category")),
        "parallel": (PARALLEL, ["parallel"], IDENTITY),
    }[group]
    labels = [{k: row[k] for k in keys} for row in rows]
    if sha256(json.dumps(labels, sort_keys=True, separators=(",", ":")).encode()).hexdigest() != expected:
        raise ValueError("missing, duplicate or changed reference")
    if (sorted(meta["panels"]) != panels or type(meta["aslr_disabled"]) is not bool
            or meta["aslr_disabled"] == randomized):
        raise ValueError("incompatible capture")
    if "v14" in meta:
        paired_cost(rows)
    sampled = any("activity" in r for r in rows)
    motion = any(k in r for r in rows for k in REP_FIELDS)
    for row in rows:
        features(row)
        if sampled:
            activity(row.get("activity"), serial_far=row["locality"]["serial_far"])
        if motion:
            if not sampled:
                raise ValueError("missing activity")
            rep_locality(row.get("rep_locality"), row)
        if ("v14" in row) != ("v14" in meta) or ("first" in row) != ("v14" in meta):
            raise ValueError("incomplete pairing")
    return meta, rows


def twice_median(samples):
    values = sorted(samples)
    return values[(len(values) - 1) // 2] + values[len(values) // 2]


def conflicts(rows, *, floor_ms=10, deadlines=False, extract=features):
    """Exact minimum failures of a monotone function on the observed counters.

    Allow the full range of native readings, even though the target is
    their median. The ordinary bands use tenths of a nanosecond. The
    deadline bands use twentieths to preserve even-sample medians.
    For deadline tests, keep only cases where all runs agree at
    both synthetic limits. A pass at the lower limit is a mistake.
    """
    names, work, bounds = [], [], []
    for r in rows:
        times = r["gce_samples_ns"]
        lo, hi = min(times), max(times)
        if deadlines:
            twice = twice_median(times)
            if 20 * lo <= 9 * twice or 20 * hi > 11 * twice:
                continue
            # The lower endpoint is open. All thresholds lie on this
            # grid, so the very next tick suffices even for real prices.
            bounds.append((9 * twice + 1, 11 * twice))
        else:
            floor = floor_ms * 10_000_000
            bounds.append((max(0, 10 * lo - max(3 * lo, floor)), 10 * hi + max(3 * hi, floor)))
        names.append(r["case"])
        work.append(tuple(extract(r).values()))

    # If A costs no more in any field but needs a higher estimate than
    # B can accept, A and B cannot both pass. This relation is transitive.
    edges = [[] for _ in names]
    witness, largest = None, 0
    for a, (low, _) in enumerate(bounds):
        for b, (_, high) in enumerate(bounds):
            if low > high and all(x <= y for x, y in zip(work[a], work[b])):
                edges[a].append(b)
                if low - high > largest:
                    largest = low - high
                    witness = dict(slower=names[a], faster=names[b], gap_ticks=largest,
                                   ticks_per_ns=20 if deadlines else 10)

    chains = conflict_chains(names, edges)
    return {"n": len(names), "minimum_errors": sum(len(c) - 1 for c in chains),
            "witness": witness, "chains": chains}


def price_conflicts(rows, extract):
    """Certify misses for *any* fixed nonnegative prices on these features.

    Allow 30% or 10 ms, whichever is larger, against any time in the
    entire observed range. Estimates round up once to whole nanoseconds.
    If A needs a raw charge > L and B must cost <= U, the two cannot
    both pass when every feature satisfies A[i]*U <= B[i]*L. A startup
    feature equal to one in every row takes care of a common intercept.

    The relation is transitive since each row has L < U. Conflicts among
    three or more rows can force additional misses beyond this bound.
    """
    def entry(row):
        times = row["gce_samples_ns"]
        lo, hi = min(times), max(times)
        # ceil(raw) >= ceil(minimum) iff raw > ceil(minimum) - 1.
        lower = min((7 * lo + 9) // 10, lo - 10_000_000) - 1
        upper = max(13 * hi // 10, hi + 10_000_000)
        return row["case"], extract(row), lower, upper

    return charge_conflicts(map(entry, rows))


def charge_conflicts(entries):
    """Each entry constrains the unrounded charge to (lower, upper].

    A real CPU deadline supplies only one bound. Use None for the
    missing side. Comparing integer products preserves equality.
    """
    names, work, bounds = [], [], []
    keys = None
    for name, values, lower, upper in entries:
        if keys is None:
            keys = tuple(values)
        if (values.keys() != set(keys) or values.get("launch") != 1
                or not all(type(x) is int and x >= 0 for x in values.values())):
            raise ValueError("incompatible nonnegative charges")
        names.append(name)
        work.append(tuple(values[k] for k in keys))
        bounds.append((lower, upper))

    edges = [[] for _ in names]
    for a, (lower, _) in enumerate(bounds):
        if lower is None:
            continue
        for b, (_, upper) in enumerate(bounds):
            if upper is not None and lower >= upper and all(x * upper <= y * lower for x, y in zip(work[a], work[b])):
                edges[a].append(b)
    chains = conflict_chains(names, edges)
    return {"n": len(names), "forced_misses": sum(len(c) - 1 for c in chains), "chains": chains}


def conflict_chains(names, edges):
    # Bipartite matching gives a partition into chains. Transitivity
    # means each chain of k cases forces at least k-1 failures.
    previous = {}

    def extend(a, visited):
        for b in edges[a]:
            if b in visited:
                continue
            visited.add(b)
            if b not in previous or extend(previous[b], visited):
                previous[b] = a
                return True
        return False

    for a in range(len(names)):
        extend(a, set())
    following = {a: b for b, a in previous.items()}
    chains = []
    for start in following.keys() - previous.keys():
        chain = [start]
        while chain[-1] in following:
            chain.append(following[chain[-1]])
        chains.append([names[i] for i in chain])

    # Check the matching against a maximum set with no conflicting pair.
    # From unmatched left vertices,
    # follow alternating paths. Reachable left vertices whose right
    # copies are unreachable form an antichain. For arbitrary monotone
    # functions its members can take the largest lower bound below them.
    # A common linear price vector need not attain that optimum.
    kept = set(range(len(names))) - following.keys()
    pending = list(kept)
    reached = set()
    while pending:
        for b in edges[pending.pop()]:
            if b not in reached:
                reached.add(b)
                kept.add(previous[b])
                pending.append(previous[b])
    kept -= reached
    if (sum(len(c) - 1 for c in chains) != len(names) - len(kept) or
            any(kept.intersection(edges[a]) for a in kept)):
        raise ValueError("inconsistent monotonicity certificate")
    return sorted(chains)


def forecast(rows, keys, *, by_problem, extract=features):
    """Scale and fit only on training rows. Training sees no problem or language IDs."""
    import numpy as np

    x = np.array([[data[k] for k in keys] for data in map(extract, rows)], dtype=float)
    cpu = np.array([median(r["gce_samples_ns"]) for r in rows]) / 1e6
    groups = np.array([r["problem"] if by_problem else r["panel"] for r in rows])
    predictions = np.full(len(rows), np.nan)
    for group in sorted(set(groups)) if by_problem else ["expanded"]:
        train = groups != group if by_problem else groups == group
        scaled = x / np.maximum(1, x[train].max(axis=0))
        weights = nnls(scaled[train] / cpu[train, None], np.ones(train.sum()))
        predictions[~train] = scaled[~train] @ weights
    # A single expansion fit has one common vector. Cross-validation
    # instead changes the training set on each fold.
    prices = None if by_problem else dict(zip(keys, weights * 1e6 / np.maximum(1, x[train].max(axis=0))))
    return predictions, prices


def metric(rows, prediction, select):
    import numpy as np

    wanted = np.array([select(r) for r in rows])
    target_ns = np.array([median(r["gce_samples_ns"]) for r in rows])[wanted]
    target = target_ns / 1e6
    estimate = prediction[wanted]
    if not np.isfinite(estimate).all():
        raise ValueError("missing held-out prediction")
    delta = np.abs(estimate - target)
    pct = delta / target * 100
    # Form exact thresholds from the reference nanoseconds before
    # converting to prediction units. Equality is a pass.
    # Acquisitions have different numbers of native repeats. Compare
    # each limit to the extremes of its own complete sample.
    minimum = np.array([min(r["gce_samples_ns"]) for r in rows])[wanted]
    maximum = np.array([max(r["gce_samples_ns"]) for r in rows])[wanted]
    passed = estimate <= (9 * target_ns) / 10_000_000
    timeout = estimate > (11 * target_ns) / 10_000_000
    above = 10 * minimum > 9 * target_ns
    below = 10 * maximum <= 11 * target_ns

    def within(tenths, floor_ms=0):
        margin = np.maximum(10_000_000 * floor_ms, tenths * target_ns)
        low = (10 * target_ns - margin) / 10_000_000
        high = (10 * target_ns + margin) / 10_000_000
        return int(((estimate >= low) & (estimate <= high)).sum())

    return {"n": int(wanted.sum()), "zero_within_10ms": int((target <= 10).sum()),
            "within_20pct": within(2),
            "within_30pct": within(3),
            "within_30pct_or_10ms": within(3, 10),
            "within_10pct_or_5ms": within(1, 5),
            "median_pct": round(float(np.median(pct)), 2),
            "p95_pct": round(float(np.quantile(pct, .95)), 2),
            "worst_pct": round(float(pct.max()), 2),
            "p95_ms": round(float(np.quantile(delta, .95)), 3),
            "p99_ms": round(float(np.quantile(delta, .99)), 3),
            "worst_ms": round(float(delta.max()), 3),
            "false_pass_at_90pct": int(passed.sum()),
            "false_timeout_at_110pct": int(timeout.sum()),
            "all_above_90pct": int(above.sum()),
            "all_at_most_110pct": int(below.sum()),
            "false_pass_vs_all": int((passed & above).sum()),
            "false_timeout_vs_all": int((timeout & below).sum()),
            "both_limits_stable": int((above & below).sum()),
            "errors_when_both_stable": int(((passed | timeout) & above & below).sum())}


def paired_cost(rows):
    """Compare like-for-like local CPU. Never divide this by the remote labels."""
    if not any("v14" in r for r in rows):
        return None
    changes = {}
    for r in rows:
        ref = r.get("v14", {})
        if (set(ref) != {*BASE, "cpu_ns", "wall_ns"} or
                not all(type(v) is int and 0 <= v < 2**64 for v in ref.values()) or
                min(ref["cpu_ns"], ref["wall_ns"], ref["instructions"]) == 0 or
                r.get("first") not in ("v14", "v15")):
            raise ValueError(f"{r['case']}: missing or invalid baseline")
        diff = {k: r[k] - ref[k] for k in BASE if r[k] != ref[k]}
        if diff:
            changes[r["case"]] = diff

    def cost(subset):
        before = sum(r["v14"]["cpu_ns"] for r in subset)
        after = sum(r["cpu_ns"] for r in subset)
        ratios = [r["cpu_ns"] / r["v14"]["cpu_ns"] for r in subset]
        return {"n": len(subset), "v14_ms": round(before / 1e6, 3), "v15_ms": round(after / 1e6, 3),
                "ratio": round(after / before, 4), "median_ratio": round(median(ratios), 4),
                "faster": sum(r < 1 for r in ratios)}
    groups = {"all": cost(rows)}
    for key in ("panel", "language", "first"):
        for name in sorted({r[key] for r in rows}):
            groups[key + "_" + name] = cost([r for r in rows if r[key] == name])
    return {"costs": groups, "work_changes": changes}


def trial_prediction(rows):
    import numpy as np

    # The original trial rounds up only once, after combining the counters.
    return np.array([(sum(r[key] * rate for key, rate in zip(BASE, TRIAL_NUMERATORS)) +
                      999_999_999) // 1_000_000_000 for r in rows]) / 1e6


def score(rows, models=MODELS, extract=features):
    results = {}
    known = {r["problem"] for r in rows if r["panel"] == "expanded"}
    seen = {r["binary_sha256"] for r in rows if r["panel"] == "expanded"}
    groups = {
        "all_unfitted": lambda r: r["panel"] != "expanded",
        "long": lambda r: r["panel"] == "long",
        "long_reused_binary": lambda r: r["panel"] == "long" and r["binary_sha256"] in seen,
        "long_new_binary": lambda r: r["panel"] == "long" and r["binary_sha256"] not in seen,
        "transfer": lambda r: r["panel"] == "transfer",
        "transfer_new_problem": lambda r: r["panel"] == "transfer" and r["problem"] not in known,
        "transfer_reused_problem": lambda r: r["panel"] == "transfer" and r["problem"] in known,
        "cpp": lambda r: r["panel"] != "expanded" and r["language"] == "CPP20",
        "rust": lambda r: r["panel"] != "expanded" and r["language"] == "RUST2024",
    }
    for model, keys in models.items():
        hold, prices = forecast(rows, keys, by_problem=False, extract=extract)
        grouped, _ = forecast(rows, keys, by_problem=True, extract=extract)
        results[model] = {
            "fit_expanded_ns": prices,
            "fixed": {name: metric(rows, hold, test) for name, test in groups.items()},
            "by_problem": metric(rows, grouped, lambda r: True),
            "by_problem_100ms": metric(rows, grouped, lambda r: median(r["gce_samples_ns"]) >= 100_000_000),
        }
    trial = trial_prediction(rows)
    results["v10_trial"] = {"fixed": {name: metric(rows, trial, test) for name, test in groups.items()},
                            "all": metric(rows, trial, lambda r: True)}
    samples = [r["locality"]["serial_pairs"] + r["locality"]["parallel_pairs"] for r in rows]
    observed = Counter(r["panel"] for r, n in zip(rows, samples) if n)
    return {"cases": len(rows), "problems": len({r["problem"] for r in rows}),
            "sources": len({r["source_sha256"] for r in rows}),
            "observed": observed, "at_least_1024_pairs": sum(n >= 1024 for n in samples),
            "pairs": sum(samples), "results": results, "paired": paired_cost(rows),
            "conflicts": conflicts(rows, extract=extract),
            "unfitted_conflicts": conflicts([r for r in rows if r["panel"] != "expanded"], extract=extract),
            "relative_conflicts": conflicts(rows, floor_ms=0, extract=extract),
            "deadline_conflicts": conflicts(rows, deadlines=True, extract=extract)}


def external_scores(results, rows, extract=features):
    """Only use the fixed expansion prices. Tiers are defined by input generation."""
    import numpy as np

    top = max(r["tier"] for r in rows)
    groups = {"all": lambda r: True, "largest_tier": lambda r: r["tier"] == top}
    if "split" in rows[0]:
        groups["development"] = lambda r: r["split"] == "development"
        groups["reserved"] = lambda r: r["split"] == "reserved"
    scores = {}
    for model, result in results.items():
        if model == "v10_trial":
            pred = trial_prediction(rows)
        else:
            prices = result["fit_expanded_ns"]
            pred = np.array([sum(v * data[k] for k, v in prices.items())
                             for data in map(extract, rows)]) / 1e6
        scores[model] = {k: metric(rows, pred, test) for k, test in groups.items()}
    pairs = [r["locality"]["serial_pairs"] + r["locality"]["parallel_pairs"] for r in rows]
    return {"cases": len(rows), "problems": len({r["problem"] for r in rows}),
            "observed": sum(n > 0 for n in pairs), "at_least_1024_pairs": sum(n >= 1024 for n in pairs),
            "pairs": sum(pairs), "results": scores, "paired": paired_cost(rows),
            "conflicts": conflicts(rows, extract=extract),
            "deadline_conflicts": conflicts(rows, deadlines=True, extract=extract)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, nargs="?", default=HERE / "native216.jsonl")
    parser.add_argument("--fresh", type=Path, help="score the independent eight-solver panel too")
    parser.add_argument("--atlas", type=Path, help="score the two largest tiers of 32 more solvers")
    args = parser.parse_args()
    meta, rows = load(args.run)
    result = score(rows)
    for group in ("fresh", "atlas"):
        path = getattr(args, group)
        if not path:
            continue
        other, external = load(path, group)
        if any(meta.get(k) != other.get(k) for k in ("drrun", "core", "client", "v14")):
            raise ValueError("cannot transfer prices across different clients or engines")
        result[group] = external_scores(result["results"], external)
    print(json.dumps(result, indent=2))
