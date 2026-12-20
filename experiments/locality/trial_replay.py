"""Remeasure the same control and candidate on all registered CPU studies."""
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import os

from . import (affine, ancestors, bilinear, border, brackets, bundles, canvas, cargoes, choices, closure, common, connectivity,
               colors, default_model as model, districts, hullarea, runlength,
               device_metrics as metrics, digits, divisor, echo, edits, epochs, fraction_pairs, frontier, guard_walk,
               inverses, islands, junctions, lanes, lead, ledger, lookup, merges, midrank, mirrors, neighbors, newton, opcodes, orbit,
               packs, paircounts, paths, pitch, plots, prefilled, prefixes, primes, products, pursuit,
               radius, radix, range_min, ranking, reach, readcalls,
               records, relay, revision, rolling, routecost,
               scan, screens, sensors, skyline, spans, streak, substrings, tails, tallies, thresholds, tickets, tiles,
               transpose, unroll, visitset, walk_measure as trial, windowmax, writecalls)
from collect import require

STUDIES = dict(walk=guard_walk.EXPANDED, orbit=orbit.STUDY, relay=relay.STUDY, unroll=unroll.STUDY,
               scan=scan.STUDY, lookup=lookup.STUDY, streak=streak.STUDY, products=products.STUDY,
               lead=lead.STUDY, pitch=pitch.STUDY, frontier=frontier.STUDY)
TRANSFER = dict(border=border.STUDY, digits=digits.STUDY, ranking=ranking.STUDY,
                islands=islands.STUDY, range_min=range_min.STUDY)
EXTENSION = dict(echo=echo.STUDY, bundles=bundles.STUDY, closure=closure.STUDY)
HOLDOUT = dict(skyline=skyline.STUDY, divisor=divisor.STUDY, tiles=tiles.STUDY,
               radius=radius.STUDY, reach=reach.STUDY)
ARITHMETIC = dict(fractions=fraction_pairs.STUDY, newton=newton.STUDY)
SEQUENCES = dict(cargoes=cargoes.STUDY, sensors=sensors.STUDY)
SUSTAINED = dict(paths=paths.STUDY, primes=primes.STUDY, rolling=rolling.STUDY)
COMPLEXITY = dict(common=common.STUDY, connectivity=connectivity.STUDY)
THRESHOLDS = dict(thresholds=thresholds.STUDY)
AFFINE = dict(affine=affine.STUDY)
ACCESS = dict(transpose=transpose.STUDY, paircounts=paircounts.STUDY, readcalls=readcalls.STUDY)
TRANSFERS = dict(writecalls=writecalls.STUDY, visitset=visitset.STUDY, prefilled=prefilled.STUDY)
ARRAYS = dict(epochs=epochs.STUDY, radix=radix.STUDY)
RECORDS = dict(records=records.STUDY)
SCANS = dict(screens=screens.STUDY, tickets=tickets.STUDY)
STRUCTURES = dict(merges=merges.STUDY, plots=plots.STUDY)
ARRANGEMENTS = dict(brackets=brackets.STUDY, lanes=lanes.STUDY)
DENSITY = dict(colors=colors.STUDY, spans=spans.STUDY)
UNSEEN = dict(midrank=midrank.STUDY, routecost=routecost.STUDY, windowmax=windowmax.STUDY)
PROSPECTIVE = dict(districts=districts.STUDY, hullarea=hullarea.STUDY, runlength=runlength.STUDY)
GRIDS = dict(canvas=canvas.STUDY, packs=packs.STUDY)
CHALLENGES = dict(inverses=inverses.STUDY, mirrors=mirrors.STUDY, opcodes=opcodes.STUDY, prefixes=prefixes.STUDY)
WORKLOADS = dict(choices=choices.STUDY, bilinear=bilinear.STUDY)
SEARCHES = dict(junctions=junctions.STUDY, substrings=substrings.STUDY)
STRINGS = dict(edits=edits.STUDY, tails=tails.STUDY)
LINEAGE = dict(ancestors=ancestors.STUDY)
QUERIES = dict(ledger=ledger.STUDY, tallies=tallies.STUDY)
ROUTES = dict(pursuit=pursuit.STUDY, neighbors=neighbors.STUDY)
ARCHIVES = {
    trial.ADAPTIVE: ("trial-adaptive.json.gz", "26df5f8c7fc25ca7e1f4d25553ce4e96b2608f626c71555d10595721d09247ce"),
    trial.UNIFIED: ("trial-unified.json.gz", "fd9ecbbac1c8a888f4b5e40694dffbde2e2e2bfd9029c385afdaa26d1c045d9a"),
    trial.BALANCED: ("trial-balanced.json.gz", "84ccefb8023691c86fb1b52b084e442e854a476f1b4bfcf8db487260b379535c"),
}
CANDIDATE = trial.BALANCED


def paired(study, candidate):
    """Preserve every original case, position and repetition of the metered passes."""
    def schedule(cpu):
        return [(case, arm) for case, arm in study.schedule(cpu) if arm != "native"]

    require(candidate != trial.CONTROL, "control compared with itself")
    return replace(study, clients=dict(base=trial.CONTROL, plus=candidate), schedule=schedule)


def capture(cpu, driver, clients, candidate):
    """Use the same build, runtime and output checks as a fresh study."""
    require(cpu in trial.CPUS, "unknown CPU")
    initial = os.sched_getaffinity(0)
    result = {}
    try:
        os.sched_setaffinity(0, {cpu})
        with TemporaryDirectory() as tmp:
            for name, study in STUDIES.items():
                path = Path(tmp) / name
                paired(study, candidate).capture(cpu, driver, clients, path)
                result[name] = dict(reference=study.digest, metered=revision.read(path))
    finally:
        os.sched_setaffinity(0, initial)
    return result


def join(study, fresh, previous, candidate):
    """Keep the native runs in their original frame. Never import an old estimate."""
    require(model.fingerprint(previous) == study.digest, "different native archive")
    measured = paired(study, candidate)
    plan, frozen = study.plan(), model.read_model()
    groups = []
    for new, old, cpu in zip(fresh, previous, trial.CPUS, strict=True):
        require(set(new) == {"reference", "metered"} and new["reference"] == study.digest,
                "wrong reference for replay")
        trial_data = new["metered"]
        reference = study.checked(old, cpu, plan, frozen)
        current = measured.checked(trial_data, cpu, plan, frozen)
        require(set(reference) == set(current) == set(study.labels()), "different cases")
        for field in ("kernel", "machine"):
            require(trial_data["meta"][field] == old["meta"][field] == previous[0]["meta"][field],
                    "different CPU host")
        for label, times in current.items():
            require(not times["native"] and len(times["base"]) == len(times["plus"]) == 2,
                    "unexpected client repetitions")
            times["native"] = reference[label]["native"]
        groups.append(current)
    result = measured.score_groups(groups, sum(len(r["metered"]["rows"]) for r in fresh))
    result["native_reused"] = sum(len(q["native"]) for g in groups for q in g.values())
    return result


# Keep disjoint primary groups. For example, "shuffled" is a subset of
# "full" and "ordinary" is a subset of the unroll method comparisons.
AXES = {
    "walk": ("checked_vs_unchecked", "layouts"),
    "orbit": ("methods", "walk", "lift", "steps"),
    "relay": ("methods", "layouts", "steps"),
    "unroll": ("methods", "layouts", "phases"),
    "scan": ("methods", "periods", "mixed", "rates"),
    "lookup": ("methods", "full", "hot", "reuse"),
    "streak": ("methods", "periods", "sorted", "direction"),
    "products": ("methods", "forms", "multiply", "selection", "densities"),
    "lead": ("methods", "periods", "mixed", "rates"),
    "pitch": ("methods", "strides"),
    "frontier": ("methods", "layouts", "weights", "densities"),
    "border": ("methods", "breaks", "spacing", "shuffles", "sizes", "lengths"),
    "digits": ("methods", "orders", "widths", "sizes"),
    "ranking": ("methods", "orders", "domains", "sizes"),
    "islands": ("methods", "layouts", "sizes"),
    "range_min": ("methods", "orders", "lengths", "sizes"),
    "echo": ("methods", "layouts", "lengths", "sizes"),
    "bundles": ("methods", "orders", "domains", "sizes"),
    "closure": ("methods", "layouts", "sizes"),
    "skyline": ("methods", "layouts", "sizes"),
    "divisor": ("methods", "layouts", "sizes"),
    "tiles": ("methods", "layouts", "lengths", "sizes"),
    "radius": ("methods", "layouts", "radii", "sizes"),
    "reach": ("methods", "layouts", "sizes"),
    "fractions": ("methods", "layouts", "gaps", "sizes"),
    "newton": ("methods", "policies", "supplies", "sizes"),
    "cargoes": ("methods", "layouts", "overlaps", "sizes"),
    "sensors": ("methods", "channels", "windows", "sizes"),
    "paths": ("methods", "sizes"),
    "primes": ("methods", "sizes"),
    "rolling": ("methods", "sizes"),
    "common": ("methods", "sizes"),
    "connectivity": ("methods", "sizes"),
    "thresholds": ("methods", "queries", "sizes"),
    "affine": ("methods", "sizes"),
    "transpose": ("methods", "strides", "sizes"),
    "paircounts": ("methods", "ranges", "sizes"),
    "readcalls": ("methods", "sizes"),
    "writecalls": ("methods", "sizes"),
    "visitset": ("methods", "ranges", "sizes"),
    "prefilled": ("methods", "sizes"),
    "epochs": ("methods", "sizes"),
    "radix": ("methods", "sizes"),
    "records": ("methods", "orders", "sizes"),
    "screens": ("methods", "orders", "sizes"),
    "tickets": ("methods", "orders", "sizes"),
    "merges": ("methods", "orders", "sizes"),
    "plots": ("methods", "orders", "sizes"),
    "canvas": ("methods", "orders", "sizes"),
    "packs": ("methods", "orders", "sizes"),
    "inverses": ("methods", "orders", "sizes"),
    "mirrors": ("methods", "orders", "sizes"),
    "opcodes": ("methods", "orders", "sizes"),
    "prefixes": ("methods", "orders", "sizes"),
    "brackets": ("methods", "orders", "sizes"),
    "lanes": ("methods", "orders", "sizes"),
    "colors": ("methods", "orders", "sizes"),
    "spans": ("methods", "orders", "sizes"),
    "midrank": ("methods", "orders", "sizes"),
    "routecost": ("methods", "orders", "sizes"),
    "windowmax": ("methods", "orders", "sizes"),
    "districts": ("methods", "orders", "sizes"),
    "hullarea": ("methods", "orders", "sizes"),
    "runlength": ("methods", "orders", "sizes"),
    "choices": ("methods", "orders", "sizes"),
    "bilinear": ("methods", "orders", "sizes"),
    "junctions": ("methods", "orders", "sizes"),
    "substrings": ("methods", "orders", "sizes"),
    "edits": ("methods", "orders", "sizes"),
    "tails": ("methods", "orders", "sizes"),
    "ancestors": ("methods", "orders", "sizes"),
    "ledger": ("methods", "orders", "sizes"),
    "tallies": ("methods", "mixes", "sizes"),
    "pursuit": ("methods", "orders", "sizes"),
    "neighbors": ("methods", "orders", "sizes"),
}


def held_pair(pair, index):
    """Move one native round to the front without reordering metered passes."""
    result = []
    for row in pair:
        refs = row["references"]
        require(type(index) is int and 0 <= index < len(refs) and len(refs) >= 2, "missing native round")
        result.append(dict(row, references=[refs[index], *refs[:index], *refs[index + 1:]]))
    return result


def absolute_errors(pair):
    """Give a single CPU and a single estimate the same held-out target."""
    errors = dict(cpu=[], durante=[])
    for row in pair:
        samples = row["references"]
        target = model.native.twice_median(samples[1:])
        for key, value in (("cpu", samples[0]), ("durante", row["estimates"][0])):
            errors[key].append(metrics.factor(Fraction(2 * value, target), 1))
    return {key: max(values) for key, values in errors.items()}


def contrasts(panels, arm, *, hold=0):
    """Keep alternative builds separate from methods and input changes."""
    for name, panel in panels.items():
        results = panel["arms"][arm]
        timings = results["timings"]
        seen = set()
        axes = AXES[name] + (("builds",) if "builds" in results else ())
        for i, axis in enumerate(axes):
            for a, b in results[axis]["pairs"]:
                pair = frozenset((a, b))
                require(len(pair) == 2 and pair not in seen, "overlapping trial comparisons")
                seen.add(pair)
                left, right = (held_pair(timings[k], hold) for k in (a, b))
                require(all(row["spec"]["problem"] == name for row in left + right),
                        "unexpected trial name")
                group = "builds" if axis == "builds" else "methods" if i == 0 else "changes"
                yield name, axis, group, metrics.contrast(left, right)


def summary(panels, arm, *, hold=0):
    """Case-weighted diagnostic scores. Many pairs share binaries or inputs."""
    cases, repeats, groups = [], [], {}
    held = dict(cpu=[], durante=[])
    for p in panels.values():
        for pair in p["arms"][arm]["timings"].values():
            for key, error in absolute_errors(held_pair(pair, hold)).items():
                held[key].append(error)
            cases.append(max(metrics.factor(Fraction(2 * t["estimates"][0],
                                                     model.native.twice_median(t["references"])), 1)
                             for t in pair))
            repeats.extend(metrics.factor(Fraction(*t["estimates"]), 1) for t in pair)
    for _, _, group, row in contrasts(panels, arm, hold=hold):
        groups.setdefault(group, []).append(row)
    return dict(absolute=metrics.spread(cases), repeat=metrics.spread(repeats),
                held_absolute={key: metrics.spread(values) for key, values in held.items()},
                cpu_ns=sum(p["arms"][arm]["cpu_ns"] for p in panels.values()),
                **{key: metrics.first_runs(values, choices=True) for key, values in groups.items()})


def score(data, candidate):
    require(isinstance(data, list) and len(data) == len(trial.CPUS)
            and all(isinstance(run, dict) and run.keys() == STUDIES.keys() for run in data),
            "incomplete replay")
    panels = {}
    for name, study in STUDIES.items():
        panels[name] = join(study, [r[name] for r in data], revision.read(study.archive), candidate)
    return dict(authority="diagnostic_only", candidate=candidate, panels=panels,
                aggregate={arm: summary(panels, arm) for arm in ('base', 'plus')},
                launches=sum(p["launches"] for p in panels.values()),
                native_reused=sum(p["native_reused"] for p in panels.values()))


def registered_score(candidate=CANDIDATE):
    name, digest = ARCHIVES[candidate]
    runs = revision.read(model.HERE / name)
    require(model.fingerprint(runs) == digest, "different replay archive")
    return score(runs, candidate)


def build_pairs(study):
    """Within a method compare the other build to GCC on identical stdin."""
    labels = set(study.labels())
    pairs = []
    for case in sorted(labels):
        build, sample = case.split("/", 1)
        compiler, method = build.split("-", 1)
        if compiler != "gcc":
            match = f"gcc-{method}/{sample}"
            require(match in labels, "unpaired build")
            pairs.append((match, case))
    require(len(labels) == 2 * len(pairs) == len({case for pair in pairs for case in pair}),
            "duplicate or missing build")
    return pairs


def transfer_score(studies=None):
    """Complete programs measured after fixing the candidate.

    Keep methods, input changes and cross-build comparisons separate.
    Rotating the held round is a sensitivity check on these same cases.
    """
    panels, host = {}, set()
    if studies is None:
        studies = TRANSFER
    batches = ((TRANSFER, CANDIDATE), (EXTENSION, CANDIDATE), (HOLDOUT, trial.PHASE),
               (ARITHMETIC, trial.ARITHMETIC), (SEQUENCES, trial.FEEDBACK),
               (SUSTAINED, trial.FEEDBACK), (COMPLEXITY, trial.FEEDBACK), (THRESHOLDS, trial.FEEDBACK),
               (AFFINE, trial.ROTATION), (ACCESS, trial.ROTATION), (TRANSFERS, trial.TRAFFIC),
               (ARRAYS, trial.FOOTPRINT), (RECORDS, trial.OVERLAP), (ROUTES, trial.DEPTH),
               (QUERIES, trial.CURSORS), (LINEAGE, trial.RESIDENT),
               (STRINGS, trial.RECURRENCE),
               (SEARCHES, trial.TRAVERSAL), (WORKLOADS, trial.TRAVERSAL),
               (SCANS, trial.LAYOUT), (STRUCTURES, trial.ADDRESS), (GRIDS, trial.BRANCHES),
               (CHALLENGES, trial.BRANCHES), (ARRANGEMENTS, trial.WRITEBACK), (DENSITY, trial.WRITEBACK),
               (UNSEEN, trial.DISPATCH), (PROSPECTIVE, trial.DISPATCH))
    candidate = next((client for group, client in batches if group is studies), None)
    require(candidate is not None, "unregistered trial group")
    names = [*STUDIES, *(name for group, _ in batches for name in group)]
    require(len(names) == len(set(names)), "reused study")
    for name, study in studies.items():
        require(study.isolated_timer == (studies is not TRANSFER), "different reference protocol")
        require(study.clients == dict(base=trial.CONTROL, plus=candidate), "different transfer client")
        data = revision.read(study.archive)
        require(model.fingerprint(data) == study.digest, "different transfer archive")
        panels[name] = study.score(data)
        host.update((r["meta"]["kernel"], r["meta"]["machine"]) for r in data)
        for arm in panels[name]["arms"].values():
            require(all(len(row["references"]) == 8 for pair in arm["timings"].values() for row in pair),
                    "unexpected native round count")
            arm["builds"] = trial.contrasts(arm["timings"], build_pairs(study), choices=True)
    require(len(host) == 1, "different transfer hosts")
    by_round = [{arm: summary(panels, arm, hold=i) for arm in ("base", "plus")} for i in range(8)]
    return dict(authority="diagnostic_only", candidate=candidate, panels=panels,
                aggregate=by_round[0], alternative_rounds=by_round[1:],
                launches=sum(p["launches"] for p in panels.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--capture", type=Path, help="write both metered passes for the development inputs")
    for flag, group, description in (
        ("--transfer", TRANSFER, "score five separate transfer studies"),
        ("--extension", EXTENSION, "score three panels using the child timer"),
        ("--holdout", HOLDOUT, "score five new problems on the memory client"),
        ("--arithmetic", ARITHMETIC, "score two new problems on the arithmetic client"),
        ("--sequences", SEQUENCES, "score two independent stream problems"),
        ("--sustained", SUSTAINED, "score three problems with longer running times"),
        ("--complexity", COMPLEXITY, "score two more problems with C++ and Rust solutions"),
        ("--thresholds", THRESHOLDS, "scan or preprocess an increasing number of rank queries"),
        ("--transfers", TRANSFERS, "compare output batching, visited sets and table initialization"),
        ("--structures", STRUCTURES, "compare merge queues and rectangle scans"),
        ("--arrangements", ARRANGEMENTS, "compare parenthesis counting and travel through gates"),
        ("--density", DENSITY, "compare dense and spaced color codes and interval endpoints"),
        ("--unseen", UNSEEN, "compare order statistics, shortest paths and sliding windows"),
        ("--prospective", PROSPECTIVE, "compare directed components, hull area and run-length encoding"),
        ("--grids", GRIDS, "compare rectangle updates and knapsack solvers"),
        ("--challenges", CHALLENGES, "compare inverse, palindrome, interpreter and trie solvers"),
        ("--scans", SCANS, "compare image filters and ticket queries"),
        ("--workloads", WORKLOADS, "compare subset counters and matrix multiplication"),
        ("--searches", SEARCHES, "compare spanning tree and substring search algorithms"),
        ("--strings", STRINGS, "compare edit distance and increasing subsequence algorithms"),
        ("--lineage", LINEAGE, "compare direct and lifted ancestor queries"),
        ("--queries", QUERIES, "compare shared account histories and dynamic prefix sums"),
        ("--routes", ROUTES, "compare independent circuits and ordered departure queries"),
        ("--records", RECORDS, "compare streaks using cached and direct comparisons"),
        ("--arrays", ARRAYS, "compare daily clearing and integer sorting"),
        ("--access", ACCESS, "transpose, equal keys and read sizes"),
        ("--affine", AFFINE, "compare direct and composed affine updates at longer durations"),
    ):
        action.add_argument(flag, dest="studies", action="store_const", const=group, help=description)
    for option in ("base", "plus", "drrun"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.capture.exists() or not all((args.base, args.plus, args.drrun)):
            parser.error("supply a fresh output path, both clients and drrun")
        clients = dict(base=args.base.resolve(), plus=args.plus.resolve())
        data = [capture(cpu, args.drrun.resolve(), clients, CANDIDATE) for cpu in trial.CPUS]
        result = score(data, CANDIDATE)
        revision.write(args.capture, data)
    elif args.studies is not None:
        result = transfer_score(args.studies)
    else:
        result = registered_score()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
