"""Reproduce the diagnostic worker clock and test transfer without refitting."""
from collections import Counter, defaultdict
from fractions import Fraction
import json

from . import (default_model as model, device_metrics as metrics, phase_replay, phase_summary,
               revision, trial_dispatch, trial_installed, trial_limits as limits, trial_pages, trial_ranking, trial_rate,
               trial_startup as startup, trial_submissions, trial_worker as worker, worker_clock)
from collect import require

MS = 1_000_000


def samples(group, runs, arm, frozen):
    """Match both raw counter reports to the checked order on both CPUs."""
    result = defaultdict(list)
    for cpu, run in zip(worker.CPUS, runs, strict=True):
        for problem in group["panels"]:
            require(run[problem]["meta"]["cpu"] == cpu, "different counter CPU")
            for row in run[problem]["rows"]:
                if row["arm"] == arm:
                    work = model.features(dict(row, arm="v15"))
                    result[problem, row["case"], cpu].append(
                        (model.estimate_ns(work, frozen), *worker_clock.contributions(work, frozen["prices"])))
    for problem, panel in group["panels"].items():
        for label, pair in panel["arms"][arm]["timings"].items():
            for cpu, row in zip(worker.CPUS, pair, strict=True):
                estimates = [s[0] for s in result[problem, label, cpu]]
                require(len(estimates) == 2 and estimates == row["estimates"], "different raw reports")
    return dict(result)


def originals(batch):
    runs = [{} for _ in worker.CPUS]
    for name, study in batch.studies.items():
        data = revision.read(study.archive)
        require(model.fingerprint(data) == study.digest, "different transfer archive")
        for run, panel in zip(runs, data, strict=True):
            run[name] = panel
    return runs


def history(frozen):
    campaign = phase_replay.WRITEBACK
    studies, batches = phase_summary.studies(campaign)
    require(batches == phase_summary.HISTORY, "incomplete calibration history")
    groups = {k: startup.load(batch, studies[k]) for k, batch in batches.items()}
    startup.disjoint(groups.values())
    captures = [phase_replay.read(cpu, campaign) for cpu in worker.CPUS]
    for k, group in groups.items():
        runs = captures if k in campaign.groups else originals(batches[k])
        group["samples"] = samples(group, runs, "plus", frozen)
    return groups


def pairs(group):
    """Incomplete pairs still have votes. Only complete comparisons can train a ratio."""
    for a, b in zip(group["specs"][::2], group["specs"][1::2], strict=True):
        require(all(a[k] == b[k] for k in ("problem", "input_sha256", "language"))
                and a["method"] != b["method"], "unpaired methods")
        left, right = ((s["problem"], s["label"]) for s in (a, b))
        if left in group["observed"] and right in group["observed"]:
            yield left, right


def fit(groups, prices):
    """Fit four common corrections to the robust rate and intercept, in milliseconds."""
    import numpy as np

    observed, x = {}, []
    launch = prices["launch"] / (model.TICKS * MS)
    for group in groups:
        for pair in pairs(group):
            for key in pair:
                require(key not in observed, "duplicate calibration case")
                observed[key] = group["observed"][key]
                first = [group["samples"][*key, cpu][0] for cpu in worker.CPUS]
                require([r[0] for r in first] == [v["plus"] for v in observed[key]], "different training meter")
                ins, pressure, branch = ((a + b) / (2 * model.TICKS * MS)
                                         for a, b in zip(first[0][1:], first[1][1:], strict=True))
                x.append((launch, ins, pressure - branch, branch))
    joint = startup.fit(observed)["joint"]
    rate, offset = float(joint.factor), float(joint.offset) / MS
    a = np.array(x) * rate
    a[:, 0] += offset
    q = np.array([sum(r["plus"] for r in pair) / (2 * MS) for pair in observed.values()]) * rate + offset
    target = np.log([sum(r["target_x2"] for r in pair) / (4 * MS) for pair in observed.values()])

    # Unit L2 penalty on the fractional changes. Bound the influence of
    # outliers in both log time and log method ratio with the same scale.
    z = np.zeros(4)
    for _ in range(16):
        predicted = q + a @ z
        require(np.all(predicted > 0), "nonpositive fitted time")
        r = np.log(predicted) - target
        jac = a / predicted[:, None]
        gap, d = r[::2] - r[1::2], jac[::2] - jac[1::2]
        weight = 1 / np.sqrt(1 + (r / .25) ** 2)
        ratio = .5 / np.sqrt(1 + (gap / .25) ** 2)
        curvature = (jac.T * weight) @ jac + (d.T * ratio) @ d + np.eye(4)
        gradient = (jac.T * weight) @ r + (d.T * ratio) @ gap + z
        step = np.linalg.solve(curvature, gradient)
        z -= step
        if np.max(np.abs(step)) < 1e-7:
            break
    adjusted = offset + z[0] * (launch * rate + offset)
    require(np.all(z > -1) and adjusted >= 0, "invalid fitted costs")
    terms = rate, adjusted, z[1] * rate, z[2] * rate, (z[3] - z[2]) * rate
    return joint, worker_clock.Clock(*(round(float(v) * MS) for v in terms))


def calibrate(groups, frozen):
    """The fitted clock is never selected by input at inference time."""
    def excluding(name):
        return fit((v for k, v in groups.items() if k != name), frozen["prices"])

    full = excluding(None)
    require(full[1] == worker_clock.WORKER, "different worker clock")
    return full, {k: excluding(k) for k in groups}


def project(group, arm, clock):
    result = {}
    for name, panel in group["panels"].items():
        timings = {}
        for label, pair in panel["arms"][arm]["timings"].items():
            timings[label] = [
                dict(row, estimates=[clock.project(*s, ticks=model.TICKS) for s in group["samples"][name, label, cpu]])
                for cpu, row in zip(worker.CPUS, pair, strict=True)]
        result[name] = dict(arms=dict(projected=dict(timings=timings)))
    return result


def clear_misses(left, right):
    """List wrong predictions on the same clear subset used by worker.comparisons."""
    def direction(key, clear=False):
        return trial_pages.direction([row[key] for row in left], [row[key] for row in right], clear=clear)

    winner = direction("target_x2", True)
    return [key for key in ("worker", "raw", "projected") if winner and direction(key) != winner]


def ranking(specs, observed):
    """Compare all four builds for an input and the sum over all inputs of one problem."""
    readings = ("worker", "raw", "projected")
    inputs, totals, censored = trial_ranking.aligned(specs, observed, sources=("target_x2", *readings))

    def best(groups):
        selected = trial_ranking.selection(groups, "target_x2", readings=readings)
        return {k: selected[k] for k in ("n", "clear", "readings")}

    return dict(inputs=best(inputs), problems=best(totals), censored=censored,
                comparisons=trial_ranking.pairs(inputs, "target_x2", readings=readings))


def largest_errors(observed):
    """Keep one worst CPU per completed case. A tie keeps CPU 0."""
    def factor(row):
        return metrics.factor(Fraction(2 * row["projected"], row["target_x2"]), 1)

    cases = [(key, max(pair, key=factor)) for key, pair in sorted(observed.items())]
    cases.sort(key=lambda item: factor(item[1]), reverse=True)
    return [dict(problem=problem, label=label, factor=float(factor(row)),
                 **{k: row[k] for k in ("cpu", "target_x2", "worker", "raw", "projected")})
            for (problem, label), row in cases[:5]]


def evaluate(folds, arm="plus"):
    totals = defaultdict(Counter)
    edges, bracketed = Counter(), defaultdict(Counter)
    submissions, meters = [], ("raw", "joint", "projected")
    registered, methods, spans, misses = [], [], [], []
    observed = {}
    for group, (joint, clock) in folds:
        specs = group["specs"]
        registered.extend(specs)
        projected = project(group, arm, clock)
        for s in specs:
            name, label = key = s["problem"], s["label"]
            pair = projected[name]["arms"]["projected"]["timings"][label]
            estimates = [n for row in pair for n in row["estimates"]]
            spans.append(Fraction(max(estimates), min(estimates)))
            if key in group["observed"]:
                observed[key] = [dict(row, raw=row[arm], joint=joint(row[arm]), projected=value)
                                 for row, value in zip(group["observed"][key], estimates[::2], strict=True)]
        for a, b in pairs(group):
            pair = observed[a], observed[b]
            methods.append(pair)
            wrong = clear_misses(*pair)
            if wrong:
                misses.append(dict(problem=a[0], left=a[1], right=b[1], wrong=wrong,
                                   times={key: [[r[key] for r in rows] for rows in pair]
                                          for key in ("target_x2", "worker", "raw", "projected")}))

        scaled = trial_rate.rescaled(group["panels"], joint.factor, joint.offset, arm=arm)
        sources = ((group["panels"], arm), (scaled, "scaled"), (projected, "projected"))
        for name, (panels, key) in zip(meters, sources, strict=True):
            report = limits.predictions(specs, group["cells"], panels, key, deadlines=group["deadlines"])
            bounds = report["boundaries"]
            if name == "raw":
                edges.update({k: n for k, n in bounds.items() if k != "held_out"})
            for cpu, direction in zip(worker.CPUS, ("forward", "reverse"), strict=True):
                totals[f"{name}_cpu{cpu}"].update(trial_rate.counts(report, direction))
                bracketed[f"{name}_cpu{cpu}"].update(bounds["held_out"][direction])
                if name == "raw":
                    totals[f"worker_cpu{cpu}"].update(trial_rate.counts(report, f"cpu{cpu}"))
                    bracketed[f"worker_cpu{cpu}"].update(bounds["held_out"][f"cpu{cpu}"])
        together = {problem: dict(arms={name: panels[problem]["arms"][key]
                                       for name, (panels, key) in zip(meters, sources, strict=True)})
                    for problem in group["panels"]}
        submissions.extend(trial_submissions.compare(specs, group["cells"], together, group["deadlines"],
                                                     observed, arms=meters))
    readings = ("worker", "raw", "joint", "projected")
    order = worker.comparisons(methods, ("worker", "raw", "projected")) if methods else {}
    rows = list(observed.values())
    return dict(cases=len(registered), completed=len(rows), decisions=totals,
                boundaries=dict(edges, held_out=bracketed),
                submissions=trial_submissions.outcomes(submissions, arms=meters),
                ranking=ranking(registered, observed), largest_errors=largest_errors(observed),
                repeat=dict(metrics.spread(spans), equal=spans.count(1),
                            within_one_percent=sum(v * 100 <= 101 for v in spans)),
                absolute=worker.absolute(rows, readings) if rows else {},
                order={k: order[k] for k in ("agreed", "agreed_125") if k in order}, clear_misses=misses,
                method_ratios={k: startup.ratios(methods, k) for k in readings} if methods else {})


def transfer(batch, candidate, frozen):
    require(all(study.clients["plus"] == candidate for study in batch.studies.values()),
            "different transfer meter")
    runs = originals(batch)
    panels = {name: study.score([cpu[name] for cpu in runs]) for name, study in batch.studies.items()}
    group = startup.measurements(batch, panels)
    group["samples"] = samples(group, runs, "plus", frozen)
    return group


def unseen_results(group, full, frozen):
    """Score the original client and Dispatch against the same later votes."""
    batch = limits.UNSEEN
    clients = dict(base=limits.trial.CONTROL, plus=trial_dispatch.CLIENTS["plus"])
    require(group["panels"].keys() == batch.studies.keys()
            and all(study.clients == clients for study in batch.studies.values()), "different unseen clients")
    control = dict(group, samples=samples(group, originals(batch), "base", frozen))
    return evaluate([(control, full)], "base"), evaluate([(group, full)])


def installed_groups(groups, measured, frozen, *, client=model.NEW_CLIENT, contributions=worker_clock.contributions):
    """Align validated ordinary receipts by request hash, preserving each CPU's acquisition order."""
    specs = [s for group in groups.values() for s in group["specs"]]
    requests = {s["packet"]: s for s in specs}
    require(len(requests) == len(specs), "duplicate installed packet")
    require(measured.keys() == set(worker.CPUS), "incomplete installed CPUs")
    runs = defaultdict(list)
    cost = 0
    for cpu, rows in measured.items():
        for row in rows:
            spec = requests.get(row["packet"])
            require(spec and model.exact_object({k: row[k] for k in spec}, spec), "different installed packet")
            features = model.features(row)
            sample = model.estimate_ns(features, frozen), *contributions(features, frozen["prices"])
            work = row["instructions"] + row["movs_bytes"] + row["stos_bytes"]
            runs[row["packet"], cpu].append((work, sample, row["cpu_ns"]))
            cost += row["cpu_ns"]
    require(len(runs) == len(specs) * len(worker.CPUS) and all(len(pair) == 2 for pair in runs.values()),
            "incomplete installed repeats")
    results = {}
    completed = native_x2 = first = both = 0
    for name, group in groups.items():
        panels = {k: dict(arms=dict(installed=dict(timings={}))) for k in group["panels"]}
        samples, observed = {}, {}
        for spec in group["specs"]:
            problem, label = key = spec["problem"], spec["label"]
            pair = []
            for i, cpu in enumerate(worker.CPUS):
                readings = runs[spec["packet"], cpu]
                samples[*key, cpu] = [s for _, s, _ in readings]
                estimates = [s[0] for s in samples[*key, cpu]]
                pair.append(dict(case=label, spec=spec, estimates=estimates, work=readings[0][0]))
                if key in group["observed"]:
                    target = group["observed"][key][i]
                    require(target["cpu"] == cpu, "different installed CPU order")
                    observed.setdefault(key, []).append(dict(target, installed=estimates[0]))
                    completed += 1
                    native_x2 += target["target_x2"]
                    first += readings[0][2]
                    both += readings[0][2] + readings[1][2]
            panels[problem]["arms"]["installed"]["timings"][label] = pair
        results[name] = dict(group, panels=panels, samples=samples, observed=observed)
    # Compare the same two later native readings with two independent
    # metered runs. A timed-out native request has no usable duration.
    acquisition = dict(completed=completed, native_total_x2_ns=native_x2, first_ns=first, both_ns=both,
                       first_over_native=2 * first / native_x2 if native_x2 else None,
                       mean_over_native=both / native_x2 if native_x2 else None)
    return results, dict(client=client, receipts=2 * len(runs), metered_cpu_ns=cost,
                         acquisition=acquisition)


def historical_receipts(groups, frozen):
    """Use only the original server and its 24 worker batches for the historical comparison."""
    seen, measured = set(), {cpu: [] for cpu in worker.CPUS}
    for group in trial_installed.GROUPS:
        for cpu in worker.CPUS:
            data = trial_installed.read(cpu, group)
            measured[cpu].extend(trial_installed.validated_work(data, cpu, seen, group))
    return installed_groups(groups, measured, frozen)


def installed_history(groups, full, omitted, frozen):
    """Reuse the Writeback folds and native votes without fitting on installed counters."""
    panels, cost = historical_receipts(groups, frozen)
    return dict(**cost, cross_validation=evaluate(((g, omitted[k]) for k, g in panels.items()), "installed"),
                fitted=evaluate(((g, full) for g in panels.values()), "installed"))


def page_policies(density, full):
    """Change only the worker receipts. All forecasts use the very same counters."""
    result, seen = {}, set()
    for mode in trial_pages.PINS:
        runs = [trial_pages.read(mode, cpu, density["specs"]) for cpu in worker.CPUS]
        trial_pages.agreed(runs, density["specs"], seen)
        group = startup.measurements(limits.DENSITY, density["panels"], receipts=runs)
        group["samples"] = density["samples"]
        result[mode] = evaluate([(group, full)])
    return result


def paired_groups():
    """Use the same checked direct observations for scoring and the offline viewer."""
    runs = [trial_dispatch.read(cpu) for cpu in worker.CPUS]
    hosts = {(r["meta"]["machine"], r["meta"]["kernel"]) for run in runs for r in run.values()}
    require(len(hosts) == 1, "different paired hosts")
    panels = {k: study.score([cpu[k] for cpu in runs]) for k, study in trial_dispatch.studies()}
    groups = {k: startup.measurements(batch, {name: panels[name] for name in batch.studies})
              for k, batch in trial_dispatch.BATCHES.items()}
    startup.disjoint(groups.values())
    return runs, groups


def paired(frozen, full, omitted):
    """Keep the same native worker votes and clocks when changing the client."""
    runs, groups = paired_groups()
    result = {}
    for arm, digest in trial_dispatch.CLIENTS.items():
        for group in groups.values():
            group["samples"] = samples(group, runs, arm, frozen)
        result[arm] = dict(candidate=digest,
                           cross_validation=evaluate(((groups[k], omitted[k]) for k in omitted), arm),
                           fitted=evaluate(((groups[k], full) for k in omitted), arm),
                           density=evaluate([(groups["density"], full)], arm))
    result["plus"]["page_policies"] = page_policies(groups["density"], full)
    return result


def score():
    frozen = model.read_model()
    groups = history(frozen)
    full, omitted = calibrate(groups, frozen)
    density = transfer(limits.DENSITY, phase_replay.WRITEBACK.candidate, frozen)
    unseen = transfer(limits.UNSEEN, trial_dispatch.CLIENTS["plus"], frozen)
    startup.disjoint([*groups.values(), density, unseen])
    control, dispatch = unseen_results(unseen, full, frozen)
    return dict(authority="diagnostic_only", calibration=phase_replay.WRITEBACK.candidate,
                clock=full[1]._asdict(), folds={k: clock._asdict() for k, (_, clock) in omitted.items()},
                cross_validation=evaluate((g, omitted[k]) for k, g in groups.items()),
                fitted=evaluate((g, full) for g in groups.values()), density=evaluate([(density, full)]),
                installed=installed_history(groups, full, omitted, frozen),
                paired=paired(frozen, full, omitted), unseen_control=control, unseen=dispatch)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
