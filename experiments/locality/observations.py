"""Compare automatic Aonohako observations against their native runs, one JSON object per line."""
import argparse
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
from statistics import median, quantiles
import sys

from . import default_model as model

# Aonohako runvalidation.MaxTimeMs applies to real limits. Simulations
# with a hypothetical deadline do not use this restriction.
MAX_TIME_MS = 600_000
BASELINE_COMPONENTS = ("rusage_baseline_user_ns", "rusage_baseline_system_ns")

# One worker result per line. Do not use a selected repeat, a normalized
# time, a work-based verdict or the instrumented replay's resource use.
EXCLUDE = {"raw_cpu_time_ns", "raw_cpu_time_ms", "cpu_time_sampling", "cpu_time_normalization",
           "steps", "match", "participants", "started_participants", "communication_cpu_by_role"}


def cpu_sample(row):
    """Check one unnormalized worker receipt, including the selected source."""
    model.require(isinstance(row, dict), "expected a worker result")
    model.check_keys(row, optional=("limit_ms", "cpu_time_ns", "cpu_time_ms", "cpu_accounting", "process_cpu_time_ms"),
                     forbidden=EXCLUDE)
    account = row.get("cpu_accounting")
    model.require(isinstance(account, dict) and account.get("selected_source") in
                  ("process_clock", "wait_rusage", "cgroup"), "missing native CPU accounting source")
    model.check_keys(account, optional=BASELINE_COMPONENTS)
    ns = model.uint(row.get("cpu_time_ns"), "native CPU time")
    ms = model.uint(row.get("cpu_time_ms"), "native milliseconds")
    model.require(ns > 0 and ms == (ns + 999_999) // 1_000_000, "inconsistent native CPU time")
    source = account["selected_source"]
    peak = model.uint(account.get("process_clock_peak_ns"), "process clock peak")
    waited = model.uint(account.get("wait_target_ns"), "final wait time")
    # sandbox_exec chooses the polling peak on ties. A cgroup run
    # does not use a final wait measurement as the contestant's time.
    model.require((source == "process_clock" and ns == peak >= waited)
                  or (source == "wait_rusage" and ns == waited > peak)
                  or (source == "cgroup" and ns > peak and not waited and ns % 1000 == 0),
                  "inconsistent native CPU accounting source")
    reason = row.get("verdict_source")
    # A process clock poll over budget triggers an immediate stop. Only
    # a later wait or cgroup reading can first cross the limit at exit.
    if reason == "cpu_time":
        model.require(peak > 0, "missing process clock stop")
    if reason in ("cpu_time_final", "cpu_time_cgroup_final"):
        expected = "wait_rusage" if reason == "cpu_time_final" else "cgroup"
        model.require(source == expected, "inconsistent final CPU source")
    if any(key in account for key in BASELINE_COMPONENTS):
        parts = sum(model.uint(account.get(key), key) for key in BASELINE_COMPONENTS)
        model.require(parts == model.uint(account.get("rusage_baseline_ns"), "wait baseline"),
                      "inconsistent wait baseline")
    if waited or "process_cpu_time_ms" in row:
        user = model.uint(account.get("wait_user_ns"), "wait user time")
        system = model.uint(account.get("wait_system_ns"), "wait system time")
        total = model.uint(user + system, "wait CPU total")
        # Process time includes the helper and is truncated. Contestant
        # time is rounded up after the worker selects the native source.
        if "process_cpu_time_ms" in row:
            model.require(model.uint(row["process_cpu_time_ms"], "process milliseconds") == total // 1_000_000,
                          "inconsistent process CPU time")
    if waited:
        # Only a run without a cgroup sets a wait target. A late poll may
        # still win or tie, so verify every positive wait, not just winners.
        model.require(row.get("verdict_source") not in ("cpu_time_cgroup", "cpu_time_cgroup_final"),
                      "cgroup timeout with a final wait target")
        baseline = model.uint(account.get("rusage_baseline_ns"), "wait baseline")
        model.require(total - baseline == waited,
                      "inconsistent final wait time")
    return source, ns, peak


def observation(row, frozen):
    model.require(isinstance(row, dict) and "work_measurement_observation" in row,
                  "expected a native result with an automatic observation")
    source, ns, peak = cpu_sample(row)
    reason = row.get("verdict_source")
    # Only a separately supplied copy of the request limit is a deadline.
    # Response time_ms is elapsed wall time. The estimator validates the
    # observation, output check, verdict source and installation itself.
    limit = model.uint(row["limit_ms"], "request limit", MAX_TIME_MS) if "limit_ms" in row else None
    result = model._predict(row, frozen, model.FROZEN_SHA256, limit)
    timed_out = row["status"] == "Time Limit Exceeded"
    # The worker retains the maximum CPU time, including a running
    # measurement that triggered a stop before final accounting.
    if not timed_out:
        model.require(ns <= MAX_TIME_MS * 1_000_000, "native time exceeds every request limit")
    if limit is not None or timed_out:
        final = reason in ("cpu_time_final", "cpu_time_cgroup_final")
        # Without an annotation, test only whether a whole-ms limit could
        # have produced this timeout. A final stop must fit every prior poll.
        minimum = max(1, (peak + 999_999) // 1_000_000) if final else 1
        model.require(minimum <= MAX_TIME_MS, "no possible request limit before final CPU stop")
        boundary = (limit if limit is not None else minimum) * 1_000_000
        model.require((ns > boundary) == timed_out, "native result disagrees with request limit")
        if reason == "cpu_time":
            # A final wait or cgroup reading can overtake the poll that
            # stopped the process. The polling peak must still exceed the limit.
            model.require(peak > boundary, "process clock did not exceed the request limit")
        elif reason == "cpu_time_cgroup":
            model.require(ns >= boundary + 1000, "missing whole-microsecond cgroup stop")
        elif final:
            model.require(peak <= boundary, "process clock exceeded the limit before exit")
    return source, timed_out, ns, result


def summarize(lines):
    """Count individual requests, without grouping by problem or fitting any parameter."""
    frozen = model.read_model()
    sources = Counter()
    languages = Counter()
    errors = []
    distances = []
    bands = {"one_side": [], "straddles": []}
    timeouts = within = floor = doubled = halved = 0
    within20 = tight = short = long = long_within = 0
    for line, raw in enumerate(lines, 1):
        try:
            row = model.decode_report(raw)
            source, timed_out, actual, result = observation(row, frozen)
        except (ValueError, TypeError, KeyError, RecursionError) as error:
            raise ValueError(f"line {line}: {error}") from error
        sources[source] += 1
        report = row["work_measurement_observation"]["report"]
        # The estimator has already checked that every explicit label agrees.
        language = model.worker_language(row, report) or "unlabeled"
        languages[language] += 1
        if "simulated_over_limit" in result:
            group = "straddles" if result["development_band_straddles_limit"] else "one_side"
            bands[group].append((timed_out, result["simulated_over_limit"]))
            distances.append((result["estimated_cpu_ns"], result["limit_ms"], timed_out))
        if timed_out:
            # The native sample ended at a CPU limit. It cannot measure
            # the runtime of the full computation observed in the replay.
            timeouts += 1
            continue
        estimate = result["estimated_cpu_ns"]
        error = abs(estimate - actual)
        errors.append(error * 100 / actual)
        hit = error * 10 <= 3 * actual
        within20 += error * 5 <= actual
        within += hit
        floor += error <= 10_000_000 or hit
        tight += error <= 5_000_000 or error * 10 <= actual
        short += actual <= 10_000_000
        if actual >= 100_000_000:
            long += 1
            long_within += hit
        doubled += estimate > 2 * actual
        halved += 2 * estimate < actual
    model.require(sources, "empty observation stream")
    # Inclusive interpolation matches the benchmark's linear percentiles.
    midpoint = tail = None
    if errors:
        midpoint = round(median(errors), 2)
        tail = round(quantiles(errors, n=100, method="inclusive")[94], 2) if len(errors) > 1 else midpoint
    completed = dict(n=len(errors), median_pct=midpoint, p95_pct=tail,
                     within_20pct=within20, within_30pct=within, within_30pct_or_10ms=floor,
                     within_10pct_or_5ms=tight, zero_within_10ms=short,
                     at_least_100ms=dict(n=long, within_30pct=long_within),
                     over_by_factor_two=doubled, under_by_factor_two=halved)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                model_sha256=model.FROZEN_SHA256, n=sum(sources.values()), cpu_sources=dict(sources),
                languages=dict(languages),
                cpu_timeouts=timeouts, completed=completed,
                deadlines=model.verdict_errors(bands["one_side"] + bands["straddles"]),
                distance_to_limit_pct=model.deadline_distances(distances),
                deadlines_by_development_band={key: model.verdict_errors(values) for key, values in bands.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="native responses as JSONL, or - for stdin")
    args = parser.parse_args()
    try:
        source = nullcontext(sys.stdin.buffer) if args.file == "-" else Path(args.file).open("rb")
        with source as stream:
            print(json.dumps(summarize(stream), indent=2, allow_nan=False))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
