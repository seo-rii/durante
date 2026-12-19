"""Aonohako reference thresholds for one prediction or a set of repetitions."""
from .score_native import twice_median
from collect import uint

MS = 1_000_000
MAX_TIME_MS = 600_000  # Aonohako internal/runvalidation.MaxTimeMs


def whole_ms_limits(fast_ns, slow_ns):
    """Legal limits that pass the faster run and time out the slower."""
    # A tie passes, so the last limit is ceil(slow_ns / MS) - 1.
    first = max(1, (fast_ns + MS - 1) // MS)
    last = min(MAX_TIME_MS, (slow_ns - 1) // MS)
    return range(first, last + 1)


def whole_ms_gap(fast_ns, slow_ns):
    return bool(whole_ms_limits(fast_ns, slow_ns))


def _disagreements(false_pass, false_timeout):
    return dict(n=false_pass + false_timeout, false_pass=false_pass, false_timeout=false_timeout)


def native_gates(readings):
    median = (twice_median(readings) + 1) // 2
    low, high = min(readings), max(readings)
    return median, low >= 20 * MS, 10 * (high - low) <= median


def screen(rows, estimates):
    """Count inputs, including each nonempty disagreement interval just once."""
    n = within = long_enough = stable = both = both_within = 0
    false_pass = false_timeout = gated_pass = gated_timeout = 0
    for row, ns in zip(rows, estimates, strict=True):
        uint(ns, "estimated nanoseconds")
        readings = row["gce_samples_ns"]
        low, high = min(readings), max(readings)
        median, duration_ok, spread_ok = native_gates(readings)
        error_ok = 5 * abs(ns - median) <= median
        missed = whole_ms_gap(ns, low)
        early = whole_ms_gap(high, ns)

        n += 1
        within += error_ok
        long_enough += duration_ok
        stable += spread_ok
        false_pass += missed
        false_timeout += early
        if duration_ok and spread_ok:
            both += 1
            both_within += error_ok
            gated_pass += missed
            gated_timeout += early

    return dict(scope="Single prediction per input. No metered repetitions, work spread checks or qualification.",
                n=n, within_20pct=within, all_at_least_20ms=long_enough, spread_within_10pct=stable,
                native_gates=both, native_gates_and_within_20pct=both_within,
                deadline_disagreement=_disagreements(false_pass, false_timeout),
                native_gate_deadline_disagreement=_disagreements(gated_pass, gated_timeout))
