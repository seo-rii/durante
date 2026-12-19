"""Score archived Aonohako runs of the ordinary client without running guests."""
import argparse
from collections import Counter
import json
from statistics import mean

from . import contest, cost, default_model as model, long_worker, orders, parallel, peer, revision, stream
from . import bulk, dependency_controls, rep_entries, size_transfer, toolchains, transfer_limits, validation, working_set
from . import invocation, limit_stability, margin_certificate, mixed_transfer, reference_screen, rome, sapphire, triplets
from . import carry, component_holdout, contest_transfer, corpus_transfer, divide_controls, division, division_address
from . import paired_limits, query_order, transfer, native_holdout, named_inputs, contest_holdout, deadline_holdout
from . import division_loop, division_density, division_restart, loop_periods, indirect_base
from . import branch_circuit, branch_holdout, branch_paths, branch_reuse, branch_runs
from . import branch_lag, layered_reads, linked_update, lookup_bias, two_reads, vector_extract
from . import atlas_first, atlas_replay, cross_cpu, phase_rotation, phase_stability, timing_certificate
from . import device_study, solver_layout, submission_cpu, workspace_paths
from . import alternative_holdout, envelope_holdout, margin_holdout, worker_holdout, worker_replay
from . import dense_rows, indexed_guards, pointer_tested, row_walk, single_fork, split_scan, steady_scan
from . import chain_entry, masked_read, paired_reads, rotate_chains, shift_store, tree_visits
from . import divider_slack, index_reuse, index_spacing, read_overlap, vector_update
from . import chain_width, compare_window, guard_chain, read_order, reload_width, row_motion
from . import copied_index, divider_lookup, launch_bounds, native_clocks, solver_matrix, solver_pairs
from . import crossover_replay, cutoff_replay, milan_transfer, nonzero_replay, relaxation_holdout
from . import anchor_replay, close_replay, languages_replay, oracle_replay, page_policy, snapshot_replay, transfer_replay
from . import flag_value, fork_history, order_holdout, publication_cost, radix_holdout
from . import branch_period, capacity_holdout, clock_holdout, hop_interleave, layout_holdout
from . import base_motion, branch_spacing, comparison_reuse, computed_pair, disjoint_pair, scan_checks
from . import comparison_spacing, dense_neighbor, fork_density
from . import loop_restart, sparse_compare, vector_host, vector_phase, vector_reuse, vector_ring, vector_sweep


LOCAL_CONTROLS = (
    (carry, "Store to next load"),
    (division_address, "Division and lookup"),
    (division_loop, "Division exits"),
    (division_restart, "Short integer division"),
    (division_density, "Dense integer division"),
    (loop_periods, "Paired loop periods"),
    (branch_runs, "Branch run lengths"),
    (branch_paths, "Branch layouts"),
    (branch_reuse, "Branch address reuse"),
    (indirect_base, "Loaded base plus index"),
    (branch_holdout, "Threshold branch layouts"),
    (branch_circuit, "Repeated branch paths"),
    (paired_reads, "Paired read streams"),
    (shift_store, "Shifts and writes"),
    (tree_visits, "Recursive tree visits"),
    (masked_read, "Computed SIMD addresses"),
    (chain_entry, "Aligned chain entry"),
    (rotate_chains, "Rotate dependencies"),
    (layered_reads, "Paired indexed lookups"),
    (linked_update, "Linked reads and writes"),
    (lookup_bias, "Lookup size and branch bias"),
    (branch_lag, "Imperfect branch periods"),
    (two_reads, "Bounds checks and two reads"),
    (vector_extract, "Integer reductions"),
    (single_fork, "One changing branch"),
    (steady_scan, "Forward branch direction"),
    (split_scan, "Two reads across a branch"),
    (pointer_tested, "Pointer use after a test"),
    (row_walk, "Dependent row indices"),
    (dense_rows, "Secondary stream reuse"),
    (indexed_guards, "Indexed branch sequences"),
    (index_reuse, "Indexed updates"),
    (index_spacing, "Indexed key spacing"),
    (read_overlap, "Two-block loop direction"),
    (vector_update, "Vector update distance"),
    (vector_reuse, "Vector update runs"),
    (vector_sweep, "Vector qword strides"),
    (vector_ring, "Short qword rings"),
    (vector_phase, "Changing update patterns"),
    (loop_restart, "Register loop restarts"),
    (sparse_compare, "Direct and calculated indices"),
    (computed_pair, "Two loads from a computed address"),
    (disjoint_pair, "Load order in separate arrays"),
    (branch_spacing, "Adjacent conditional jumps"),
    (base_motion, "Long steps between single reads"),
    (scan_checks, "Repeated adjacent tests"),
    (comparison_reuse, "Reuse across distant pages"),
    (comparison_spacing, "Comparison page spacing"),
    (dense_neighbor, "Dense outputs and later reads"),
    (fork_density, "Adjacent tests with varying outcome frequencies"),
    (hop_interleave, "Interleaved chains"),
    (branch_period, "Branch periods and noise"),
    (divider_slack, "Division and extra work"),
    (compare_window, "Memory comparison width"),
    (chain_width, "Serial chain width"),
    (guard_chain, "Consecutive conditional branches"),
    (reload_width, "Extending reloads"),
    (read_order, "Mixed-width load order"),
    (row_motion, "Row traversal order"),
    (flag_value, "Materialized conditions"),
    (fork_history, "Dependent branch outcomes"),
    (divider_lookup, "Dividends and table reads"),
    (copied_index, "Copied array indices"),
)


def coverage_by_group(rows, predictions):
    """Reweight the same held-out predictions. No group enters the estimate."""
    by_problem, by_language = {}, {}
    for row, ns in zip(rows, predictions, strict=True):
        twice = model.native.twice_median(row["gce_samples_ns"])
        error = 100 * abs(2 * ns - twice)
        observation = (error, twice)
        language = row.get("language")
        by_language.setdefault(language, []).append(observation)
        by_problem.setdefault(row["problem"], {}).setdefault(language, []).append(observation)
    all_groups, mixes = [], {}
    for group in by_problem.values():
        cases = [obs for values in group.values() for obs in values]
        all_groups.append(cases)
        if None not in by_language:
            mixes.setdefault("+".join(sorted(group)), []).append(cases)

    def at(pct):
        def count(group):
            return sum(error <= pct * twice for error, twice in group)

        def summarize(groups):
            rates = [count(g) / len(g) for g in groups]
            return dict(problems=len(groups), n=sum(map(len, groups)), within=sum(map(count, groups)),
                        equal_problem_pct=round(100 * mean(rates), 2), all_within=rates.count(1),
                        below_half=sum(r < .5 for r in rates))

        # Synthetic controls may have no language label. Include all
        # observations in problem coverage and omit incomplete contrasts.
        if None in by_language:
            return summarize(all_groups)
        languages = {k: dict(n=len(g), within=count(g)) for k, g in by_language.items()}
        return dict(**summarize(all_groups), languages=languages,
                    equal_language_pct=round(100 * mean(s["within"] / s["n"] for s in languages.values()), 2),
                    by_problem_languages={mix: summarize(groups) for mix, groups in mixes.items()})

    return {str(pct): at(pct) for pct in (20, 30)}


def timing(rows, predictions, frozen):
    scores = model.evaluate(rows, predictions)["scores"]
    result = {}
    for name, groups in scores.items():
        stats = {k: groups["all"][k] for k in (
            "n", "median_pct", "p95_pct", "p95_ms", "within_20pct", "within_30pct",
            "within_30pct_or_10ms", "within_10pct_or_5ms", "zero_within_10ms")}
        # Above 100/3 ms the 10 ms floor can no longer hide a miss.
        for key in ("above_floor", "at_least_100ms"):
            group = groups.get(key, {})
            stats[key] = {k: group.get(k, 0) for k in ("n", "within_30pct")}
        stats["problems"] = {k: groups["problem_summary"][k] for k in (
            "n", "mean_within_30pct", "all_within_30pct", "under_by_factor_two", "over_by_factor_two")}
        stats["by_language"] = {
            key.removeprefix("language_"): {k: group[k] for k in
                                          ("n", "median_pct", "p95_pct", "within_20pct", "within_30pct")}
            for key, group in groups.items() if key.startswith("language_")
        }
        stats["balanced"] = coverage_by_group(rows, predictions[name])
        result[name] = stats
    result["development_p95_band"] = validation.band_coverage(rows, predictions["ordinary"], frozen)
    result["reference_screen"] = reference_screen.screen(rows, predictions["ordinary"])
    result["submission_cpu"] = submission_cpu.score(rows, predictions["ordinary"])
    # These lower bounds apply to a single shared vector on the indicated
    # columns, independently of fitting decisions and cross-validation.
    bounds = {}
    current = (*model.KEYS, *model.native.REP_LOCALITY)
    for name, keys in (("work", model.WORK), ("ordinary", current), ("all_fields", None)):
        def selected(row):
            data = model.features(row)
            return data if keys is None else {key: model.priced_units(data, key) for key in keys}

        bounds[name] = model.native.price_conflicts(rows, selected)["forced_misses"]
    result["fixed_price_forced_misses_30pct_or_10ms"] = bounds
    decisions = ((ns, limit, tle)
                 for ns, tight, loose in model.stable_deadlines(rows, predictions["ordinary"])
                 for limit, tle in ((tight, True), (loose, False)))
    result["synthetic_10pct"] = contest.band_counts(decisions, frozen)
    return result


def nested_folds(original, current, anchors, *, by_problem=False):
    methods = {"work": model.WORK, "ordinary": model.KEYS}
    reports = {}
    combined = {name: [] for name in methods}
    tested = []
    for key, train, rows in revision.splits(original, current, anchors, by_problem=by_problem):
        reports[key] = {}
        prices = {name: model.fit(train, keys, anchors=anchors) for name, keys in methods.items()}
        estimates = validation.times(rows, prices)
        tested.extend(rows)
        for name, values in estimates.items():
            reports[key][name] = dict(peer.compare(rows, values), train_ridge=prices[name]["ridge"])
            combined[name].extend(values)
    reports["all"] = {}
    for name, values in combined.items():
        reports["all"][name] = peer.compare(tested, values)
        reports["all"][name]["balanced"] = coverage_by_group(tested, values)
    reports["all"]["reference_screen"] = reference_screen.screen(tested, combined["ordinary"])
    reports["all"]["submission_cpu"] = submission_cpu.score(tested, combined["ordinary"])
    return reports


def verdicts(earlier, later, prices, *, additional=None):
    # The original six-solver study is part of the earlier 54 requests.
    # Do not count it again. Several requests can share one metered run.
    transfer_limits.disjoint(later)
    original = earlier + later
    limit_stability.check_registrations(original, 66, 163)
    if additional is not None:
        # Only these panels have six native trials per request, a checked
        # output oracle and the same five-run stability experiment.
        limit_stability.check_registrations(original + additional, 231, 566)
        estimates = validation.times(additional, prices)
    result = {}
    for method, price in prices.items():
        prior = contest.decisions(earlier, price)
        fresh = transfer_limits.score(later, price)["cells"]
        all_cells = prior + fresh
        summary = {}
        for label, cells in (("prior", prior), ("prior_tight", [c for c in prior if c["boundary"] in ("low", "high")]),
                             ("new", fresh), ("new_correct", [c for c in fresh if c["mode"] == "correct"]),
                             ("combined", all_cells)):
            counts = contest.totals(cells)
            summary[label] = {k: v for k, v in counts["unanimous"].items() if k != "actual_to_predicted"}
            summary[label].update(split=counts["split_cells"], repeated=counts["trials"]["n"],
                                  repeated_correct=counts["trials"]["correct"])
        summary["distinct_cpu_limits"] = contest.distinct_limits(
            original, all_cells, frozen=price if method == "ordinary" else None)
        if additional is not None:
            pooled = all_cells + deadline_holdout.decisions(additional, estimates[method])
            keys = (*model.KEYS, *model.native.REP_LOCALITY) if method == "ordinary" else model.WORK
            summary["six_trials"] = dict(
                inputs=len(original) + len(additional), requests=contest.totals(pooled),
                distinct_cpu_limits=contest.distinct_limits(original + additional, pooled,
                                                    frozen=price if method == "ordinary" else None, price_keys=keys))
        if method == "ordinary":
            decisions = ((c["predicted_ns"], c["limit_ms"], contest.TLE in c["native"])
                         for c in all_cells if len(c["native"]) == 1)
            summary["unanimous_by_development_band"] = contest.band_counts(decisions, price)
        result[method] = summary
    return result


def before_deadlines(earlier, later):
    """Replay the previous counter version against the same native trials."""
    saved = revision.read(model.HERE / "before-deadlines.json.gz")
    model.require(model.fingerprint(saved) == "363ba32a4a42ec3dbecde4a252bd6a7c2aa52b95ae9c54db476c6193e105a998",
                  "different archived deadline measurements")
    for key, contract in (("contest", revision.contract()), ("transfer", transfer_limits.contract())):
        contract.update(client=transfer.BEFORE_LOOPS_CLIENT, source_commit=transfer.BEFORE_LOOPS)
        model.require(model.exact_object(saved[key]["meta"], contract), "different deadline baseline")
    return (revision.attach(earlier, saved["contest"]["contest"], source=transfer.BEFORE_LOOPS),
            revision.attach(later, saved["transfer"]["observations"], source=transfer.BEFORE_LOOPS))


def summary():
    captured = revision.read()
    original, current, previous, earlier, _ = revision.validate(captured)
    later = transfer_limits.validate(revision.read(transfer_limits.ARCHIVE))
    prices = validation.candidates()
    frozen = prices["ordinary"]
    anchors = model.calibration_walks(frozen["engine"])
    result = dict(source_commit=model.NEW_SOURCE, client_sha256=model.NEW_CLIENT,
                  model_sha256=model.fingerprint(frozen), authority="diagnostic_only",
                  trusted_verdict_eligible=False)
    predictions = {}
    for name, keys in (("work", model.WORK), ("ordinary", model.KEYS)):
        candidate, predictions[name] = model.fit(
            original, keys, anchors=anchors, cross_fit=True, comparison_rows=current)
        model.require(candidate["prices"] == prices[name]["prices"], "different development prices")
    result["development_by_problem"] = timing(current, predictions, frozen)
    result["development_by_panel"] = nested_folds(original, current, anchors)
    result["paired_processors"] = sapphire.score(revision.read(sapphire.ARCHIVE), current, predictions["ordinary"])
    worker_rows = [r for r in previous if r["reference"] == "aonohako_wait_rusage"]
    parallel_rows = parallel.load()
    result["timing_bounds"] = timing_certificate.verify(current + worker_rows + parallel_rows)
    for name, rows in (("prior_worker", worker_rows),
                       ("standalone_rust", [r for r in previous if r["reference"] == "standalone_wait4"]),
                       ("new_worker", parallel_rows)):
        result[name] = timing(rows, validation.times(rows, prices), frozen)
    result["peer"] = peer.score(revision.read(peer.ARCHIVE), prices)
    result["native_boundaries"] = peer.compare_boundaries(previous, revision.read(peer.STANDALONE), frozen)
    result["implementation_order"] = orders.score(revision.read(orders.ARCHIVE), prices)
    # Disclose first measurements whenever the observations informed
    # later client changes. Use the original prices throughout.
    result["before_transfer"] = {}
    originals = list(previous)
    additional = []
    for panel in (query_order, division, contest_transfer, divide_controls, paired_limits, component_holdout,
                  native_holdout, named_inputs, contest_holdout, deadline_holdout, margin_holdout,
                  alternative_holdout, worker_holdout, envelope_holdout, corpus_transfer,
                  order_holdout, relaxation_holdout, radix_holdout, milan_transfer,
                  capacity_holdout, layout_holdout, clock_holdout, *transfer_replay.THIRD):
        name = panel.__name__.split(".")[-1]
        data = revision.read(panel.ARCHIVE)
        result[name] = transfer.score(panel, data, prices)
        if panel in (named_inputs, contest_holdout):
            originals.extend(revision.attach(data["reference"], data["measured"]))
        if panel is alternative_holdout:
            # Compare both solvers on the identical stdin. The original
            # estimates come from three other panels of this same client.
            original_times = {(r["binary_sha256"], r["input_sha256"]): model.estimate_ns(model.features(r), frozen)
                              for r in originals}
            rows = revision.attach(data["reference"], data["measured"])
            times = validation.times(rows, {"ordinary": frozen})["ordinary"]
            result[name]["implementation_order"] = panel.ordering(rows, times, original_times)
        if panel in limit_stability.EXTRA_PANELS:
            # This cohort has its own CPU verdicts. Keep it separate
            # from both the development decisions and the earlier pairs.
            rows = revision.attach(data["reference"], data["measured"])
            additional.extend(rows)
            times = validation.times(rows, {"ordinary": frozen})["ordinary"]
            cells = panel.decisions(rows, times)
            result[name]["distinct_cpu_limits"] = contest.distinct_limits(rows, cells, frozen=frozen)
        if name in transfer.REVISITED:
            result["before_transfer"][name] = transfer.score(panel, transfer.prior_capture(panel),
                                                              prices, previous=True)
    result["working_set"] = working_set.score(revision.read(working_set.ARCHIVE), baseline=prices["work"])
    for key, study in (("new_inputs_known_solvers", size_transfer), ("mixed_transfer", mixed_transfer),
                       ("rome", rome)):
        data = revision.read(study.ARCHIVE)
        panel = study.score(data)
        # Use the same observed work in the comparison. The additional
        # acquisitions contribute no prices or calibration folds.
        estimates = validation.times(data["rows"], prices)
        panel["work"] = peer.compare(data["rows"], estimates["work"])
        panel["reference_screen"] = reference_screen.screen(data["rows"], estimates["ordinary"])
        result[key] = panel
    result["local_rep"] = bulk.score(revision.read(bulk.ARCHIVE))
    result["local_rep_entries"] = rep_entries.score(revision.read(rep_entries.ARCHIVE))
    old_thresholds = branch_holdout.ARCHIVE.with_name("before-" + branch_holdout.ARCHIVE.name)
    result["before_branch_holdout"] = branch_holdout.score(revision.read(old_thresholds), previous=True)["current"]
    vectors = {}
    for study, _ in LOCAL_CONTROLS:
        name = "local_" + study.__name__.split(".")[-1]
        results = study.score(revision.read(study.ARCHIVE))
        result[name] = {k: v for k, v in results.items() if k != "cases"}
        if study in vector_host.PANELS:
            vectors[study.ARCHIVE.stem.split(".")[0]] = results
    placements = revision.read(vector_host.ARCHIVE)
    result["vector_host"] = dict(vector_host.score(placements),
                                 predictions=vector_host.score_predictions(placements, vectors))
    controls = dependency_controls.score(captured["dependencies"], dependency_controls.registrations(), revised=True)
    result["dependency_controls"] = {
        k: controls[k] for k in ("calibration", "outside_fit", "identical_counts", "native_comparison")
    }
    rings = stream.score(revision.read(stream.ARCHIVE))
    # Show the extremes here. The stream module replays all 48 controls.
    result["local_strides"] = {k: v for k, v in rings.items() if k != "cases"}
    result["local_strides"]["endpoints"] = [r for r in rings["cases"]
                                             if r["bytes"] in (16 << 10, 32 << 20)
                                             and r["step_bytes"] in (4, 4092)]
    manifest = None
    for label, paths in (("local_worker", (long_worker.ARCHIVE, long_worker.REPEAT)),
                         ("local_worker_cpu1", long_worker.OTHER_CORE)):
        first, repeat = map(revision.read, paths)
        if manifest is None:
            manifest = first["meta"]
        else:
            cpu = first["meta"]["cpu"]
            model.require(cpu != manifest["cpu"] and model.exact_object(first["meta"], dict(manifest, cpu=cpu)),
                          "different local worker configuration")
        result[label] = dict(cpu=first["meta"]["cpu"], first=long_worker.score(first, prices),
                             repeat=long_worker.score(repeat, prices), comparison=long_worker.compare(first, repeat))
    result["first_transfer_worker"] = transfer_replay.score(
        revision.read(transfer_replay.FIRST_ARCHIVE), panels=transfer_replay.FIRST)
    result["second_transfer_worker"] = transfer_replay.score(
        revision.read(transfer_replay.SECOND_ARCHIVE), panels=transfer_replay.SECOND)
    latest = revision.read(transfer_replay.ARCHIVE)
    result.update(transfer_replay.compare_additional(revision.read(transfer_replay.THIRD_ARCHIVE), latest))
    result["anchor_worker"] = anchor_replay.score(revision.read(anchor_replay.ARCHIVE),
                                                   *map(revision.read, anchor_replay.REPEATS))
    result["snapshot_worker"] = snapshot_replay.score(revision.read(snapshot_replay.ARCHIVE),
                                                       *map(revision.read, snapshot_replay.REPEATS))
    result["nonzero_worker"] = nonzero_replay.score(revision.read(nonzero_replay.ARCHIVE))
    result["alternate_answer"] = oracle_replay.score(revision.read(oracle_replay.ARCHIVE),
                                                     *map(revision.read, oracle_replay.REPEATS))
    result.update(cutoff_replay.registered_scores())
    result["local_crossover"] = crossover_replay.registered_score()
    result["solver_pairs"] = solver_pairs.registered_scores()
    result["solver_matrix"] = solver_matrix.registered_scores()
    result["device"] = device_study.registered_score()
    result["paired_languages"] = languages_replay.registered_scores()
    result["page_policy"] = page_policy.score(revision.read(page_policy.ARCHIVE))
    result["native_clocks"] = native_clocks.score(revision.read(native_clocks.ARCHIVE))
    result["ordinary_worker"] = worker_replay.score(revision.read(worker_replay.ARCHIVE),
                                                     *map(revision.read, worker_replay.REPEATS))
    initial_limits = result["ordinary_worker"]["deadlines"]
    result["combined_worker"] = cutoff_replay.combined_worker(initial_limits, result)
    result["close_worker"] = close_replay.score(revision.read(close_replay.ARCHIVE), initial_limits, result)
    constraints = cutoff_replay.decision_constraints(initial_limits, result)
    result["launch_bounds"] = launch_bounds.verify(latest, decisions=constraints)
    atlas_data = revision.read(atlas_replay.ARCHIVE)
    result["atlas_worker"] = atlas_replay.score(atlas_data, prices)
    result["first_atlas_worker"] = atlas_first.score(atlas_data["reference"], prices)
    result["workspace_paths"] = workspace_paths.score(revision.read(workspace_paths.ARCHIVE))
    result["solver_layout"] = solver_layout.score(revision.read(solver_layout.ARCHIVE))
    result["phase_stability"] = phase_stability.score(revision.read(phase_stability.ARCHIVE))
    result["cross_cpu"] = cross_cpu.score(captured, revision.read(cross_cpu.ARCHIVE))
    result["phase_rotation"] = phase_rotation.score(revision.read(phase_rotation.ARCHIVE))
    result["local_toolchains"] = toolchains.score(revision.read(toolchains.ARCHIVE))
    result["local_reference"] = triplets.archived()
    result["local_invocation"] = invocation.score(revision.read(invocation.ARCHIVE))
    result["before_verdicts"] = verdicts(*before_deadlines(earlier, later), {"ordinary": frozen})["ordinary"]
    result["native_verdicts"] = verdicts(earlier, later, prices, additional=additional)
    result["nonnegative_margin"] = margin_certificate.verify(earlier + later + additional)
    result["replay_margin"] = margin_certificate.verify_replays()
    for key, path, additional_panel in (("limit_stability", limit_stability.ARCHIVE, False),
                                        ("additional_stability", limit_stability.EXTRA_ARCHIVE, True)):
        repeated = revision.read(path)
        result[key] = limit_stability.score(repeated, additional=additional_panel)
        host = revision.read(path.with_name("host-" + path.name))
        matches = limit_stability.compare_builds(repeated["captures"][0], host, additional=additional_panel)
        result[key]["compiler_check"] = dict(other_client=model.HOST_CLIENT, matching_work=matches)
    result["publication_cost"] = publication_cost.score(revision.read(publication_cost.ARCHIVE))
    result["cost"] = {}
    sensitivity = ("n", "per_case_median", "faster", "omit_one_range", "omit_solver_range")
    for name in ("revised-cost", "expanded-cost", "expanded-plain"):
        data = revision.read(model.HERE / (name + ".json.gz"))
        model.require(data["meta"]["identity"] == revision.engine()
                      and data["meta"]["clock"] is (name != "expanded-plain"), "different cost capture")
        scores = cost.score(data)
        overall = scores["all"]
        keys = (*sensitivity, "v14_over_native", "v15_over_native", "v15_over_v14")
        result["cost"][name] = {k: overall[k] for k in keys}
        result["cost"][name].update(clock=data["meta"]["clock"], cpu=data["meta"]["cpu"],
                                    wall_v15_over_v14=overall["elapsed"]["v15_over_v14"])
        result["cost"][name]["by_milan_duration"] = {
            label: {k: scores[label][k] for k in keys} for label in cost.DURATION_GROUPS}
    # Native, v14 and v15 were crossed separately in each of the previous
    # captures. Only compare the clock settings within this four-arm run.
    data = revision.read(model.HERE / "clock-cost.json.gz")
    model.require(data["meta"]["identity"] == revision.engine()
                  and data["meta"]["clock"] == "both", "different clock comparison")
    comparison = cost.score(data)
    result["clock_counters"] = comparison["counter_comparison"]
    result["clock_by_milan_duration"] = {
        label: {arm: stats["ratio"] for arm, stats in comparison[label].items()} for label in cost.DURATION_GROUPS}
    result["clock_comparison"] = {}
    for name, stats in comparison["all"].items():
        values = {k: stats[k] for k in (*sensitivity, "ratio")}
        values.update(cpu=data["meta"]["cpu"], wall_ratio=stats["elapsed"]["ratio"])
        result["clock_comparison"][name] = values
    return result


def implementation_lines(result, title, contrasts, estimates):
    lines = ["", title,
             "Schedule       Within 30%   Decisions   Missed   False   Split   Scaled errors   Minimum   CPU   HTTP"]
    for label, run in result["runs"].items():
        scores = run["all"]
        timing = scores["timing"]
        hits = f"{timing['within_30pct']}/{timing['n']}"
        votes = scores["verdicts"]
        v = votes["unanimous"]
        correct = f"{v['correct']}/{v['n']}"
        scaled = run["prior_local_scale"]["verdicts"]["unanimous"]
        errors = scaled["n"] - scaled["correct"]
        costs = scores["costs"]
        lines.append(f"{label:<15}{hits:>9}{correct:>12}{v['missed_timeouts']:>9}{v['false_timeouts']:>8}"
                     f"{votes['split_cells']:>8}{errors:>16}{run['scale_bounds']['min_errors']:>10}"
                     f"{costs['cpu']['ratio']:>5.2f}x{costs['http']['ratio']:>6.2f}x")
    lines.append("Scaled errors use the older inputs. The minimum allows a single factor chosen in hindsight.")
    lines.append("CPU and HTTP costs are relative to native. Stable orders require disjoint pooled native ranges.")
    for key, label in contrasts:
        relative = result["common_order"][key]
        lines.append(f"{label}, {relative['correct_stable']}/{relative['stable']} stable orders correct across "
                     f"all runs, {relative['within_factor_1_3']}/{relative['n']} ratios within a factor of 1.3")
    repeats = result["repeatability"]
    lines += [f"Across all {estimates} estimates per input, {repeats['flips']}/{repeats['unanimous']} "
              "unanimous decisions changed.",
              f"Median range relative to median, {repeats['estimates']['median_pct']:.3f}% for estimates and "
              f"{repeats['native_medians']['median_pct']:.2f}% for native medians."]
    return lines


def brief(result):
    """Keep the native timing boundaries and deadline denominators visible."""
    header = (f"{'Panel':<31} {'N':>4} {'Median':>8} {'p95':>8} {'Stable 20%':>11} {'Within 30%':>11}"
              f" {'Work only':>10} {'Long runs':>10}")
    lines = [f"Diagnostic only    client {result['client_sha256'][:12]}    model {result['model_sha256'][:12]}",
             "", "Absolute relative CPU error on GCE Milan", header]
    for key, label in (("development_by_problem", "Development, problem folds"),
                       ("development_by_panel", "Development, panel folds"),
                       ("prior_worker", "Earlier worker"),
                       ("standalone_rust", "Standalone Rust"),
                       ("new_worker", "Parallel worker"),
                       ("new_inputs_known_solvers", "Known solvers, new inputs"),
                       ("mixed_transfer", "Mixed inputs, known solvers"),
                       ("working_set", "Working set, post hoc"),
                       ("query_order", "Search order, revisited"),
                       ("division", "Division, revisited"),
                       ("contest_transfer", "Scrivener and Wall, revisited"),
                       ("divide_controls", "Division controls, revisited"),
                       ("paired_limits", "Paired CPU limits, boot 1"),
                       ("component_holdout", "C++ and Rust, paired inputs"),
                       ("native_holdout", "Revisited native inputs"),
                       ("contest_holdout", "Contest inputs from separate runs"),
                       ("named_inputs", "Rice and Money, revisited"),
                       ("deadline_holdout", "Separate CPU deadline inputs"),
                       ("margin_holdout", "Adjacent CPU deadline inputs"),
                       ("worker_holdout", "Additional worker CPU deadlines"),
                       ("envelope_holdout", "Matched worker CPU deadlines"),
                       ("alternative_holdout", "Other contest implementations"),
                       ("corpus_transfer", "Four fresh seeds per size"),
                       ("order_holdout", "Inversion count, standalone"),
                       ("relaxation_holdout", "Dijkstra, standalone"),
                       ("radix_holdout", "Inversion count, worker"),
                       ("milan_transfer", "Three Milan worker inputs"),
                       ("capacity_holdout", "Capacity and access patterns"),
                       ("layout_holdout", "LCS storage layouts"),
                       ("clock_holdout", "Standalone reference clock"),
                       ("shape_holdout", "Five known solvers on new inputs"),
                       ("inventory_holdout", "Coin inventories"),
                       ("size_holdout", "Sizes, stores and thresholds"),
                       ("width_holdout", "Coin widths and reuse"),
                       ("rome", "Historical C++ worker")):
        if key == "rome":
            lines.extend(["", "Transfer to GCE Rome with the Milan prices", header])
        panel = result[key]
        if key == "development_by_panel":
            panel = panel["all"]
        data = panel["ordinary"] if "ordinary" in panel else panel["all"]
        baseline = panel["work"]["within_30pct"]
        screen = panel["reference_screen"]
        stable = (f"{screen['native_gates_and_within_20pct']}/{screen['native_gates']}"
                  if screen["native_gates"] else "-")
        long = data["at_least_100ms"] if "at_least_100ms" in data else panel["at_least_100ms"]
        matches = f"{long['within_30pct']}/{long['n']}" if long["n"] else "-"
        lines.append(f"{label:<31} {data['n']:>4} {data['median_pct']:>7.2f}% {data['p95_pct']:>7.2f}%"
                     f" {stable:>11} {data['within_30pct']:>11} {baseline:>10} {matches:>10}")
    lines.extend(["", "One per-input CPU limit across each binary’s observed inputs",
                  "Each stress limit maximizes errors across that panel after scoring."])
    for key, title in (("development_by_problem", "Problem folds"), ("development_by_panel", "Panel folds"),
                       ("prior_worker", "Earlier worker"), ("standalone_rust", "Standalone Rust"),
                       ("new_worker", "Parallel worker")):
        panel = result[key]["all"] if key == "development_by_panel" else result[key]
        stats = panel["submission_cpu"]
        stress = stats["common_stress"]
        detail = "no unanimous disagreement at any legal limit"
        if stress:
            detail = (f"{stress['limit_ms']} ms, {stress['false_pass']} missed, "
                      f"{stress['false_timeout']} false timeouts, {stress['uncertain']} uncertain")
        lines.append(f"{title}, {stats['inputs']} inputs, {stats['peak_within_pct']['20']}/"
                     f"{stats['binaries']} peak estimates within 20%, {detail}")
    lines.extend(["", "Coverage on the same problem-fold predictions under three weightings"])
    for pct, group in result["development_by_problem"]["ordinary"]["balanced"].items():
        lines.append(f"Within {pct}%, {group['within']}/{group['n']} inputs, "
                     f"{group['equal_problem_pct']:.2f}% with equal problem weight, "
                     f"{group['equal_language_pct']:.2f}% with equal language weight. "
                     f"All inputs passed on {group['all_within']}/{group['problems']} problems.")
    deadlines = result["rome"]["deadlines"]
    paired = result["paired_limits"]["comparisons"]["distinct_cpu_limits"]
    revisited = result["deadline_holdout"]["comparisons"]["unanimous"]
    first = result["before_transfer"]["deadline_holdout"]["comparisons"]["unanimous"]
    margins = result["margin_holdout"]["comparisons"]
    votes = margins["unanimous"]
    worker = result["worker_holdout"]["comparisons"]
    additional = worker["unanimous"]
    initial = result["before_transfer"]["worker_holdout"]["comparisons"]["unanimous"]
    matched = result["envelope_holdout"]["comparisons"]
    latest = matched["unanimous"]
    prior_votes = result["before_transfer"]["margin_holdout"]["comparisons"]["unanimous"]
    corpus = result["corpus_transfer"]["comparisons"]
    seeds = corpus["groups_by_seeds_within_30pct"]
    scaling = corpus["scaling"]
    synthetic = corpus["hypothetical_10pct_limits"]
    contested = result["contest_transfer"]["comparisons"]
    order = contested["order"]
    other = result["alternative_holdout"]["implementation_order"]
    permutation = result["query_order"]["comparisons"]["cmov"]
    cpus = result["paired_processors"]
    pair = cpus["paired"]
    lines += [f"{deadlines['n']} Rome limits, {deadlines['false_pass']} missed timeouts, "
              f"{deadlines['false_timeout']} false timeouts",
              f"{paired['n']} additional Milan limits unanimous across two boots, "
              f"{paired['false_pass']} missed timeouts, {paired['false_timeout']} false timeouts",
              f"{first['correct']} to {revisited['correct']} correct on {revisited['n']} separate Milan deadlines, "
              f"{revisited['missed_timeouts']} missed timeouts, {revisited['false_timeouts']} false timeouts",
              f"{prior_votes['correct']} to {votes['correct']}/{votes['n']} unanimous margin decisions correct, "
              f"{votes['missed_timeouts']} missed timeouts, {votes['false_timeouts']} false timeouts, "
              f"{margins['split_cells']} split decisions excluded",
              f"{initial['correct']} to {additional['correct']}/{additional['n']} unanimous worker decisions correct, "
              f"{additional['missed_timeouts']} missed timeouts, {additional['false_timeouts']} false timeouts, "
              f"{worker['split_cells']} split decisions excluded",
              f"{latest['correct']}/{latest['n']} unanimous matched decisions correct, "
              f"{latest['missed_timeouts']} missed timeouts, {latest['false_timeouts']} false timeouts, "
              f"{matched['split_cells']} split decisions excluded",
              "", "Additional standalone Milan checks",
              f"Four seeds at each size, {seeds[4]}/{sum(seeds)} groups within 30% on all four, "
              f"{seeds[0]} on none. Correctly ordered {scaling['correct_order']}/{scaling['stable_order']} "
              "separated adjacent sizes.",
              f"Hypothetical limits 10% around each median, {synthetic['both_correct']}/"
              f"{synthetic['stable_inputs']} short inputs correct at both limits, "
              f"{synthetic['false_pass']} missed and {synthetic['false_timeout']} false timeouts.",
              f"CMOV search, random over sorted CPU ratio, native {permutation['native_random_over_sorted']:.2f}x "
              f"and estimated {permutation['estimated_random_over_sorted']:.2f}x.",
              f"Scrivener and Wall within 30% on both boots for {contested['all']['both_within_30pct']}/"
              f"{contested['all']['n']}. Correctly ordered {order['stable_correct']}/{order['stable']} "
              "stable Scrivener pairs.",
              f"Other implementations, {other['stable_correct']}/{other['stable']} stable pairs ordered "
              f"correctly on {other['pairs']} shared inputs.",
              "Within 30% at first capture and after revisiting the inputs with the same prices",
              *(f"  {key} {old['ordinary']['within_30pct']} to {result[key]['ordinary']['within_30pct']} "
                f"of {old['ordinary']['n']}" for key, old in result["before_transfer"].items()),
              *(f"  At first capture, {row['fast']} and {row['slow']} shared all {row['features']} features. "
                f"Any common estimate required at least {row['minimum_worst_error_pct']:.2f}% error on one."
                for row in result["before_transfer"]["divide_controls"]["identical_features"]),
              "", f"Same {pair['n']} long development inputs on Milan and Sapphire Rapids",
              f"One prediction within 30% on both processors for {pair['both_within_30pct']}/{pair['n']} inputs.",
              f"No common prediction can meet 20% for {pair['incompatible_20pct']}/{pair['n']} inputs.",
              "", "Stable 20% counts estimates within 20% when every native run took at least 20 ms",
              "and the native range was at most 10% of the median. This checks one estimate per input.",
              "Work only gives the count within 30% using instructions and REP bytes.",
              "Long runs shows ordinary estimates within 30% for native medians of at least 100 ms.",
              "", "Native judge decisions on GCE Milan"]
    votes = result["native_verdicts"]["ordinary"]
    before = result["before_verdicts"]["combined"]
    lines.append(f"Previous counter version matched {before['correct']}/{before['n']} unanimous requests.")
    requests = votes["combined"]
    limits = votes["distinct_cpu_limits"]
    lines.append(f"{requests['correct']}/{requests['n']} unanimous requests matched, "
                 f"{requests['split']} split excluded")
    lines.append(f"{limits['n']} distinct unanimous CPU limits, {limits['false_pass']} missed timeouts, "
                 f"{limits['false_timeout']} false timeouts")
    pooled = votes["six_trials"]
    votes = pooled["requests"]["unanimous"]
    limits = pooled["distinct_cpu_limits"]
    lines.append(f"Combined replay including revisited panels, {pooled['inputs']} inputs, "
                 f"{votes['correct']}/{votes['n']} unanimous requests matched, "
                 f"{pooled['requests']['split_cells']} split excluded")
    lines.append(f"{limits['n']} distinct unanimous CPU limits, {limits['false_pass']} missed timeouts, "
                 f"{limits['false_timeout']} false timeouts")
    distance = limits["distance_to_limit_pct"]
    close = sum((Counter(distance[edge]) for edge in ("5", "10", "20")), Counter())
    lines.append(f"Among {close['n']} estimates within 20% of the limit, "
                 f"{close['false_pass']} missed and {close['false_timeout']} false timeouts.")
    minimum = limits["scale_bounds"]["min_errors"]
    if minimum:
        lines.append(f"Any common multiplier leaves at least {minimum} errors on these limits.")
    work = result["native_verdicts"]["work"]["six_trials"]["distinct_cpu_limits"]
    lines.append(f"With only startup, instructions and REP bytes, every nonnegative price table misses "
                 f"at least {work['nonnegative_prices']['forced_misses']} of these limits.")
    timing = result["timing_bounds"]
    misses = timing["any_reading"]
    lines.append(f"Of {timing['n']} stable Milan inputs, any nonnegative table on these {timing['features']} "
                 f"terms misses at least {timing['median']['20']['forced_misses']} medians at 20% and "
                 f"at least {misses['20']['forced_misses']} even allowing each full native range.")
    lines.append(f"At 30% the exact minimum is {timing['median']['30']['minimum_misses']} against medians "
                 f"and {misses['30']['minimum_misses']} allowing any time in each native range.")
    proof = result["nonnegative_margin"]
    lines.append(f"No nonnegative prices on these {proof['features']} terms can classify all "
                 f"{proof['n']} with {proof['impossible_margin_bps'] / 100:.2f}% margin.")
    repeated = result["replay_margin"]
    lines.append(f"Across {repeated['runs']} runs per decision, the same proof rules out a "
                 f"{repeated['impossible_margin_bps'] / 100:.2f}% margin on those {repeated['n']} decisions.")
    matches = sum(result[key]["compiler_check"]["matching_work"]
                  for key in ("limit_stability", "additional_stability"))
    lines.append(f"Both pinned builds produced identical raw counts on {matches} fixed-layout inputs.")
    for key, label in (("single_thread", "single-threaded"), ("multithread", "multithreaded")):
        repeat = result["cross_cpu"][key]
        lines.append(f"Repeat on another logical CPU, {repeat['estimate_changed']}/{repeat['n']} {label} "
                     f"estimates changed, largest difference {repeat['max_pct']:.3f}%")
    for key, label in (("limit_stability", "Original inputs"), ("additional_stability", "Later inputs")):
        repeats = result[key]["all"]
        votes = repeats["distinct_cpu_limits"]
        lines.append(f"{label}, {repeats['runs']} repeats including ASLR, "
                     f"{repeats['same_estimate']}/{repeats['n']} identical estimates, "
                     f"{votes['flips']}/{votes['n']} unanimous CPU decisions changed")
    replay = result["ordinary_worker"]
    deadlines = replay["deadlines"]
    votes = deadlines["distinct_cpu_limits"]
    workers = deadlines["worker_limits"]
    correct = workers["n"] - workers["false_pass"] - workers["false_timeout"]
    near = sum((Counter(workers["distance_to_limit_pct"][edge]) for edge in ("5", "10", "20")), Counter())
    lines += ["", f"Packaged Aonohako worker, {correct}/{workers['n']} unanimous CPU decisions correct, "
              f"{workers['false_pass']} missed timeouts, {workers['false_timeout']} false timeouts",
              f"Within 20% of the limit, {near['false_pass'] + near['false_timeout']}/{near['n']} errors"]
    timed = replay["seeded"]["worker"]
    lines += [f"Ordinary Aonohako replay with ASLR, {deadlines['same_estimate']}/{deadlines['n']} "
              f"estimates identical to direct runs, {votes['flips']}/{votes['n']} unanimous CPU decisions changed",
              f"Same replay on four seeds, {timed['within_30pct']}/{timed['n']} within 30% of Milan, "
              f"median error {timed['median_pct']:.2f}%, p95 {timed['p95_pct']:.2f}%"]
    extra = result["transfer_worker"]
    statuses = extra["statuses"]
    lines += ["", f"Additional worker replays, {statuses[contest.AC]} accepted, "
              f"{statuses[contest.WA]} wrong answer",
              "Milan CPU reference             Within 30%    Median      p95    Max direct / HTTP change"]
    for key, label in (("order-holdout", "Inversions, wait4"), ("relaxation-holdout", "Dijkstra, wait4"),
                       ("radix-holdout", "Radix, wait_rusage"), ("milan-transfer", "Mixed, wait_rusage"),
                       ("capacity-holdout", "Capacity, wait4"), ("layout-holdout", "Layouts, wait4"),
                       ("clock-holdout", "Reference clock, wait4"), ("shape-holdout", "Size and shape, wait4"),
                       ("inventory-holdout", "Coin inventories, wait4"), ("size-holdout", "Sizes and stores, wait4"),
                       ("width-holdout", "Widths and reuse, wait4")):
        group = extra["panels"][key]
        row = group["worker"]
        count = f"{row['within_30pct']}/{row['n']}"
        lines.append(f"{label:<30} {count:>10} {row['median_pct']:>8.2f}% {row['p95_pct']:>7.2f}%"
                     f" {group['max_change_pct']:>26.2f}%")
    original = result["second_transfer_worker"]["new_inputs"]["all"]["worker"]
    lines += ["", f"First 35 new inputs, {original['both_within_30pct']}/35 within 30% on both boots "
              "at first exposure", "Current worker on those inputs, within 30% of each median",
              "Executable history                 First boot  Repeat boot   Both boots"]
    for key, label in (("all", "All"), ("known_binaries", "Previously seen"), ("new_binaries", "New")):
        group = extra["new_inputs"][key]
        row = group["worker"]
        title = f"{label} ({group['binaries']} binaries)"
        hits = (row["first"]["within_30pct"], row["repeat"]["within_30pct"], row["both_within_30pct"])
        lines.append(f"{title:<32}" + "".join(f"{n:>10}/{row['first']['n']}" for n in hits))
    group = extra["additional_inputs"]["all"]
    initial = result["third_transfer_worker"]["additional_inputs"]["all"]["worker"]
    lines += ["", f"Additional wait4 inputs, {group['inputs']} inputs and {group['binaries']} known executables",
              "Worker estimates within tolerance of both native medians",
              "Tolerance          First exposure        Current replay     Gained  Lost  Affected binaries  Inputs"]
    for pct in (10, 20, 30):
        key = f"both_within_{pct}pct"
        n = group["worker"]["first"]["n"]
        change = result["transfer_transitions"][str(pct)]
        lines.append(f"{pct:>8}%{initial[key]:>20}/{n}{group['worker'][key]:>18}/{n}"
                     f"{change['gained']:>10}{change['lost']:>6}{change['binaries']:>19}{change['inputs']:>8}")
    lines += ["Worker estimates within 30% of each native median",
              "Input panel                        First boot  Repeat boot   Both boots"]
    for key, details in extra["additional_inputs"].items():
        row = details["worker"]
        hits = (row["first"]["within_30pct"], row["repeat"]["within_30pct"], row["both_within_30pct"])
        lines.append(f"{key:<32}" + "".join(f"{n:>10}/{row['first']['n']}" for n in hits))
    new = group["worker"]
    coverage = new["within_30pct_by_input"]
    lines += [f"At 30% on both boots, every tested executable matched on {coverage['all_executables']} "
              f"inputs, some on {coverage['mixed']}, none on {coverage['none']}",
              f"Giving each distinct input equal weight, {coverage['equal_input_pct']:.2f}% within 30%"]
    for margin in (10, 20):
        limits = new[f"hypothetical_{margin}pct_limits"]
        lines.append(f"Hypothetical limits at {margin}% margins, {limits['both_correct']}/"
                     f"{limits['stable_inputs']} stable pairs correct at both limits, "
                     f"{limits['false_pass']} missed timeouts, {limits['false_timeout']} false timeouts")
    shared = new["hypothetical_shared_limit"]
    if shared:
        both = shared["both"]
        lines.append(f"One hypothetical {shared['limit_ms']} ms limit chosen to expose the most errors on boot one, "
                     f"{both['false_pass']} missed timeouts and {both['false_timeout']} false timeouts "
                     f"among {both['n']} pairs unanimous across both boots")
    bounds = result["launch_bounds"]["worker"]["all"]
    charges = bounds["30"]
    lines += [f"Changing only the launch charge can cover at most {charges['maximum']}/{bounds['n']} "
              f"within 30% on both boots. The frozen model covers {charges['frozen']}.",
              f"Even changing all 22 nonnegative prices forces at least {charges['all_prices_forced_misses']} misses."]
    monotone = result["launch_bounds"]["worker"]["monotone"]
    lines += ["", f"Recalibrating the single worker estimate after seeing {monotone['n']} native pairs",
              "Maximum coverage on both boots with an arbitrary nondecreasing correction",
              "Tolerance      Original      Corrected      Keeping every unanimous decision on every pass"]
    for pct in ("10", "20", "30"):
        row = monotone[pct]
        lines.append(f"{pct:>8}%{row['frozen']:>14}{row['maximum']:>15}{row['constrained_maximum']:>23}")
    anchors = result["anchor_worker"]
    lines += ["", f"{anchors['pairs']} other combinations of known solvers and inputs, frozen first estimate",
              "Within 20% on both Milan boots for each timing source"]
    for key, label in (("worker", "Native worker"), ("standalone", "Standalone wait4"), ("both", "Both sources")):
        check = anchors["first"][key]
        lines.append(f"{label}, {check['within_pct']['20']}/{check['pairs']}")
    bounds = anchors["timing_boundaries"]
    lines.append(f"All worker times exceed all standalone times on {bounds['worker_higher']}/{bounds['pairs']} pairs")
    snapshots = result["snapshot_worker"]
    first = snapshots["first"]
    lines += ["", f"Different connectivity solver on known inputs, single Milan boot, "
              f"{first['within_pct']['30']}/{first['n']} within 30%, "
              f"{first['correct']}/{first['ordered']} separated pairs ordered correctly",
              f"At a hypothetical 64 ms, {first['hypothetical_64ms_false_timeouts']} false timeouts "
              f"on {first['n']} native finishes. Across {snapshots['runs']} worker runs, "
              f"maximum estimate range {snapshots['max_change_pct']:.3f}% of the first estimate."]
    alternate = result["alternate_answer"]
    runs = alternate["runs"]
    counts = ", ".join(f"{r['unanimous']['correct']}/{r['unanimous']['n']}" for r in runs)
    lines += ["", f"Different judge answer on {alternate['pairs']} known pairs, "
              f"same deadline requests replayed with real worker verdicts, {counts} correct."]
    exits = result["nonzero_worker"]
    trials = exits["native_trials"]
    lines += ["", f"Correct output followed by exit 1, {exits['refused_predictions']} predictions withheld "
              f"on {exits['correct_output_exit_1']} worker executions.",
              f"Separate {exits['native_limit_ms']} ms native trials, {trials['Runtime Error']} runtime errors "
              f"and {trials['Time Limit Exceeded']} timeouts."]
    for key, label in (("cutoff_worker", "New edit-distance inputs"),
                       ("recombined_worker", "Recombined known inputs and executables")):
        cutoff = result[key]
        limits = cutoff["worker"]["limits"]
        repeated = cutoff["worker_repeats"]["distinct_cpu_limits"]
        correct = limits["n"] - limits["false_pass"] - limits["false_timeout"]
        lines += ["", f"{label}, {correct}/{limits['n']} unanimous native CPU decisions correct, "
                  f"{limits['split']} split, {limits['false_pass']} missed timeouts, "
                  f"{limits['false_timeout']} false timeouts",
                  f"Across {cutoff['worker_repeats']['runs']} worker runs, "
                  f"{repeated['flips']} unanimous CPU decisions changed"]
    combined = result["combined_worker"]
    current = combined["per_run"][0]
    correct = current["n"] - current["false_pass"] - current["false_timeout"]
    lines += ["", f"All registered Milan limits on {combined['pairs']} pairs, "
              f"{correct}/{current['n']} unanimous CPU decisions correct on the first pass, "
              f"{current['native_timeouts']} native timeouts, {combined['split_limits']} split limits",
              f"Across {len(combined['per_run'])} worker passes, {combined['flips']} unanimous decisions changed"]
    close = result["close_worker"]
    lines.append(f"Repeated {close['pairs']} close decisions on the same native labels")
    for mode in ("direct", "automatic"):
        check = close[mode]
        lines.append(f"{mode} measurements, {check['errors']} errors on {check['measurements']} requests, "
                     f"smallest slack {check['min_slack_ns']:,} ns")
    tolerance = combined["deadline_sensitivity"]
    if tolerance["min_shift_ns"] is not None and tolerance["max_shift_ns"] is not None:
        if tolerance["feasible"]:
            lines.append(f"Common shift matching every unanimous CPU decision on every pass, "
                         f"{tolerance['min_shift_ns']:+,} to {tolerance['max_shift_ns']:+,} ns inclusive.")
        else:
            lines.append("No common shift can match every unanimous CPU decision on every pass.")
    for pct in ("1", "5", "10"):
        risks = tolerance["at_risk_pct"][pct]
        lines.append(f"Allow ±{pct}% per estimate. At risk on at least one pass, "
                     f"{risks['finish']} finishes and {risks['timeout']} timeouts.")
    coverage = combined["coverage"]
    limits = coverage["limits"]
    lines.append(f"{limits['pairs']} pairs had a unanimous limit, {limits['two_sided']} had both a timeout "
                 f"and a finish, {coverage['split_only']} had only split votes.")
    held = coverage["native_pairs"]
    lines.append(f"Separate CPU samples on both boots for {held} pairs. Both medians matched "
                 f"{coverage['both_medians_match']}/{coverage['native_limits']['unanimous']} unanimous limits.")
    lines.append("Distance from limit     Near estimate     Near both native medians     Timing accuracy on both")
    lines.append("                         agreed / split        agreed / split           implied / observed")
    for pct in ("10", "20", "30"):
        a = coverage["near_prediction"][pct]
        b = coverage["near_native"][pct]
        timing = coverage["timing"][pct]
        lines.append(f"Within {pct}%{a['unanimous']:>21} / {a['split']:<4}{b['unanimous']:>18} / {b['split']:<4}"
                     f"{timing['implied']:>18} / {timing['within']} of {held}")
    lines.append("Implied counts pairs where every estimate matching the unanimous limits meets the timing tolerance.")
    local = result["local_crossover"]
    lines += ["", "Separate local worker comparison against fresh native runs",
              "First estimate vs local native CPU   Within 30%       Median       p95   CPU cost   HTTP cost"]
    for key, label in (("all", "All"), ("below_10ms", "Milan median < 10 ms"),
                       ("at_least_10ms", "Milan median >= 10 ms")):
        details = local[key]
        timing = details["timing"]
        counts = details["costs"]
        hits = f"{timing['within_30pct']}/{timing['n']}"
        lines.append(f"{label:<35} {hits:>10} {timing['median_pct']:>11.2f}% {timing['p95_pct']:>8.2f}% "
                     f"{counts['cpu']['ratio']:>9.2f}x {counts['http']['ratio']:>9.2f}x")
    outcomes = local["all"]["verdicts"]
    agreed = outcomes["unanimous"]
    lines.append(f"At actual local CPU limits around the median, {agreed['correct']}/{agreed['n']} unanimous "
                 f"decisions correct, {agreed['missed_timeouts']} missed timeouts, "
                 f"{agreed['false_timeouts']} false timeouts, {outcomes['split_cells']} split")
    clocks = local["all"]["reference_checks"]
    for label, report in (("Milan", combined), ("Local", clocks)):
        groups = report["by_development_band"]
        side = groups["one_side"]
        total = side["n"] + groups["straddles"]["n"]
        lines.append(f"{label}, {side['n']}/{total} limits on one side of the development band, "
                     f"{side['false_pass']} missed and {side['false_timeout']} false timeouts in that subset")
    lines.append(f"Local / first Milan CPU median ratio across inputs, {clocks['local_over_milan_median']:.2f}x. "
                 f"Both Milan medians also miss {clocks['errors_shared_by_estimate_and_both_milan_medians']} "
                 f"of the errors above. Any common multiplier leaves at least "
                 f"{clocks['scale_bounds']['min_errors']} errors.")
    native = result["native_clocks"]["all"]
    lines.append(f"Separate native clock study, median worker minus direct "
                 f"{native['worker_over_direct']['median_delta_ms']:.3f} ms, "
                 f"setarch inside minus outside wait4 {native['setarch_over_fixed']['median_delta_ms']:.3f} ms. "
                 f"Matching launch boundaries, median local / first Milan "
                 f"{native['matched_over_milan']['median_ratio']:.2f}x.")
    scale = local["prior_local_scale"]
    prior = scale["verdicts"]["unanimous"]
    lines.append(f"With a single factor of {scale['factor']:.3f}x from 48 older inputs, "
                 f"{prior['correct']}/{prior['n']} correct, {prior['missed_timeouts']} missed timeouts, "
                 f"{prior['false_timeouts']} false timeouts")
    lines += implementation_lines(
        result["solver_pairs"], "Six new local C++ and Rust solver pairs at four sizes",
        (("algorithms", "Rust / C++ on identical data"), ("growth", "Adjacent sizes with different seeds")), 9)
    lines += implementation_lines(
        result["solver_matrix"], "Both algorithms in each language, new seeds on 24 local inputs",
        (("algorithms", "Same toolchain, B / A"), ("toolchains", "Same algorithm, Rust / C++"),
         ("growth", "Adjacent sizes with a fixed seed per task")), 6)
    lines += ["", *device_study.brief(result["device"])]
    pages = result["page_policy"]
    lines += ["", "Process page settings on one local host, diagnostic only",
              f"{pages['identical']}/{pages['cases']} inputs had identical counters across both settings.",
              f"No single estimate fits both native CPU medians within 30% for {pages['separated']} of these, "
              f"or even the closest pair of runs for {pages['separated_ranges']}."]
    paired = result["paired_languages"]
    lines.extend(["", "Four development problems, Rust / C++ on identical inputs on the local worker"])
    for key, label in (("ordinary", "Ordinary"), ("work", "Work only")):
        order = paired["common_order"][key]
        lines.append(f"{label}, {order['correct_stable']}/{order['stable']} stable orders correct on both CPUs, "
                     f"{order['within_factor_1_3']}/{order['n']} ratios within a factor of 1.3.")
    for name, run in paired["runs"].items():
        milan = run["milan_original"]
        local = run["local_by_pair"]
        lines.append(f"{name}, within 30% on the original pairs, {milan['within_30pct']}/{milan['n']} on Milan "
                     f"and {local['original']['within_30pct']}/{local['original']['n']} locally. "
                     f"Recombined pairs have local references only, "
                     f"{local['recombined']['within_30pct']}/{local['recombined']['n']}.")
    atlas = result["atlas_worker"]
    initial = result["first_atlas_worker"]["additional"]["ordinary"]
    lines += ["", "Atlas worker, known solvers on additional inputs only",
              f"First client on this set, {initial['within_30pct']}/{initial['n']} within 30%",
              "Current client replay"]
    for key, label in (("additional", "All new pairs"), ("median_at_least_20ms", "Median >= 20 ms"),
                       ("long", "Median >= 100 ms")):
        group = atlas[key]
        times = group["ordinary"]
        screen = group["reference_screen"]
        lines.append(f"{label:<20} {len(group['problems'])} problems, "
                     f"{times['within_30pct']}/{times['n']} within 30%, "
                     f"{screen['native_gates_and_within_20pct']}/{screen['native_gates']} "
                     f"within 20% after the native duration and spread checks")
    curve = atlas["scaling"]["fresh"]
    distinct = atlas["scaling"]["single_inputs_disjoint_from_training"]
    lines.append(f"Adjacent new sizes, {curve['within_30pct']}/{curve['n']} CPU time ratios within 30%, "
                 f"{curve['correct_order']}/{curve['stable_order']} separated pairs in order")
    lines.append(f"Problems, sources and binaries outside training, "
                 f"{distinct['within_30pct']}/{distinct['n']} individual times within 30%")
    pair = atlas["repeated_native"]["all"]
    both = pair["within_30pct"]
    lines.append(f"Same request measured twice, {both['both']}/{pair['n']} within 30% of both native medians, "
                 f"{both['incompatible']} with disjoint 30% intervals")
    paths = result["workspace_paths"]
    lines.append(f"Worker paths, {paths['launches']} runs, maximum spread {paths['max_pct']:.2f}% across lengths, "
                 f"{paths['same_width_max_pct']:.2f}% within a length")
    layout = result["solver_layout"]
    lines.append(f"Address layout, {layout['launches']} launches, maximum plain spread "
                 f"{layout['fixed']['plain']['max_pct']:.2f}% fixed and "
                 f"{layout['random']['plain']['max_pct']:.2f}% randomized")
    phase = result["phase_stability"]
    rotated = result["phase_rotation"]
    lines += ["", "Branch sampling, worst estimated CPU span across starts"]
    for arm in ("before", "current"):
        spans = phase[arm]["all"]
        votes = phase[arm]["deadlines"]["distinct_cpu_limits"]
        lines.append(f"{arm:<8} {spans['pct_of_zero_added']['maximum']:.2f}% across environments, "
                     f"{votes['flips']}/{votes['n']} unanimous CPU decisions changed, "
                     f"{rotated['extra_worst'][arm]:.2f}% across rotations at the additional lengths")
    lines += ["", "Local assembly controls, same prices for both clients"]
    for study, label in LOCAL_CONTROLS:
        key = "local_" + study.__name__.split(".")[-1]
        group = result[key]
        lines.append(f"{label:<25} {group['before']['within_30']} to {group['current']['within_30']} "
                     f"of {group['inputs']} within 30%, {group['current']['within_20']} within 20%")
    spacing = result["local_comparison_spacing"]["worst_ratios"]
    lines.append(f"Largest same-work spacing ratio across 12 groups was {spacing['native']:.3f}× native, "
                 f"{spacing['before']:.3f}× before and {spacing['current']:.3f}× current")
    probes = result["vector_host"]["panels"]["all"]
    lines += ["", f"Same vector inputs under three placements, {probes['incompatible_30pct']}/{probes['n']} "
              "cannot meet 30% on both idle and shared physical cores"]
    for place, scores in result["vector_host"]["predictions"]["all"].items():
        row = scores["current"]
        lines.append(f"{place:<25} {scores['before']['within_30']} to {row['within_30']} of {row['n']} "
                     f"within 30%, median error {row['median_pct']:.2f}%")
    lines += ["", "Local Aonohako reference collections, every repetition within 20% of the native median"]
    for key, group in result["local_reference"].items():
        lines.append(f"{key:<25} {group['within_20pct']:>2}/{group['n']} within 20%    "
                     f"{group['native_gates']:>2}/{group['n']} meet native duration and spread thresholds    "
                     f"{group['numeric_gates']}/{group['n']} meet all numeric thresholds")
    lines += ["", "Actual CPU limits on local EPYC 7B12 using the Milan prices"]
    for key in ("local_worker", "local_worker_cpu1"):
        local = result[key]
        for run in ("first", "repeat"):
            test = local[run]["ordinary"]
            decisions = test["unanimous"]
            lines.append(f"CPU {local['cpu']} {run:<6}    {test['timing']['within_30pct']}/{local[run]['n']} "
                         f"within 30%, {decisions['n']} unanimous limits, {decisions['false_pass']} missed "
                         f"and {decisions['false_timeout']} false timeouts, {test['split']} split. "
                         f"At least {test['scale_bounds']['unanimous']['min_errors']} errors "
                         "for any common multiplier.")
    lines += ["", "Local CPU cost from sums of per-input medians"]
    for key in ("expanded-plain", "expanded-cost", "revised-cost"):
        panel = result["cost"][key]
        mode = "live" if panel["clock"] else "plain"
        lines.append(f"{mode:5} {panel['n']:>3} inputs    {panel['v15_over_native']:.3f}x native"
                     f"    {panel['v15_over_v14']:.3f}x v14    {panel['faster']} faster than v14"
                     f"    median ratio {panel['per_case_median']:.3f}x")
    lines += ["", "Matched v15 live publication timings"]
    for key in ("solvers", "expanded"):
        stats = result["publication_cost"][key]
        cpu, wall = stats["all"]["cpu"], stats["all"]["wall"]
        checks = stats["counters"]
        lines.append(f"{cpu['n']:>3} inputs    {cpu['ratio']:.3f}x prior CPU    {wall['ratio']:.3f}x elapsed"
                     f"    {cpu['faster']} faster    {checks['mismatched_pairs']}/{checks['pairs']} "
                     "pairs with differing counters")
        single = stats["single_thread"]
        if single["cpu"] is None:
            lines.append(f"    Single-thread comparison unavailable, {single['changed']}/{single['n']} changed")
        else:
            lines.append(f"    {single['n']} single-thread inputs with identical counters    "
                         f"{single['cpu']['ratio']:.3f}x prior CPU    {single['wall']['ratio']:.3f}x elapsed"
                         f"    median paired CPU ratio {single['cpu']['median_case_paired_ratio']:.3f}x")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--brief", action="store_true", help="print a short comparison table")
    mode.add_argument("--nested-problems", action="store_true",
                      help="only evaluate problem folds including fresh penalty selection per fold")
    args = parser.parse_args()
    if args.nested_problems:
        original, current, *_ = revision.validate(revision.read())
        anchors = model.calibration_walks(model.read_model()["engine"])
        result = nested_folds(original, current, anchors, by_problem=True)
    else:
        result = summary()
    print(brief(result) if args.brief else json.dumps(result, indent=2, allow_nan=False))
