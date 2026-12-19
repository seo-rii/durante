"""Replay additional Milan inputs through the packaged worker.

Preserve the standalone wait4 and Aonohako wait_rusage boundaries,
the order of the registrations and the separate native boots.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path

from . import default_model as model, milan_transfer, order_holdout, peer, radix_holdout, relaxation_holdout
from . import capacity_holdout, layout_holdout, clock_holdout, revision, transfer, worker_inputs, worker_replay
from . import inventory_holdout, reference_screen, shape_holdout, size_holdout, width_holdout
from collect import require


ARCHIVE = model.HERE / "transfer-replay.json.gz"
FIRST = (order_holdout, relaxation_holdout, radix_holdout, milan_transfer)
FIRST_ARCHIVE = ARCHIVE.with_name("before-" + ARCHIVE.name)
FIRST_DIGEST = "e3d8c2c3ff646ca451fc86ab58fb4b1332521047a02fe0886abc2e13f9543bb7"
FIRST_REQUESTS = "b38e0acda6e2e2990380689158a4d8f286dc8dec2f0546d888e032be8a3cb057"
SECOND = (capacity_holdout, layout_holdout, clock_holdout)
SECOND_ARCHIVE = ARCHIVE.with_name("second-" + ARCHIVE.name)
SECOND_DIGEST = "27685568e48d92d96b88e6f96d3761b91a4e7809180f44acee996352f387c008"
SECOND_REQUESTS = "9ecbcfed218a64add14ba1aff2f351832ae6e159105a16367e6d2db18001110e"
THIRD = (shape_holdout, inventory_holdout, size_holdout, width_holdout)
THIRD_ARCHIVE = ARCHIVE.with_name("third-" + ARCHIVE.name)
THIRD_DIGEST = "dc7f552585ab20b91352c77ed4ca4c19f394f9f757313f6db8d1a3e8dac9837a"
PANELS = (*FIRST, *SECOND, *THIRD)
COUNT = 239
REQUESTS = "e274e366d940c4846a6c112f36c7ea96973c17184659bdb3afbdd94f1532a43d"


def check_cohort(groups, count):
    pairs = set()
    for rows in groups:
        for row in rows:
            pair = row["binary_sha256"], row["input_sha256"]
            require(pair not in pairs, "repeated transfer pair")
            pairs.add(pair)
    require(len(pairs) == count and pairs.isdisjoint(order_holdout.prior_pairs()),
            "different transfer cohort")


def references(sources):
    """Prepare all requests from native registrations before measuring new inputs."""
    contents = []
    for panel in PANELS:
        if panel.__name__.split(".")[-1] in transfer.AONOHAKO_PANELS:
            rows = panel.references(sources)
        else:
            rows = panel.references()
        transfer.check_reference(panel, rows)
        contents.append((panel, rows))
    check_cohort((rows for _, rows in contents), COUNT)
    return contents


def registered(*, panels=PANELS):
    previous = panels != PANELS
    contents = []
    for panel in panels:
        data = transfer.prior_capture(panel) if previous else revision.read(panel.ARCHIVE)
        rows = transfer.validated_rows(panel, data, previous=previous)
        contents.append((panel, data["reference"], rows))
    check_cohort((rows for _, _, rows in contents), {FIRST: 17, SECOND: 35, THIRD: 187, PANELS: COUNT}[panels])
    return contents


def packets(args):
    for panel, rows in references(args.sources):
        if panel not in (radix_holdout, milan_transfer):
            items = panel.inputs(rows, args, with_oracle=True)
        else:
            # The wrong radix solver must still be checked against the
            # correct answer when running through the HTTP worker.
            items = ((r, elf, stdin, r["oracle"].encode()) for r, elf, stdin in panel.inputs(rows, args))
        yield from worker_inputs._checked(rows, items)


def check_samples(samples):
    require(model.fingerprint(samples) == milan_transfer.RADIX_SHA256, "different third Milan boot")
    return samples


def hypothetical_limits(rows, estimates, margin_pct):
    """Choose whole-ms limits on boot one and check them unchanged on boot two.

    Every reading must exceed the tight limit and meet the loose limit on
    each boot. Only completed CPU times enter these hypothetical decisions.
    """
    first = stable = missed = early = 0
    for row, estimate in zip(rows, estimates, strict=True):
        # Apply the first-boot gate per row so that skipped limits cannot
        # shift an estimate onto a different input's second-boot readings.
        limits = next(model.stable_deadlines([row], [estimate], margin_pct=margin_pct), None)
        if limits is None:
            continue
        ns, tight_ms, loose_ms = limits
        if loose_ms > reference_screen.MAX_TIME_MS:
            continue
        first += 1
        tight, loose = tight_ms * reference_screen.MS, loose_ms * reference_screen.MS
        repeat = row["peer_samples_ns"]
        if min(repeat) <= tight or max(repeat) > loose:
            continue
        stable += 1
        missed += ns <= tight
        early += ns > loose
    return dict(first_stable_inputs=first, stable_inputs=stable, false_pass=missed,
                false_timeout=early, both_correct=stable - missed - early)


def shared_limit(rows, estimates):
    """Choose one hypothetical deadline on boot one and keep it on boot two."""
    pairs = tuple(zip(rows, estimates, strict=True))
    events = Counter()
    for row, ns in pairs:
        first = row["gce_samples_ns"]
        for limits in (reference_screen.whole_ms_limits(ns, min(first)),
                       reference_screen.whole_ms_limits(max(first), ns)):
            if limits:
                events[limits.start] += 1
                events[limits.stop] -= 1

    # Between event points the set of errors is constant. Include ties
    # with the faster reading and prefer the smallest maximizing limit.
    active = peak = 0
    selected = None
    for ms in sorted(events):
        active += events[ms]
        if active > peak:
            peak, selected = active, ms
    if selected is None:
        return None

    limit = selected * reference_screen.MS
    result = dict(limit_ms=selected)
    for key, boots in (("first", ("gce_samples_ns",)), ("repeat", ("peer_samples_ns",)),
                       ("both", ("gce_samples_ns", "peer_samples_ns"))):
        unanimous = []
        for row, ns in pairs:
            votes = {x > limit for boot in boots for x in row[boot]}
            if len(votes) == 1:
                unanimous.append((ns, selected, votes.pop()))
        result[key] = model.verdict_errors([(actual, ns > limit) for ns, _, actual in unanimous])
        if key == "both":
            result["distance_to_limit_pct"] = model.deadline_distances(unanimous)
    return result


def within_both(ns, targets, pct):
    return all(100 * abs(2 * ns - t) <= pct * t for t in targets)


def transitions(initial, current):
    """Count changed worker outcomes and how widely those changes are spread."""
    changes = {pct: [] for pct in (10, 20, 30)}
    for (old, _, before), (row, _, after) in zip(initial, current, strict=True):
        require(model.exact_object(old, row), "different paired transfer references")
        targets = tuple(model.native.twice_median(row[key]) for key in ("gce_samples_ns", "peer_samples_ns"))
        for pct, group in changes.items():
            passed = within_both(after, targets, pct)
            if passed != within_both(before, targets, pct):
                group.append((passed, row["binary_sha256"], row["input_sha256"]))
    result = {}
    for pct, group in changes.items():
        gained = sum(hit for hit, _, _ in group)
        result[str(pct)] = dict(gained=gained, lost=len(group) - gained,
                                binaries=len({b for _, b, _ in group}), inputs=len({i for _, _, i in group}))
    return result


def both_boots(rows, estimates):
    """Count each input once even if many limits distinguish it from the estimate."""
    both, incompatible = Counter(), Counter()
    by_input = defaultdict(list)
    missed = early = within_gap = 0
    for row, ns in zip(rows, estimates, strict=True):
        readings = row["gce_samples_ns"], row["peer_samples_ns"]
        targets = tuple(map(model.native.twice_median, readings))
        within = {}
        for pct in (10, 20, 30):
            within[pct] = within_both(ns, targets, pct)
            both[pct] += within[pct]
            # Even an oracle must choose one whole number of nanoseconds.
            lo = (max(targets) * (100 - pct) + 199) // 200
            hi = min(targets) * (100 + pct) // 200
            incompatible[pct] += lo > hi
        by_input[row["input_sha256"]].append(within[30])
        # One legal limit must disagree with every sample across both boots.
        false_pass = reference_screen.whole_ms_gap(ns, min(map(min, readings)))
        false_timeout = reference_screen.whole_ms_gap(max(map(max, readings)), ns)
        missed += false_pass
        early += false_timeout
        within_gap += (false_pass or false_timeout) and within[30]
    # Give each distinct stdin equal weight even when one is tested
    # against many more executables. Do not average native times
    # across binaries or boots. Round only the displayed percentage.
    shares = [Fraction(sum(hits), len(hits)) for hits in by_input.values()]
    count = len(shares)
    coverage = dict(n=count, all_executables=shares.count(1), mixed=sum(0 < s < 1 for s in shares),
                    none=shares.count(0), equal_input_pct=round(float(100 * sum(shares) / count), 2))
    return dict(both_within_10pct=both[10], both_within_20pct=both[20], both_within_30pct=both[30],
                within_30pct_by_input=coverage,
                no_common_estimate={str(k): v for k, v in incompatible.items()},
                hypothetical_integer_ms_gaps=dict(n=missed + early, false_pass=missed, false_timeout=early,
                                                  both_within_30pct=within_gap),
                hypothetical_10pct_limits=hypothetical_limits(rows, estimates, 10),
                hypothetical_20pct_limits=hypothetical_limits(rows, estimates, 20))


def paired_scores(pairs):
    """Compare one prediction per ELF/input pair with both boots and their common limits."""
    rows, direct, worker = zip(*pairs, strict=True)
    repeat = [dict(r, gce_samples_ns=r["peer_samples_ns"]) for r in rows]
    result = dict(binaries=len({r["binary_sha256"] for r in rows}),
                  inputs=len({r["input_sha256"] for r in rows}))
    for route, estimates in (("direct", direct), ("worker", worker)):
        result[route] = dict(first=peer.compare(rows, estimates), repeat=peer.compare(repeat, estimates),
                             hypothetical_shared_limit=shared_limit(rows, estimates), **both_boots(rows, estimates))
    return result


def new_inputs(pairs):
    """Keep the original 35-input split when adding further registrations."""
    known = {binary for binary, _ in capacity_holdout.prior_pairs()}
    result = {"all": paired_scores(pairs)}
    for key, seen in (("known_binaries", True), ("new_binaries", False)):
        result[key] = paired_scores([pair for pair in pairs if (pair[0]["binary_sha256"] in known) == seen])
    return result


def launch_boundary(spec):
    panel = spec["panel"]
    if panel in {*shape_holdout.PANELS, *inventory_holdout.PANELS, size_holdout.SIZE}:
        return "wait4 with setarch"
    if panel in {*size_holdout.CAPACITY, *width_holdout.PANELS}:
        return "wait4 direct exec"
    return None


def additional_inputs(pairs):
    """One vote per distinct ELF and input, irrespective of the repetition count."""
    # Eight pairs are marked as calibration or training in their own
    # source studies. This split makes no claim about uses in other fits.
    anchors = {"training", "calibration"}
    held = [t for t in pairs if t[0].get("original_split") not in anchors]
    # Different executables can consume byte-identical stdin. Report
    # the stricter split even when only one solver marked that input.
    anchor_inputs = {row["input_sha256"] for row, _, _ in pairs if row.get("original_split") in anchors}
    unseen = [t for t in held if t[0]["input_sha256"] not in anchor_inputs]
    result = {"all": paired_scores(pairs), "without_source_anchors": paired_scores(held),
              "without_source_anchor_inputs": paired_scores(unseen)}
    # The native wait4 interval starts before exec. In the clock
    # collections the measured child runs setarch and then the ELF.
    # The capacity guests set ASLR policy on the parent instead. Never
    # use this grouping to select a price or adjust a measurement.
    for key in ("wait4 with setarch", "wait4 direct exec"):
        subset = [t for t in pairs if launch_boundary(t[0]) == key]
        if subset:
            result[key] = paired_scores(subset)
    # Report the duration breakdown on the first boot. Keep membership
    # fixed when scoring the other boot and the two measurement paths.
    duration = defaultdict(list)
    for values in pairs:
        target = model.native.twice_median(values[0]["gce_samples_ns"])
        key = ("first below 10 ms" if target < 20 * reference_screen.MS else
               "first 10 to <20 ms" if target < 40 * reference_screen.MS else "first >=20 ms")
        duration[key].append(values)
    for key in ("first below 10 ms", "first 10 to <20 ms", "first >=20 ms"):
        if key in duration:
            result[key] = paired_scores(duration[key])
    for field, prefix in (("panel", ""), ("problem", "problem ")):
        for name in dict.fromkeys(t[0][field] for t in pairs):
            result[prefix + name] = paired_scores([t for t in pairs if t[0][field] == name])
    return result


def score(data, *, panels=PANELS):
    return _evaluate(data, panels)[0]


def compare_additional(initial, current):
    previous, first = _evaluate(initial, THIRD)
    latest, again = _evaluate(current, PANELS)
    return dict(third_transfer_worker=previous, transfer_worker=latest,
                transfer_transitions=transitions(first, again))


def _evaluate(data, panels):
    # Score the first exposure of each cohort with its own client.
    # Each later archive began by replaying all earlier requests.
    previous = panels != PANELS
    require(set(data) == {"meta", "rows", "radix_samples"}, "different transfer archive")
    if previous:
        # The public estimator admits current installations only. These
        # receipts passed its full validation with the preceding client.
        # Permit exactly the original payload on this offline path.
        digest, requests, client, offset = {
            FIRST: (FIRST_DIGEST, FIRST_REQUESTS, transfer.BEFORE_ALIGNMENT_CLIENT, 0),
            SECOND: (SECOND_DIGEST, SECOND_REQUESTS, transfer.BEFORE_COMPARISONS_CLIENT, 17),
            THIRD: (THIRD_DIGEST, REQUESTS, transfer.BEFORE_RECURRENCES_CLIENT, 52),
        }[panels]
        require(model.fingerprint(data) == digest, "changed original transfer receipts")
    else:
        requests, offset = REQUESTS, 0
        worker_replay.check_header(dict(meta=data["meta"], rows=data["rows"]), count=COUNT, requests=requests)
    extra = check_samples(data["radix_samples"])
    frozen = model.read_model()
    results = {}
    scored = data["rows"][offset:]
    replies = iter(scored)
    streams = set()
    fresh, additional = [], []
    for panel, rows, direct in registered(panels=panels):
        checked = []
        for spec in rows:
            reply = next(replies)
            if previous:
                report = reply["result"]["work_measurement"]
                require(report["installation"]["client_sha256"] == client,
                        "different historical transfer client")
                _, cpu, _ = worker_replay.observations.cpu_sample(reply["result"])
                checked.append(worker_replay.measured_work(spec, report, cpu, reply["result"]["wall_time_ms"]))
            else:
                checked.append(worker_replay.checked_work(spec, reply, frozen))
                # This panel has one request per distinct ELF/input pair.
                # Equal answers or counters are fine. An identical full
                # response, including timing, cannot establish two runs.
                stream = reply["sse_sha256"]
                require(stream not in streams, "reused transfer response")
                streams.add(stream)
        a, b = [[model.estimate_ns(model.features(row), frozen) for row in group] for group in (direct, checked)]
        if panel in SECOND:
            fresh.extend(zip(rows, a, b, strict=True))
        elif panel in THIRD:
            additional.extend(zip(rows, a, b, strict=True))
        changes = [abs(y / x - 1) for x, y in zip(a, b, strict=True)]
        metrics = dict(direct=peer.compare(direct, a), worker=peer.compare(checked, b),
                       max_change_pct=round(100 * max(changes), 5),
                       worker_comparisons=panel.comparisons(checked, b))
        if panel is radix_holdout:
            # Two existing pairs, seven additional readings each. Neither
            # this boot nor its ample deadline supplies a new CPU decision.
            third = [dict(row, gce_samples_ns=times) for row, times in zip(checked, extra, strict=True)]
            metrics["third_boot"] = dict(direct=peer.compare(third, a), worker=peer.compare(third, b))
        results[panel.ARCHIVE.name.split(".")[0]] = metrics
    require(next(replies, None) is None, "unmatched transfer receipt")
    result = dict(authority="diagnostic_only", model_sha256=model.fingerprint(frozen),
                  requests_sha256=requests, host=data["meta"], panels=results,
                  statuses=dict(Counter(r["result"]["status"] for r in scored)))
    if fresh:
        result["new_inputs"] = new_inputs(fresh)
    if additional:
        result["additional_inputs"] = additional_inputs(additional)
    return result, additional


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("prepare", "check", "pack"):
        mode.add_argument("--" + name, type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--libdir", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.prepare:
        if not args.sources:
            parser.error("supply the Aonohako checkout with --sources")
        extra = check_samples(milan_transfer.radix_samples(args.sources))
        require(worker_inputs.write_requests(args.prepare, packets(args)) == REQUESTS, "different submitted inputs")
        with Path(str(args.prepare) + ".reference").open("x") as out:
            json.dump(extra, out)
    if args.prepare or args.check:
        path = args.prepare or args.check
        check_samples(model.decode_report(Path(str(path) + ".reference").read_bytes()))
        print(worker_inputs.check_requests(path, count=COUNT, expected=REQUESTS))
        return
    if args.pack:
        if not args.reference:
            parser.error("supply the corresponding native reference")
        meta, *rows = map(model.decode_report, args.pack.read_bytes().splitlines())
        data = dict(meta=meta, rows=rows, radix_samples=model.decode_report(args.reference.read_bytes()))
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
