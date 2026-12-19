"""An upper bound on the common deadline margin of any v15 linear price table.

This retrospective certificate is independent of the fitted coefficients.
Check the first fixed layout alone or one price table shared by 16
measurements of the same inputs. Only the original Milan decisions
supply labels. The displaced thresholds are exact nanoseconds.
"""
from collections import defaultdict

from . import contest, default_model as model, limit_stability, phase_stability, revision, worker_replay
from collect import require, uint


# Bind the cases, executable and input identities, all priced units and
# every distinct limit with its finish/timeout votes, including splits.
PANEL = "c2917b8ae030d850ab005779270d965209cc383b394fb5d54a9466b56c4f0828"
MARGIN_BPS = 400

# A dual linear program suggested these signed multiplicities. Round
# down (toward minus infinity) and check every inequality with integers.
# Positive rows timed out, negative rows finished. These are proof
# witnesses only. No multiplicity is used to predict a time.
WEIGHTS = {
    ("gce-v13-coin-midpoints/base5-coins/2097169/amount-first", 36): 1,
    ("gce-v13-coin-midpoints/base5-coins/2097169/amount-first", 39): -1,
}


# Index order is significant. 0..4 are two fixed layouts followed by
# three randomized layouts, 5..7 are ordinary worker replays, 8..15
# are phase_stability.COUNTS in order on the current client only.
REPLAY_PANEL = "1c5121e1b7760910787c0b63d6913af082b74c44631eef7f2256937ae9740cac"
REPLAY_MARGIN_BPS = 399
REPLAY_WEIGHTS = {
    (0, "gce-v13-paths-margin/24223/block8", 61): 493,
    (0, "gce-v13-edit-envelope/edit-envelope/2240/antidiagonal", 12): 333,
    (0, "gce-v13-edit-envelope/edit-envelope/3584/small-s16a32", 80): 5,
    (0, "gce-v13-coin-midpoints/base5-coins/2097169/amount-first", 36): 1_707_976,
    (10, "gce-v13-coin-midpoints/base5-coins/2097169/amount-first", 36): 147_118,
    (11, "gce-inversion-clock/prospective-d-bottom_up", 93): 22,
    (13, "gce-v13-coin-midpoints/base5-coins/2097169/amount-first", 36): 921_665,
    (15, "gce-inversion-clock/prospective-c-wrong", 19): -167,
    (15, "gce-v13-paths-margin/18017/block2048", 26): -967,
    (15, "gce-v13-coin-midpoints/base5-coins/2097169/amount-first", 39): -2_776_482,
}

KEYS = (*model.KEYS, *model.native.REP_LOCALITY)


def _decisions(rows):
    limit_stability.check_registrations(rows, 231, 566)
    panel, decisions = [], {}
    for row in rows:
        # Each row has a distinct ELF/input pair. Merge output oracles
        # and request IDs at each numerical limit before testing unanimity.
        votes = defaultdict(set)
        for test in row["limits"]:
            ms = uint(test["limit_ms"], "limit")
            for trial in test["trials"]:
                require(ms > 0 and trial["status"] in (contest.AC, contest.WA, contest.TLE), "invalid vote")
                votes[ms].add(trial["status"] == contest.TLE)
        terms = model.features(row)
        units = {k: model.priced_units(terms, k) for k in KEYS}
        limits = sorted((ms, sorted(v)) for ms, v in votes.items())
        panel.append((row["case"], row["binary_sha256"], row["input_sha256"], units, limits))
        for ms, outcomes in limits:
            if len(outcomes) == 1:
                decisions[row["case"], ms] = (outcomes[0], units)

    require(len(decisions) == 528, "different margin panel")
    return panel, decisions


def _prove(decisions, weights, margin_bps):
    require(weights.keys() <= decisions.keys(), "missing unanimous witness")
    balance = dict.fromkeys(KEYS, 0)
    timeout_ms = finish_ms = timeouts = 0
    for key, weight in weights.items():
        timed_out, units = decisions[key]
        require(type(weight) is int and weight and (weight > 0) == timed_out, "wrong witness weight")
        for k in KEYS:
            balance[k] += weight * units[k]
        if timed_out:
            timeouts += 1
            timeout_ms += weight * key[-1]
        else:
            finish_ms -= weight * key[-1]

    # Thus for any nonnegative prices the weighted sum of unrounded
    # timeout charges is at most the corresponding sum for finishes.
    require(all(v <= 0 for v in balance.values()), "witness does not dominate every term")
    # Raising timeout limits and lowering finish limits by a whole number
    # of basis points keeps each ms threshold integral in ns. A timeout
    # requires charge strictly above that bound, a finish at or below it,
    # even after rounding each charge up to the next ns. The inequalities
    # below force the opposite ordering of those same two sums.
    require(0 < timeout_ms < finish_ms and type(margin_bps) is int and 0 < margin_bps < 10_000
            and timeout_ms * (10_000 + margin_bps) >= finish_ms * (10_000 - margin_bps),
            "insufficient deadline margin")
    return dict(features=len(KEYS), timeout_terms=timeouts, finish_terms=len(weights) - timeouts,
                timeout_weighted_ms=timeout_ms, finish_weighted_ms=finish_ms, impossible_margin_bps=margin_bps)


def verify(rows):
    """Check the certificate on the same registered rows as the verdict pool."""
    panel, decisions = _decisions(rows)
    require(model.fingerprint(sorted(panel)) == PANEL, "different margin panel")
    return dict(n=len(decisions), **_prove(decisions, WEIGHTS, MARGIN_BPS))


def _runs():
    """Validate each capture before selecting the 231 deadline inputs."""
    first = limit_stability.validate(revision.read(limit_stability.ARCHIVE))
    later = limit_stability.validate(revision.read(limit_stability.EXTRA_ARCHIVE), additional=True)
    for a, b in zip(first, later, strict=True):
        yield a + b

    # Header checks bind all 391 requests in order. Check the worker
    # receipts and reconstruct the counters for the deadline prefix.
    specs = first[0] + later[0]
    frozen = model.read_model()
    host, seen = None, set()
    for path in (worker_replay.ARCHIVE, *worker_replay.REPEATS):
        data = revision.read(path)
        worker_replay.check_header(data)
        if host is None:
            host = data["meta"]
        require(model.exact_object(host, data["meta"]), "different worker host across repeats")
        receipts = data["rows"][:len(specs)]
        yield worker_replay.checked_receipts(specs, receipts, frozen, seen)

    phase = phase_stability.validate(revision.read(phase_stability.ARCHIVE))
    for rows in phase["current"]:
        yield rows[:len(specs)]


def verify_replays():
    """One constraint per measurement, without multiplying the number of labels."""
    labels, combined, active = None, {}, []
    for i, rows in enumerate(_runs()):
        panel, decisions = _decisions(rows)
        # Hold all unsplit and split votes and executable/input identities
        # fixed across runs. Only the measured units are allowed to vary.
        current = [(case, binary, stdin, votes) for case, binary, stdin, _, votes in panel]
        if i == 0:
            require(model.fingerprint(sorted(panel)) == PANEL, "different margin panel")
            labels = current
        require(current == labels, "different replay labels")
        for (case, ms), (timeout, units) in decisions.items():
            combined[i, case, ms] = timeout, units
            active.append((i, case, ms, 1 if timeout else -1, tuple(units.values())))
    require(len(combined) == 16 * 528 and model.fingerprint(active) == REPLAY_PANEL, "different replay panel")
    return dict(n=528, runs=16, inequalities=len(combined),
                **_prove(combined, REPLAY_WEIGHTS, REPLAY_MARGIN_BPS))
