"""Test a frozen client and model on four sets of new inputs to known solvers.

The historical Milan traces have seven CPU samples per request, all from
completed executions. Integer limits here are hypothetical. No limit
decisions from these traces enter the worker verdict pool.
"""
from collections import Counter, defaultdict
from statistics import median

from . import corpus_inputs, corpus_receipts, default_model as model, envelope_holdout, peer, revision, size_transfer
from collect import require


ARCHIVE = model.HERE / "corpus-transfer.json.gz"
REFERENCE = "1a7ab10751c8f73651889e173a8c41f058215cc5de2aee554a3a81d63f8762f0"
PRIOR = "3c182b38619b4448678935f57424f81cb9988433da0dcfcf291579a868e28f67"


def prior_pairs():
    previous = envelope_holdout.prior_pairs()
    rows = revision.read(envelope_holdout.ARCHIVE)["reference"]
    require(model.fingerprint(rows) == envelope_holdout.REFERENCE, "different matched worker registration")
    previous.update((r["binary_sha256"], r["input_sha256"]) for r in rows)
    require(model.fingerprint(sorted(previous)) == PRIOR, "changed earlier solver/input pairs")
    return previous


def check_coverage(rows, previous):
    """Check each seed, language and size before looking at estimates."""
    known = {binary for binary, _ in previous}
    used = {stdin for _, stdin in previous}
    fresh = {r["input_sha256"] for r in rows}
    require(len(fresh) == len(rows) and fresh.isdisjoint(used), "reused corpus input")
    expected = Counter((panel, language, problem, size)
                       for panel in corpus_inputs.REGISTRATIONS
                       for language, problems in corpus_inputs.NATIVE.items()
                       for problem in problems for size in range(1, 6))
    require(Counter((r["panel"], r["language"], r["problem"], r["variant"]) for r in rows) == expected,
            "different corpus design")
    solvers = {tuple(r[k] for k in size_transfer.SOLVER) for r in rows}
    binaries = {r["binary_sha256"] for r in rows}
    require(len(solvers) == len(binaries) == 8 and binaries <= known, "different corpus solvers")
    require(all(len(r["gce_samples_ns"]) == 7 for r in rows), "incomplete Milan sample")


def references(sources):
    rows = []
    for panel, reg, cases in corpus_inputs.manifests(sources):
        times = corpus_receipts.samples(sources, panel, reg, cases)
        for spec in cases:
            if spec["language"] not in corpus_inputs.NATIVE:
                continue
            name = spec["case_id"]
            rows.append(dict(case=panel + "/" + name, panel=panel, problem=spec["problem"],
                             language=spec["language"], variant=spec["variant"], source_sha256=spec["source_sha256"],
                             binary_sha256=spec["artifact_digests"]["Main"], input_sha256=spec["input_sha256"],
                             expected_sha256=spec["expected_sha256"], request_sha256=spec["request_sha256"],
                             gce_samples_ns=times[name]))
    check_coverage(rows, prior_pairs())
    return rows


def inputs(rows, args):
    require(model.fingerprint(rows) == REFERENCE, "different corpus registration")
    return corpus_inputs.inputs(rows, args)


def comparisons(rows, estimates):
    # A pass on one seed can conceal a systematic bias or high sensitivity
    # to other inputs of the same registered size. Retain every group.
    counts = defaultdict(int)
    for row, estimate in zip(rows, estimates, strict=True):
        target = median(row["gce_samples_ns"])
        counts[row["binary_sha256"], row["variant"]] += 10 * abs(estimate - target) <= 3 * target

    def by(key):
        groups = defaultdict(list)
        for r, ns in zip(rows, estimates, strict=True):
            groups[r[key]].append((r, ns))
        return {label: peer.compare(*zip(*group, strict=True)) for label, group in sorted(groups.items())}

    return dict(by_panel=by("panel"), by_problem=by("problem"), by_language=by("language"),
                groups_by_seeds_within_30pct=[sum(v == n for v in counts.values()) for n in range(5)],
                scaling=size_transfer.scaling(rows, estimates),
                hypothetical_10pct_limits=model.integer_limits(rows, estimates))
