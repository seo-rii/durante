"""Test a single constant clock ratio on programs excluded from its calibration."""
from argparse import ArgumentParser
from collections import Counter
from fractions import Fraction
import json
from math import ceil
from statistics import median

from . import phase_replay, phase_summary, trial_limits as limits, trial_worker as worker
from collect import require


def rate(observed):
    """Equal weight per completed build and input, then equal weight per CPU."""
    factors = []
    for pair in observed.values():
        require([r["cpu"] for r in pair] == list(worker.CPUS)
                and all(r["target_x2"] > 0 and r["plus"] > 0 for r in pair), "invalid rate sample")
        factors.append(median(Fraction(r["target_x2"], 2 * r["plus"]) for r in pair))
    require(factors, "no completed calibration cases")
    return median(factors)


def rescaled(panels, factor, offset=0, *, arm="plus"):
    """Project times for the integer deadline API. Ceil preserves every comparison to an integer."""
    def rows(pair):
        return [dict(r, estimates=[ceil(factor * ns + offset) for ns in r["estimates"]]) for r in pair]

    result = {}
    for name, panel in panels.items():
        timings = {label: rows(pair) for label, pair in panel["arms"][arm]["timings"].items()}
        result[name] = dict(arms=dict(scaled=dict(timings=timings)))
    return result


def counts(report, key):
    return dict(**report["held_out"][key], separated=report["winners"]["n"],
                winners=report["winners"][key]["correct"])


def decisions(specs, cells, panels, deadlines, factor):
    """Keep all eligible cases in the vote comparison, including timed-out programs."""
    raw = limits.predictions(specs, cells, panels, "plus", deadlines=deadlines)
    scaled = limits.predictions(specs, cells, rescaled(panels, factor), "scaled", deadlines=deadlines)
    outcomes = {}
    for name, report, keys in (("worker", raw, ("cpu0", "cpu2")),
                               ("plus", raw, ("forward", "reverse")),
                               ("scaled", scaled, ("forward", "reverse"))):
        for cpu, key in zip(worker.CPUS, keys, strict=True):
            outcomes[f"{name}_cpu{cpu}"] = counts(report, key)
    return outcomes


def combine(groups):
    """Pool the cases and add the counts, preserving each batch's deadline grid."""
    cases = sum(g["cases"] for g in groups)
    observed = [pair for g in groups for pair in g["observed"]]
    clocks = ("worker", "plus", "scaled")
    totals = {}
    for group in groups:
        for name, counts in group["decisions"].items():
            totals.setdefault(name, Counter()).update(counts)
    return dict(cases=cases, completed=len(observed),
                absolute=worker.absolute(observed, clocks) if observed else {}, decisions=totals)


def score(campaign=phase_replay.WRITEBACK):
    studies, batches = phase_summary.studies(campaign)
    require(batches.get("transfer") is limits.TRANSFER, "missing transfer calibration")
    problems = set()

    def inputs(name):
        batch, study = batches[name], studies[name]
        require(study["candidate"] == campaign.candidate and study["panels"].keys() == batch.studies.keys()
                and problems.isdisjoint(batch.studies), "mixed or repeated worker study")
        problems.update(batch.studies)
        specs = limits.registered(batch)
        runs = [limits.read(cpu, batch) for cpu in worker.CPUS]
        values = worker.completed(runs, specs, max(batch.deadlines), deadlines=batch.deadlines)
        return specs, runs, worker.observations(study["panels"], values)

    training, _, calibration = inputs("transfer")
    factor = rate(calibration)
    binaries = {s["binary_sha256"] for s in training}
    groups = {}
    for name, batch in batches.items():
        if name == "transfer":
            continue
        specs, runs, observed = inputs(name)
        require(binaries.isdisjoint(s["binary_sha256"] for s in specs), "reused calibration executable")
        cells = limits.vote_cells(runs, specs, deadlines=batch.deadlines)
        outcomes = decisions(specs, cells, studies[name]["panels"], batch.deadlines, factor)
        # Keep exact rational times for timing errors, including at the 1.30 boundary.
        pairs = [[dict(r, scaled=r["plus"] * factor) for r in pair] for pair in observed.values()]
        groups[name] = dict(cases=len(specs), observed=pairs, decisions=outcomes)
    require(groups, "no independent worker studies")
    result = dict(authority="diagnostic_only", candidate=campaign.candidate,
                  calibration=dict(batch="transfer", cases=len(training), completed=len(calibration),
                                   numerator=factor.numerator, denominator=factor.denominator, factor=float(factor)),
                  held_out=combine(groups.values()), batches={k: combine([v]) for k, v in groups.items()})
    # Programs measured for the first time on this candidate are absent
    # from its replay of prior studies. Keep them apart from development data.
    result["late_batches"] = [key for key in groups if key not in campaign.groups]
    if result["late_batches"]:
        result["late"] = combine([groups[k] for k in result["late_batches"]])
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    phase_replay.select_campaign(parser)
    parser.set_defaults(campaign=phase_replay.WRITEBACK)
    print(json.dumps(score(parser.parse_args().campaign), allow_nan=False, indent=2))
