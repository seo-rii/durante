"""Render the offline Korean viewer for the paired update experiments."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from . import (default_model as model, row_view, trial_candidate as candidate, trial_operands,
               trial_submissions, trial_update_score as study, trial_v15r1 as worker, trial_window_repeat, window_view)
from collect import require


LIMITS = worker.OPERAND_SET.deadlines
CLIENTS = dict(installed=model.R1_CLIENT, **trial_operands.CLIENTS)
CENSORED_GROUPS = ("owner-span", "owner-span-windows", "ids-steps", "ids-steps-windows",
                   "join-pairs", "join-pairs-windows", "ready", "ready-windows", "all-ready", "all-ready-windows",
                   "price-flow", "price-flow-windows", "depot-zone", "depot-zone-windows")
ACCESS_GRIDS = ("original", "windows", "price-flow", "price-flow-windows")
STRIDE_GRIDS = ("original", "windows", "depot-zone", "depot-zone-windows")


def programs(group, names, data, *, limits=LIMITS, repeat=None, censored=False):
    """Keep all six votes for display and use the four held-out votes for verdicts."""
    require(type(censored) is bool and (not censored or group in CENSORED_GROUPS), "unexpected censored controls")
    readings, costs, votes = data["readings"], data["times"], data["votes"]
    require(names and names == data["native"].keys() and readings.keys() == costs.keys() == CLIENTS.keys()
            and all(readings[k].keys() == costs[k].keys() == names for k in CLIENTS),
            "unmatched operand observations")
    require(votes.keys() == {(name, ms) for name in names for ms in limits}, "different operand grid")
    if repeat is not None:
        again, controls = repeat
        pooled, _ = trial_window_repeat.combine((votes, data["native"]), repeat)

    def decisions(source, inputs):
        return [trial_submissions.reference([source[name, ms] for name in inputs]) for ms in limits]

    builds = defaultdict(list)
    for name in sorted(names):
        parts = name.split("/", 2)
        require(len(parts) == 3, "incomplete operand label")
        for part in parts:
            row_view.check_name(part)
        problem, build, sample = parts
        builds[problem, build].append((name, sample))

    for (problem, build), cases in builds.items():
        inputs = []
        for name, sample in cases:
            cells = [votes[name, ms] for ms in limits]
            row = dict(sample=sample, native=window_view.times(data["native"][name], censored=censored),
                       cost={k: row_view.exact(costs[k][name]) for k in CLIENTS},
                       votes=[window_view.encode(cell) for cell in cells],
                       actual=[trial_submissions.reference([cell]) for cell in cells],
                       **{k: window_view.times(readings[k][name]) for k in CLIENTS})
            if repeat is not None:
                row["repeat"] = dict(votes=[window_view.encode(again[name, ms]) for ms in limits],
                                     native=window_view.times(controls[name], censored=censored),
                                     actual=decisions(again, [name]), pooled=decisions(pooled, [name]))
            inputs.append(row)
        keys = [name for name, _ in cases]
        program = dict(group=group, problem=problem, build=build, actual=decisions(votes, keys),
                       inputs=inputs, limits=list(limits))
        if repeat is not None:
            program["repeat"] = dict(actual=decisions(again, keys), pooled=decisions(pooled, keys))
        yield program


def payload():
    frozen = model.read_model()
    schedules = [worker.KEYSLOTS, worker.UPDATES, worker.OPERANDS]
    groups, _, _ = candidate.acquire(frozen, schedules, history=False)
    require(groups.keys() == {key for _, key in schedules}, "different operand panels")
    items = []
    for _, key in reversed(schedules):
        sets, data, direct = study.collect(key, {key: groups[key]}, frozen, source=trial_operands)
        expected = {f"{problem}/{label}" for problem, panel in worker.TRANSFERS[key].studies.items()
                    for label in panel.labels()}
        require(sets == {key: expected} and direct["clients"] == trial_operands.CLIENTS,
                "different operand inputs or clients")
        items.extend(programs(key, expected, data))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clients=CLIENTS, limits=list(LIMITS), programs=items)


def compute_payload(*, saved=False, source=None):
    """Retain each problem's original deadlines and only the direct runs matched to worker inputs."""
    from . import long_worker, trial_compute_pairs, trial_judge_grid as grid, trial_update_history

    schedules = (*grid.SCHEDULES, worker.COMPUTE)
    repeats = {}
    if saved:
        from . import trial_compute_repeat, trial_saved_update

        if source is None:
            source = trial_saved_update
        schedules = (*schedules, worker.REUSE)
        repeats["compute"] = trial_compute_repeat.repeated()
        repeats["reuse"] = trial_compute_repeat.repeated(pair=worker.REUSE, reader=trial_compute_repeat.read_reuse)
    else:
        require(source is None, "unexpected compute comparison")
        source = trial_compute_pairs
    groups, data, _ = trial_update_history.collect(model.read_model(), source=source, schedules=schedules)
    deadlines = defaultdict(set)
    for name, ms in data["votes"]:
        deadlines[name.split("/", 1)[0]].add(ms)
    batches = defaultdict(set)
    for name in data["native"]:
        limits = tuple(sorted(deadlines[name.split("/", 1)[0]]))
        require(limits in (LIMITS, long_worker.SUSTAINED_LIMITS), "unexpected compute deadlines")
        group = "compute" if name in groups["compute"] else "earlier"
        if saved and name in groups["reuse"]:
            group = "reuse"
        batches[group, limits].add(name)
    items = []
    for (group, limits), names in batches.items():
        matched = {k: {arm: {n: rows[n] for n in names} for arm, rows in data[k].items()}
                   for k in ("times", "readings")}
        matched["native"] = {n: data["native"][n] for n in names}
        matched["votes"] = {key: cell for key, cell in data["votes"].items() if key[0] in names}
        items.extend(programs(group, names, matched, limits=limits, repeat=repeats.get(group)))
    items.sort(key=lambda p: (p["problem"], p["build"]))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clients=dict(installed=model.R1_CLIENT, **source.CLIENTS), fresh=schedules[-1][1],
                limits=sorted(set().union(*deadlines.values())), programs=items)


def comparison_payload(comparison, cohort):
    """Display one worker build and one direct client pair per page."""
    if comparison == "baseline" or (comparison in ("uniform", "stride") and cohort == "history"):
        base = model.R1_CLIENT
        if comparison == "baseline":
            from . import trial_indexed_baseline as source
            require(cohort == "overall", "unregistered baseline comparison")
            cpus = candidate.WORKER_CPUS
        elif comparison == "stride":
            from . import trial_stride_history as source, trial_stride_pairs, trial_terminal_pairs
            require(source.CLIENTS == trial_stride_pairs.CLIENTS, "different stride clients")
            base = trial_terminal_pairs.CLIENTS["plus"]
            cpus = (4, 6)
        else:
            from . import trial_uniform_pairs as source
            cpus = (4, 6)
        require(source.CLIENTS["base"] == base and {p.cpus for p in source.PANELS.values()} == {cpus},
                "different stride baseline" if comparison == "stride" else "different installed baseline")
        result = compute_payload(saved=True, source=source)
        result.update(comparison=comparison, server=worker.SERVER, direct_cpus=list(cpus))
        return result

    if comparison in ("ready", "terminal", "uniform", "stride"):
        if comparison == "ready":
            from . import trial_ready_results
            require(cohort in ("original", "windows"), "unregistered target-ready grid")
            meta, panels = trial_ready_results.recordings()
            group = "ready"
        elif comparison == "stride":
            from . import trial_stride_results
            require(cohort in STRIDE_GRIDS, "unregistered byte cursor grid")
            new = cohort.startswith("depot-zone")
            meta, panels = trial_stride_results.recordings(new_only=new)
            group = "depot-zone" if new else "all-ready"
        else:
            from . import trial_terminal_results as study, trial_uniform_pairs
            require(cohort in ACCESS_GRIDS, "unregistered dependent access grid")
            source = study.clients if comparison == "terminal" else trial_uniform_pairs
            new = cohort.startswith("price-flow")
            meta, panels = study.recordings(source, new_only=new)
            group = "price-flow" if new else "all-ready"
        grid = "windows" if cohort.endswith("windows") else "original"
        data, second = panels[grid]
        independent = (comparison, group) in (("terminal", "price-flow"), ("stride", "depot-zone"))
        if grid == "windows":
            group += "-windows"
        limits = meta["deadlines_ms"][grid]
        items = list(programs(group, data["native"].keys(), data, limits=limits, repeat=second, censored=True))
        return dict(authority=meta["authority"], trusted_verdict_eligible=meta["trusted_verdict_eligible"],
                    model_sha256=meta["model_sha256"], clients=meta["clients"], comparison=comparison,
                    direct_cpus=list(meta["direct_cpus"]), server=meta["server"], fresh=group, independent=independent,
                    sources=meta["sources"][grid], limits=list(limits), programs=items,
                    control_ms=meta["control_ms"] if grid == "windows" else None)

    from . import (trial_gather_pairs, trial_links_grid, trial_links_results, trial_ready,
                   trial_routing_sum, trial_tested_pairs)
    clients = {"tested": trial_tested_pairs, "gather": trial_gather_pairs}
    batches = {item.GROUPS[1]: item for item in (trial_links_grid, trial_routing_sum)}
    if comparison == "indexed":
        from . import trial_indexed_results as study
    elif comparison == "checked":
        from . import trial_checked_results as study
    elif comparison == "reload":
        from . import trial_reload_results as study
    else:
        study = None
    if study is not None:
        clients[comparison] = study.clients
        batches = study.REGISTRATIONS
    require(comparison in clients, "unknown client comparison")
    source = clients[comparison]
    if cohort == "earlier" and study is None:
        result = compute_payload(saved=True, source=source)
        result.update(comparison=comparison, server=worker.SERVER)
        return result

    key = cohort.removesuffix("-windows") if isinstance(cohort, str) else None
    require(key in batches and key in source.PANELS, "unregistered worker comparison")
    censored = cohort in CENSORED_GROUPS
    extra = {}
    if study is not None:
        extra["direct_cpus"] = list(source.PANELS[key].cpus)
        extra["independent"] = key == source.NEW
    if key != cohort:
        require(comparison == "gather" or study is not None, "unregistered window comparison")
        from . import trial_ready_window_results as windows
        if study is not None:
            meta, panels = study.recordings(key)
        else:
            meta, panels = windows.recordings()
        require(meta["server"] == trial_ready.SERVER and meta["clients"] == source.CLIENTS
                and meta["installed"] == model.R1_CLIENT and meta["model_sha256"] == model.FROZEN_SHA256,
                "different window comparison build")
        data, second, _ = panels[key]
        items = list(programs(cohort, data["native"].keys(), data, limits=windows.LIMITS, repeat=second,
                              censored=censored))
        return dict(authority=meta["authority"], trusted_verdict_eligible=meta["trusted_verdict_eligible"],
                    model_sha256=meta["model_sha256"], clients=dict(installed=meta["installed"], **meta["clients"]),
                    comparison=comparison, server=meta["server"], sources=meta["sources"], fresh=cohort,
                    limits=list(windows.LIMITS), control_ms=meta["control_ms"], programs=items, **extra)

    batch = batches[key]
    names, data, direct, second, meta = trial_links_results.collect(source=source, registration=batch)
    require(meta["server"] == trial_ready.SERVER and direct["clients"] == source.CLIENTS,
            "different comparison build")
    limits = batch.BATCH.deadlines
    items = list(programs(cohort, names, data, limits=limits, repeat=second, censored=censored))
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, model_sha256=model.FROZEN_SHA256,
                clients=dict(installed=model.R1_CLIENT, **source.CLIENTS), comparison=comparison,
                server=meta["server"], sources=meta["sources"], fresh=cohort, limits=list(limits), programs=items,
                **extra)


def html(*, compute=False, saved=False, tested=None, gather=None, indexed=None, checked=None, reload=None,
         ready=None, indexed_baseline=False, terminal=None, uniform=None, stride=None):
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    require(template.count("__PAYLOAD__") == 1, "unexpected operand template")
    choices = (("tested", tested), ("gather", gather), ("indexed", indexed), ("checked", checked),
               ("reload", reload), ("ready", ready), ("terminal", terminal), ("uniform", uniform), ("stride", stride))
    pairs = [(name, key) for name, key in choices if key is not None]
    require(type(indexed_baseline) is bool, "expected a baseline flag")
    if indexed_baseline:
        pairs.append(("baseline", "overall"))
    require(compute + saved + len(pairs) <= 1, "choose one comparison")
    if pairs:
        report = comparison_payload(*pairs[0])
    else:
        report = compute_payload(saved=saved) if compute or saved else payload()
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace("__PAYLOAD__", data.replace("<", r"\u003c"))


def main(argv=None):
    def with_windows(*groups):
        return (*groups, *(key + "-windows" for key in groups))

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compute", action="store_true", help="compare the compute change across 73 problems")
    mode.add_argument("--saved", action="store_true", help="compare saved addresses across 75 problems and two repeats")
    mode.add_argument("--tested", nargs="?", const="earlier", choices=("earlier", "links-grid"),
                      help="compare paired reads on 75 earlier problems or the independent worker recordings")
    mode.add_argument("--gather", nargs="?", const="earlier",
                      choices=("earlier", *with_windows("links-grid", "routing-sum")),
                      help="compare table lookups on one registered group at a time")
    mode.add_argument("--indexed", choices=with_windows("links-grid", "routing-sum", "owner-span"),
                      help="compare indexed key reads on one registered group at a time")
    mode.add_argument("--checked", choices=with_windows("owner-span", "ids-steps"),
                      help="compare bounded lookups on the prior or independent pair")
    mode.add_argument("--reload", choices=with_windows("ids-steps", "join-pairs"),
                      help="compare bounds checks with reloaded bases on one group")
    mode.add_argument("--ready", choices=("original", "windows"),
                      help="compare the same two direct clients on ten target-ready problems")
    mode.add_argument("--terminal", choices=ACCESS_GRIDS,
                      help="compare the final read and update rule on all twelve problems or the two new ones")
    mode.add_argument("--uniform", choices=("history", *ACCESS_GRIDS),
                      help="compare a single installed and experimental pair on either worker population")
    mode.add_argument("--stride", choices=("history", *STRIDE_GRIDS),
                      help="compare byte and element cursors on the original worker, fourteen problems or the new two")
    mode.add_argument("--indexed-baseline", action="store_true",
                      help="compare the directly launched installed and indexed clients on 75 earlier problems")
    print(html(**vars(parser.parse_args(argv))))


if __name__ == "__main__":
    main()
