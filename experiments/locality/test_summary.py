"""Check verdict denominators, equality and the limits of the development band."""
from unittest import TestCase, mock

from experiments.locality import __main__ as study, contest


class Summary(TestCase):
    def test_fixed_local_control_archives(self):
        # Include the raw native times, order, binaries, both clients and
        # every count. Replaying the rounded score cannot detect a changed
        # timing when its median and the number within tolerance stay put.
        digests = {panel.ARCHIVE.name: study.model.fingerprint(study.revision.read(panel.ARCHIVE))
                   for panel, _ in study.LOCAL_CONTROLS}
        self.assertEqual(len(digests), 63)
        self.assertEqual(study.model.fingerprint(digests),
                         "31f06460844d899522a742dc8a30568dea3827913f13935bdcbcd0529474ca50")

    def test_deadline_lower_bound_counts_each_distinct_decision_once(self):
        from experiments.locality.test_working_set import synthetic_run

        # Two times as many instructions but only twice the allowed time.
        # If the smaller job finishes, any common nonnegative rate and
        # launch charge must let the larger job finish too, even on a tie.
        def sample(name, instructions, limit, statuses):
            row = synthetic_run(dict(case=name, binary_sha256=name, input_sha256="in"))
            row.update(instructions=instructions, limits=[])
            votes = []
            for i, status in enumerate(statuses):
                cell = dict(cell=f"{name}-{i}", limit_ms=limit)
                row["limits"].append(cell)
                votes.append(dict(cell, predicted_ns=1, native={status: 6}))
            return row, votes

        ac, wa, tle = study.contest.AC, study.contest.WA, study.contest.TLE
        small = 2**60
        jobs = [sample("done", small, 12, (ac, wa)), sample("timeout", 2 * small, 24, (tle,)),
                sample("other", small, 15, (tle,)), sample("split", small, 1, (ac, tle))]

        def bounds(work):
            return contest.distinct_limits([r for r, _ in work], [c for _, cells in work for c in cells],
                                         price_keys=("launch", "instructions"))["nonnegative_prices"]

        self.assertEqual(bounds(jobs)["n"], 3)
        self.assertEqual(bounds(jobs)["forced_misses"], 1)
        self.assertEqual(bounds(jobs[:2])["chains"], [["timeout-0", "done-0"]])
        jobs[1][0]["instructions"] += 1
        self.assertEqual(bounds(jobs[:2])["forced_misses"], 0)

    def test_ordinary_price_bound_uses_both_shared_prices(self):
        from experiments.locality.test_working_set import synthetic_run

        frozen = study.model.read_model()
        for fast, slow, conflicts in (({}, {"write_evictions": 1}, 0),
                                      ({}, {"load_delay_x4": 1}, 0),
                                      ({"load_delay_x4": 1}, {"pressure_x128": 32}, 1)):
            # A delay and its equivalent pressure share one price. Only
            # independent raw prices can distinguish the final pair.
            rows = []
            for name, ms, counts in (("fast", 100, fast), ("slow", 200, slow)):
                row = synthetic_run(dict(case=name, binary_sha256="elf", input_sha256=name))
                row["activity"].update(blocks=1, **counts)
                rows.append(dict(row, problem="same", language="CPP20", gce_samples_ns=[ms * 1_000_000] * 3))
            times = study.validation.times(rows, {"ordinary": frozen})
            summary = study.timing(rows, times, frozen)
            with self.subTest(fast=fast, slow=slow):
                self.assertEqual(summary["fixed_price_forced_misses_30pct_or_10ms"],
                                 dict(work=1, ordinary=conflicts, all_fields=0))

    def test_one_multiplier_cannot_split_equal_limit_to_estimate_ratios(self):
        # At the threshold both finish. Above it both time out.
        tied = [(2_000_000, 1, True), (6_000_000, 3, False)]
        for group in (tied, tied[::-1]):
            self.assertEqual(contest.scale_bounds(group),
                             dict(min_errors=1, min_false_timeouts_without_misses=1,
                                  min_misses_without_false_timeouts=1))
        # A narrow but nonempty interval must survive rounding of ratios.
        self.assertEqual(contest.scale_bounds([(2**60, 1, False), (2**60 + 1, 1, True)])["min_errors"], 0)
        for timeout in (False, True):
            self.assertEqual(contest.scale_bounds([(500_000, 4, timeout)])["min_errors"], 0)
        self.assertEqual(contest.scale_bounds([])["min_errors"], 0)

    def test_multiplier_bounds_match_all_decisions_at_every_threshold(self):
        from fractions import Fraction
        from itertools import product
        # Test every combination of outcomes including all AC or all TLE.
        for actual in product((True, False), repeat=4):
            sample = list(zip([2, 4, 5, 4], [1, 2, 1, 4], actual))
            boundaries = {Fraction(ms * 1_000_000, ns) for ns, ms, _ in sample}
            totals = [study.model.verdict_errors([(late, factor * ns > ms * 1_000_000)
                                                  for ns, ms, late in sample])
                      for factor in boundaries | {max(boundaries) + 1}]
            pairs = [(row["false_pass"], row["false_timeout"]) for row in totals]
            self.assertEqual(contest.scale_bounds(sample),
                             dict(min_errors=min(a + b for a, b in pairs),
                                  min_false_timeouts_without_misses=min(b for a, b in pairs if not a),
                                  min_misses_without_false_timeouts=min(a for a, b in pairs if not b)))

    def test_previous_counters_had_two_disjoint_conflicts_for_any_nonnegative_prices(self):
        # These case names appear only in the counterexamples. The 13
        # distinct CPU decisions hold across all six native replies each.
        prior = study.revision.validate(study.revision.read())[3]
        later = study.transfer_limits.validate(study.revision.read(study.transfer_limits.ARCHIVE))
        prior, later = study.before_deadlines(prior, later)
        cases = {r["case"]: r for r in prior + later}
        seen = set()

        def readings(case, limit, status):
            row = cases[case]
            key = (row["binary_sha256"], row["input_sha256"], limit)
            self.assertNotIn(key, seen)
            seen.add(key)
            test, = [t for t in row["limits"] if t["limit_ms"] == limit]
            self.assertEqual(len(test["trials"]), 6)
            for trial in test["trials"]:
                self.assertEqual(trial["status"], status)
                if status == study.contest.TLE:
                    self.assertIn(trial["verdict_source"], ("cpu_time", "cpu_time_final"))
            return study.model.features(row)

        ac, wa, tle = study.contest.AC, study.contest.WA, study.contest.TLE

        def conflict(late, completed):
            exceeded = [(w, readings(case, ms, tle)) for w, case, ms in late]
            terms = [(w, readings(case, ms, verdict)) for w, case, ms, verdict in completed]
            target = exceeded[0][1]
            inputs = set(study.model.KEYS) | set(study.model.native.REP_LOCALITY) | set(study.model.native.REP_ENTRIES)
            self.assertTrue(inputs <= target.keys())
            # A nonnegative dot product preserves each componentwise
            # inequality, even with ±1% variation in each feature. Every
            # timeout requires a strict overrun before rounding. Fitting
            # all finishes would force at least one timeout to fit too.
            for key in target:
                self.assertLessEqual(101 * sum(w * r[key] for w, r in exceeded),
                                     99 * sum(w * r[key] for w, r in terms), key)
            self.assertLessEqual(sum(w * ms for w, _, ms, _ in completed), sum(w * ms for w, _, ms in late))

        # A wrong answer which finished in time bounds the CPU charge too.
        conflict([(6, "range_min-reference", 36), (17, "inversions-reference", 40)],
                 [(24, "inversions-a-wrong", 31, wa), (2, "dc-shuffled-rebuild", 64, ac),
                  (1, "range_min-a-wrong", 23, wa)])
        conflict([(4, "shortest_paths-b-fast", 30), (2, "shortest_paths-b-wrong", 27),
                  (1, "20011-block2048", 22), (1, "3610093-amount-first", 48)],
                 [(3, "range_min-a-fast", 21, ac), (1, "range_min-b-fast", 29, ac),
                  (4, "2130071-coin-first", 14, ac), (3, "dc-ordered-rebuild", 32, ac)])
        self.assertEqual(len(seen), 13)
        before = study.verdicts(prior, later, {"ordinary": study.model.read_model()})["ordinary"]
        self.assertEqual(before["combined"]["correct"], 153)
        limits = before["distinct_cpu_limits"]
        self.assertEqual((limits["n"], limits["false_pass"], limits["false_timeout"]), (136, 2, 7))

    def test_time_equal_to_limit_passes_at_both_edges(self):
        frozen = {"training": {"p95_error_factor_x1000": 2000}}
        # The band is [1 ms, 4 ms]. It straddles 1 and 2, but fits at 4.
        result = contest.band_counts([(2_000_000, ms, False) for ms in (1, 2, 4)], frozen)
        self.assertEqual(result["one_side"], dict(n=1, native_timeouts=0, false_pass=0, false_timeout=0))
        self.assertEqual(result["straddles"], dict(n=2, native_timeouts=0, false_pass=0, false_timeout=1))

    def test_distance_to_deadline_uses_numerical_limit_and_includes_edges(self):
        samples = [(100_000_000 + delta, 100, False)
                   for delta in (0, 5_000_000, -5_000_001, -10_000_000, -20_000_000, 30_000_000, 30_000_001)]
        buckets = study.model.deadline_distances(samples)
        self.assertEqual([v["n"] for v in buckets.values()], [2, 2, 1, 1, 1])
        self.assertEqual(buckets["5"]["false_timeout"], 1)
        self.assertEqual(buckets["10"]["false_timeout"], 0)

    def test_previous_unanimous_request_and_distinct_cpu_limit_bands(self):
        prior = study.revision.validate(study.revision.read())[3]
        later = study.transfer_limits.validate(study.revision.read(study.transfer_limits.ARCHIVE))
        prior, later = study.before_deadlines(prior, later)
        ordinary = study.verdicts(prior, later, {"ordinary": study.model.read_model()})["ordinary"]
        observed = ordinary["unanimous_by_development_band"]
        self.assertEqual(observed["one_side"], dict(n=115, native_timeouts=13, false_pass=0, false_timeout=0))
        self.assertEqual(observed["straddles"], dict(n=47, native_timeouts=18, false_pass=2, false_timeout=7))
        distinct = ordinary["distinct_cpu_limits"]
        bands = distinct["by_development_band"]
        self.assertEqual(bands["one_side"], dict(n=89, native_timeouts=13, false_pass=0, false_timeout=0))
        self.assertEqual(bands["straddles"], observed["straddles"])
        self.assertEqual(distinct["split"], 1)
        self.assertEqual(distinct["scale_bounds"],
                         dict(min_errors=7, min_false_timeouts_without_misses=8,
                              min_misses_without_false_timeouts=17))
        errors = distinct["mistakes"]
        self.assertEqual(len(errors), 9)
        self.assertEqual(sum(e["native_timeout"] for e in errors), 2)
        self.assertTrue(all(e["native_timeout"] == (e["difference_ns"] <= 0) for e in errors))
        self.assertIn(dict(cells=["shortest_paths-b-fast-low"], native_timeout=True, limit_ms=30,
                           predicted_ns=29_528_172, difference_ns=-471_828), errors)
        for key in ("n", "native_timeouts", "false_pass", "false_timeout"):
            self.assertEqual(sum(group[key] for group in bands.values()), distinct[key])

    def test_group_coverage_separates_problem_sizes_languages_and_half_ns_ties(self):
        def row(problem, lang):
            return dict(problem=problem, language=lang, gce_samples_ns=[12, 13])

        rows = [row("x", "A")] * 3 + [row("x", "B"), row("y", "A"), row("z", "B")]
        # A 12.5 ns median gives the inclusive 20% interval [10, 15].
        result = study.coverage_by_group(rows, [10, 15, 16, 9, 11, 20])
        stats = result["20"]
        self.assertEqual((stats["n"], stats["within"], stats["problems"]), (6, 3, 3))
        self.assertEqual(stats["languages"], {"A": dict(n=4, within=3), "B": dict(n=2, within=0)})
        self.assertEqual((stats["equal_language_pct"], stats["equal_problem_pct"]), (37.5, 50))
        self.assertEqual((stats["all_within"], stats["below_half"]), (1, 1))
        self.assertEqual(stats["by_problem_languages"]["A+B"]["equal_problem_pct"], 50)
        self.assertEqual(result["30"]["within"], 5)
        missing = [*rows[:-1], dict(problem="z", gce_samples_ns=[12, 13])]
        unlabelled = study.coverage_by_group(missing, [10, 15, 16, 9, 11, 20])["20"]
        self.assertEqual(unlabelled, dict(problems=3, n=6, within=3, equal_problem_pct=50,
                                         all_within=1, below_half=1))
        with self.assertRaises(ValueError):
            study.coverage_by_group(rows, [10])

    def test_nested_selection_keeps_every_input_of_a_problem_held_out(self):
        engine, original = study.model.training()
        anchors = study.model.calibration_walks(engine)
        current = [dict(row, revised=True) for row in original]
        problems = {r["problem"] for r in original}
        seen = []
        frozen = study.model.read_model()

        def fit(train, keys, *, anchors):
            self.assertEqual(len(anchors), 4)
            self.assertTrue(all("revised" not in r for r in train))
            missing, = problems - {r["problem"] for r in train}
            self.assertEqual(train, [r for r in original if r["problem"] != missing])
            seen.append((missing, keys))
            return frozen

        with mock.patch.object(study.model, "fit", side_effect=fit):
            reports = study.nested_folds(original, current, anchors, by_problem=True)
        self.assertCountEqual(seen, [(p, k) for p in problems for k in (study.model.WORK, study.model.KEYS)])
        self.assertEqual(reports["all"]["ordinary"]["n"], 984)
        self.assertEqual(sum(reports[p]["ordinary"]["n"] for p in problems), 984)
        self.assertEqual(set(reports), {*problems, "all"})

    def test_panel_selection_rejects_overlap_and_different_registrations(self):
        original, current, *_ = study.revision.validate(study.revision.read())
        with self.assertRaisesRegex(ValueError, "registrations"):
            study.nested_folds(original, current[::-1], ())
        # A fresh binary with a development source is still a leak.
        same = original[0]["source_sha256"]
        for rows in (original, current):
            next(row for row in rows if row["panel"] == "fresh")["source_sha256"] = same
        with self.assertRaisesRegex(ValueError, "share source_sha256"):
            study.nested_folds(original, current, ())

    def test_fixed_prices_on_real_and_synthetic_deadlines(self):
        result = study.summary()
        self.assertEqual(result["model_sha256"], study.model.FROZEN_SHA256)
        self.assertFalse(result["trusted_verdict_eligible"])
        by_problem = result["development_by_problem"]["ordinary"]
        self.assertEqual((by_problem["within_20pct"], by_problem["within_30pct"]), (819, 958))
        coverage = by_problem["balanced"]["20"]
        self.assertEqual((coverage["n"], coverage["within"], coverage["equal_problem_pct"],
                          coverage["equal_language_pct"], coverage["all_within"]), (984, 819, 84.70, 78.61, 36))
        self.assertEqual(coverage["by_problem_languages"]["RUST2024"],
                         dict(problems=10, n=133, within=85, equal_problem_pct=65.97, all_within=3, below_half=4))
        self.assertEqual(by_problem["at_least_100ms"], dict(n=104, within_30pct=102))
        self.assertEqual(by_problem["by_language"], {
            "CPP20": dict(n=812, median_pct=9.24, p95_pct=24.9, within_20pct=696, within_30pct=797),
            "RUST2024": dict(n=172, median_pct=13.5, p95_pct=31.6, within_20pct=123, within_30pct=161),
        })
        nested = result["development_by_panel"]
        panel_screen = nested["all"]["reference_screen"]
        self.assertEqual(panel_screen["native_gate_deadline_disagreement"]["n"], 234)
        for panel, n, passed in (("native", 216, 201), ("fresh", 128, 127),
                                 ("atlas", 512, 499), ("refine", 128, 126), ("all", 984, 953)):
            ordinary = nested[panel]["ordinary"]
            self.assertEqual((ordinary["n"], ordinary["within_30pct"]), (n, passed))
            self.assertEqual(nested[panel]["work"]["n"], n)
        self.assertEqual(nested["all"]["ordinary"]["at_least_100ms"], dict(n=104, within_30pct=99))
        for key, count in (("development_by_problem", 984), ("prior_worker", 87),
                           ("standalone_rust", 18), ("new_worker", 64)):
            for price in ("work", "ordinary"):
                self.assertEqual(result[key][price]["n"], count)
        for panel, binaries, inputs, within, limit, missed, early, uncertain in (
                ("development_by_problem", 79, 984, 56, 30, 4, 3, 3),
                ("prior_worker", 25, 87, 16, 113, 2, 1, 0),
                ("standalone_rust", 5, 15, 4, 165, 3, 0, 1),
                ("new_worker", 8, 64, 7, 12, 0, 1, 0)):
            cases = result[panel]["submission_cpu"]
            self.assertEqual((cases["binaries"], cases["inputs"], cases["peak_within_pct"]["20"]),
                             (binaries, inputs, within))
            stress = cases["common_stress"]
            self.assertEqual((stress["limit_ms"], stress["false_pass"], stress["false_timeout"],
                              stress["uncertain"]), (limit, missed, early, uncertain))
        results = result["native_verdicts"]
        text = study.brief(result)
        self.assertIn("984 inputs, 56/79 peak estimates within 20%", text)
        self.assertIn("Diagnostic only", text)
        self.assertIn(result["client_sha256"][:12], text)
        self.assertIn("Known solvers, new inputs", text)
        self.assertIn("CPU 1 first", text)
        self.assertIn("13/13, 13/13, 13/13 correct", text)
        self.assertIn("Repeated 13 close decisions on the same native labels", text)
        self.assertIn("direct measurements, 0 errors on 338 requests, smallest slack 115,653 ns", text)
        self.assertIn("automatic measurements, 0 errors on 338 requests, smallest slack 114,240 ns", text)
        self.assertIn("6 predictions withheld on 6 worker executions", text)
        self.assertIn("25 runtime errors and 11 timeouts", text)
        self.assertIn("93 unanimous limits, 35 missed and 4 false timeouts, 3 split", text)
        self.assertIn("91 unanimous limits, 35 missed and 4 false timeouts, 5 split", text)
        self.assertIn("Mixed inputs, known solvers", text)
        self.assertIn("40/40 groups within 30%", text)
        self.assertIn("150/155 short inputs correct at both limits", text)
        self.assertIn("rust-long-reference-v1", text)
        self.assertIn("median ratio", text)
        self.assertIn("Transfer to GCE Rome with the Milan prices", text)
        self.assertIn("12 Rome limits", text)
        self.assertIn("Sapphire Rapids", text)
        self.assertIn("at least 100 ms", text)
        self.assertIn("Stable 20%", text)
        self.assertIn("CMOV search", text)
        self.assertIn("19/20 stable Scrivener pairs", text)
        self.assertIn("classify all 528 with 4.00% margin", text)
        self.assertIn("misses at least 11 medians at 20% and at least 8", text)
        self.assertIn("exact minimum is 1 against medians and 0", text)
        self.assertIn("0/528 unanimous CPU decisions changed", text)
        self.assertEqual(result["nonnegative_margin"]["features"], 22)
        self.assertEqual(result["replay_margin"]["inequalities"], 16 * 528)
        self.assertIn("Across 16 runs per decision", text)
        self.assertIn("Adjacent new sizes", text)
        self.assertIn("Development, panel folds", text)
        self.assertIn("identical raw counts on 231 fixed-layout inputs", text)
        self.assertIn("Original inputs, 5 repeats including ASLR", text)
        self.assertIn("Later inputs, 5 repeats including ASLR", text)
        self.assertIn("136 distinct unanimous CPU limits", text)
        self.assertIn("554/554 unanimous requests", text)
        self.assertIn("528 distinct unanimous CPU limits", text)
        self.assertIn("x native", text)
        self.assertNotIn("None", text)
        self.assertEqual(results["work"]["combined"]["correct"], 143)
        ordinary = results["ordinary"]
        self.assertEqual(ordinary["combined"],
                         dict(n=162, correct=162, missed_timeouts=0, false_timeouts=0,
                              split=1, repeated=978, repeated_correct=977))
        self.assertEqual(ordinary["prior"]["n"] + ordinary["new"]["n"], 162)
        self.assertEqual(ordinary["new"]["correct"], ordinary["new"]["n"])
        self.assertEqual(ordinary["new_correct"]["n"], 65)
        self.assertEqual(ordinary["new_correct"]["correct"], 65)
        self.assertEqual(ordinary["prior_tight"]["correct"], ordinary["prior_tight"]["n"])
        self.assertEqual(ordinary["distinct_cpu_limits"]["n"], 136)
        self.assertFalse(ordinary["distinct_cpu_limits"]["mistakes"])
        self.assertEqual(ordinary["distinct_cpu_limits"]["by_development_band"]["one_side"],
                         dict(n=85, native_timeouts=9, false_pass=0, false_timeout=0))
        pooled = ordinary["six_trials"]
        counts = pooled["requests"]
        self.assertEqual((pooled["inputs"], counts["cells"], counts["trials"]["n"]), (231, 566, 3396))
        self.assertEqual((counts["split_cells"], counts["unanimous"]["correct"]), (12, 554))
        limits = pooled["distinct_cpu_limits"]
        self.assertEqual((limits["n"], limits["split"], limits["native_timeouts"]), (528, 12, 199))
        self.assertEqual((limits["false_pass"], limits["false_timeout"]), (0, 0))
        self.assertEqual(limits["mistakes"], [])
        distance = limits["distance_to_limit_pct"]
        self.assertEqual([v["n"] for v in distance.values()], [7, 31, 49, 73, 368])
        self.assertEqual([v["false_pass"] + v["false_timeout"] for v in distance.values()], [0, 0, 0, 0, 0])
        self.assertEqual(limits["by_development_band"]["one_side"],
                         dict(n=252, native_timeouts=60, false_pass=0, false_timeout=0))
        self.assertEqual(limits["scale_bounds"], dict(min_errors=0, min_false_timeouts_without_misses=0,
                                                      min_misses_without_false_timeouts=0))
        self.assertEqual(limits["nonnegative_prices"]["forced_misses"], 0)
        baseline = results["work"]["six_trials"]["distinct_cpu_limits"]
        self.assertEqual(limits["n"], baseline["n"])
        self.assertEqual((baseline["false_pass"], baseline["false_timeout"]), (41, 42))
        pairs = baseline["nonnegative_prices"]
        self.assertEqual((pairs["n"], pairs["forced_misses"]), (528, 62))
        self.assertEqual(len({cell for pair in pairs["chains"] for cell in pair}), 124)
        self.assertIn("at least 62 of these limits", text)
        self.assertEqual(result["new_worker"]["ordinary"]["zero_within_10ms"], 54)
        self.assertEqual(result["new_worker"]["ordinary"]["within_30pct"], 61)
        self.assertEqual(result["prior_worker"]["ordinary"]["at_least_100ms"], dict(n=14, within_30pct=13))
        for name, covered in (("prior_worker", 87), ("standalone_rust", 18), ("new_worker", 64)):
            self.assertEqual(result[name]["development_p95_band"]["covered"], covered)
        self.assertEqual(result["new_worker"]["ordinary"]["above_floor"], dict(n=4, within_30pct=4))
        # Only a handful of the synthetic limits sit outside the band.
        for group, n, errors in (("development_by_problem", 46, 0), ("prior_worker", 1, 0),
                                 ("new_worker", 0, 0), ("standalone_rust", 0, 0)):
            one = result[group]["synthetic_10pct"]["one_side"]
            self.assertEqual((one["n"], one["false_pass"] + one["false_timeout"]), (n, errors))
        publication = result["publication_cost"]
        self.assertEqual(publication["launches"], 1440)
        self.assertIn("Matched v15 live publication timings", text)
        for key, n in (("solvers", 40), ("expanded", 80)):
            self.assertEqual(publication[key]["all"]["cpu"]["n"], n)
            self.assertEqual(publication[key]["counters"]["pairs"], 6 * n)
            checked = publication[key]["single_thread"]
            self.assertEqual((checked["n"], checked["changed"]), (38 if n == 40 else 80, 0))
            self.assertEqual(checked["cpu"]["n"], checked["n"])
            self.assertEqual(checked["wall"]["n"], checked["n"])
            for change in publication[key]["counters"]["workloads"]:
                self.assertTrue(change["threaded"], change["case"])
        self.assertEqual({k: v["n"] for k, v in result["cost"].items()},
                         {"revised-cost": 40, "expanded-cost": 80, "expanded-plain": 80})
        self.assertEqual({k: v["n"] for k, v in result["clock_comparison"].items()},
                         {"plain_v15_over_v14": 80, "live_v15_over_v14": 80,
                          "v14_live_over_plain": 80, "v15_live_over_plain": 80})
        self.assertEqual(result["clock_counters"]["RUST2024"]["v15"]["repeatable"], 40)
        self.assertEqual(result["peer"]["native-sensitivity"]["ordinary"]["both_within_30pct"], 39)
        for key, count in (("new_inputs_known_solvers", 52), ("mixed_transfer", 32), ("rome", 6)):
            self.assertEqual(result[key]["all"]["n"], count)
            self.assertEqual(result[key]["work"]["n"], count)
        for name, eligible, within, gaps in (("development_by_problem", 266, 189, 227),
                                             ("prior_worker", 28, 18, 24), ("standalone_rust", 15, 12, 10),
                                             ("new_worker", 4, 4, 4), ("new_inputs_known_solvers", 28, 26, 24),
                                             ("mixed_transfer", 10, 4, 10), ("rome", 4, 3, 4),
                                             ("working_set", 10, 9, 9)):
            panel = result[name]
            screen = panel["reference_screen"]
            self.assertEqual(screen["n"], panel["work"]["n"])
            self.assertEqual((screen["native_gates"], screen["native_gates_and_within_20pct"]), (eligible, within))
            self.assertEqual(screen["native_gate_deadline_disagreement"]["n"], gaps)
        self.assertEqual(result["rome"]["deadlines"]["n"], 12)
        cpus = result["paired_processors"]
        self.assertEqual((cpus["milan"]["within_30pct"], cpus["sapphire"]["within_30pct"]), (40, 30))
        self.assertEqual(cpus["paired"], dict(n=40, both_within_20pct=14, both_within_30pct=30,
                                              incompatible_20pct=7, incompatible_30pct=0,
                                              separable_limits=dict(n=34, milan_faster=27, sapphire_faster=7)))
        self.assertEqual(result["working_set"]["all"]["n"], 13)
        for panel, n, ordinary, work, qualified in (("division", 11, 11, 0, 11), ("query_order", 19, 18, 5, 14),
                                                     ("contest_transfer", 74, 67, 46, 62),
                                                     ("divide_controls", 7, 7, 0, 4),
                                                     ("paired_limits", 9, 9, 8, 7),
                                                     ("component_holdout", 6, 6, 1, 4)):
            data = result[panel]
            self.assertEqual((data["ordinary"]["n"], data["ordinary"]["within_30pct"]), (n, ordinary))
            self.assertEqual(data["work"]["within_30pct"], work)
            self.assertEqual(data["reference_screen"]["native_gates"], qualified)
        # Keep the ordering comparison separate from absolute timing on both solvers.
        for panel, within, ordered in ((result["before_transfer"], 31, 0), (result, 25, 19)):
            paired = panel["contest_transfer"]["comparisons"]
            self.assertEqual(paired["new_solver"]["both_within_20pct"], within)
            self.assertEqual(paired["order"]["stable_correct"], ordered)
        self.assertEqual(result["local_toolchains"]["all"]["attempts"], 32)
        self.assertEqual(result["local_invocation"]["launches"], 960)
        self.assertEqual(result["native_boundaries"]["different_whole_ms_decision"], 14)
        self.assertEqual(sum(x["n"] * x["repetitions"] for x in result["local_reference"].values()), 135)
        self.assertEqual(result["local_rep"]["launches"], 90)
        self.assertEqual(result["local_rep_entries"]["launches"], 324)
        for key, n in (("carry", 90), ("division_address", 54), ("division_loop", 40),
                       ("division_restart", 22), ("division_density", 32), ("loop_periods", 12),
                       ("branch_runs", 36), ("branch_paths", 24), ("branch_reuse", 20),
                       ("indirect_base", 16), ("branch_holdout", 12),
                       ("branch_circuit", 12), ("paired_reads", 16), ("shift_store", 12),
                       ("tree_visits", 12), ("masked_read", 12), ("chain_entry", 12),
                       ("rotate_chains", 12), ("layered_reads", 16), ("linked_update", 18),
                       ("lookup_bias", 8), ("branch_lag", 7), ("two_reads", 9),
                       ("vector_extract", 10), ("single_fork", 12), ("steady_scan", 12),
                       ("pointer_tested", 10), ("row_walk", 12), ("split_scan", 12),
                       ("dense_rows", 12), ("indexed_guards", 12), ("index_reuse", 20),
                       ("index_spacing", 13), ("read_overlap", 30), ("vector_update", 12),
                       ("vector_reuse", 44), ("vector_sweep", 32), ("vector_ring", 32),
                       ("vector_phase", 16), ("loop_restart", 48), ("hop_interleave", 32),
                       ("branch_period", 39), ("sparse_compare", 24), ("computed_pair", 12),
                       ("disjoint_pair", 24), ("comparison_reuse", 10), ("comparison_spacing", 42),
                       ("branch_spacing", 12),
                       ("base_motion", 12), ("scan_checks", 12), ("dense_neighbor", 16), ("fork_density", 12),
                       ("divider_slack", 16), ("compare_window", 36), ("chain_width", 36),
                       ("guard_chain", 24), ("reload_width", 30), ("read_order", 24), ("row_motion", 16),
                       ("flag_value", 24), ("fork_history", 18),
                       ("divider_lookup", 30), ("copied_index", 24)):
            controls = result["local_" + key]
            self.assertEqual((controls["inputs"], controls["launches"]), (n, 18 * n))
            for arm in ("before", "current"):
                self.assertLessEqual(controls[arm]["within_20"], controls[arm]["within_30"])
                self.assertLessEqual(controls[arm]["within_30"], n)
        self.assertEqual(result["native_holdout"]["ordinary"]["n"], 30)
        self.assertEqual(result["named_inputs"]["ordinary"]["n"], 4)
        self.assertEqual(result["contest_holdout"]["ordinary"]["n"], 36)
        extra = result["deadline_holdout"]
        self.assertEqual(extra["ordinary"]["n"], 54)
        self.assertEqual(extra["comparisons"]["trials"]["n"], 420)
        self.assertEqual(extra["comparisons"]["unanimous"]["n"], 70)
        self.assertEqual(extra["distinct_cpu_limits"]["n"], 70)
        self.assertEqual(extra["distinct_cpu_limits"]["native_timeouts"], 14)
        self.assertIn("70 separate Milan deadlines", text)
        margins = result["margin_holdout"]
        self.assertEqual(margins["ordinary"]["n"], 32)
        self.assertEqual(margins["comparisons"]["trials"]["n"], 654)
        distinct = margins["distinct_cpu_limits"]
        self.assertEqual((distinct["n"], distinct["native_timeouts"], distinct["split"]), (102, 46, 7))
        prior = result["before_transfer"]["margin_holdout"]["comparisons"]["unanimous"]
        self.assertEqual((prior["correct"], prior["missed_timeouts"], prior["false_timeouts"]), (92, 5, 5))
        self.assertIn("102 unanimous margin decisions", text)
        worker = result["worker_holdout"]
        self.assertEqual(worker["ordinary"]["n"], 43)
        self.assertEqual(worker["comparisons"]["trials"]["n"], 594)
        distinct = worker["distinct_cpu_limits"]
        self.assertEqual((distinct["n"], distinct["native_timeouts"], distinct["split"]), (96, 38, 3))
        self.assertIn("96 unanimous worker decisions", text)
        first_worker = result["before_transfer"]["worker_holdout"]["comparisons"]["unanimous"]
        self.assertEqual((first_worker["correct"], first_worker["missed_timeouts"],
                          first_worker["false_timeouts"]), (91, 3, 2))
        self.assertEqual(result["atlas_worker"]["additional"]["ordinary"]["n"], 1144)
        self.assertEqual(result["first_atlas_worker"]["additional"]["ordinary"]["within_30pct"], 1110)
        self.assertIn("First client on this set, 1110/1144 within 30%", text)
        self.assertIn("1115/1144 within 30%", text)
        self.assertIn("458/494 within 30% of both native medians", text)
        self.assertIn("Worker paths, 768 runs, maximum spread 7.77% across lengths, 0.20% within a length", text)
        self.assertIn("Address layout, 1152 launches, maximum plain spread 0.00% fixed and 3.05% randomized", text)
        self.assertIn("Additional worker replays, 238 accepted, 1 wrong answer", text)
        self.assertIn("New edit-distance inputs, 56/56 unanimous native CPU decisions correct", text)
        self.assertIn("Recombined known inputs and executables, 40/40 unanimous native CPU decisions correct", text)
        combined = result["combined_worker"]
        self.assertEqual((combined["pairs"], combined["requests"], combined["split_limits"]), (255, 662, 12))
        self.assertEqual(combined["per_run"], [dict(n=624, native_timeouts=249, false_pass=0, false_timeout=0)] * 3)
        self.assertEqual(combined["flips"], 0)
        self.assertIn("624/624 unanimous CPU decisions correct", text)
        self.assertIn("-117,588 to +396,588 ns inclusive", text)
        self.assertIn("Allow ±5% per estimate. At risk on at least one pass, 5 finishes and 4 timeouts.", text)
        self.assertIn("254 pairs had a unanimous limit, 112 had both a timeout and a finish", text)
        self.assertIn("Both medians matched 392/392 unanimous limits", text)
        self.assertEqual(combined["coverage"]["timing"]["20"], dict(implied=6, within=159))
        self.assertIn("215/349 unanimous decisions correct", text)
        self.assertIn("Milan, 301/624 limits on one side of the development band", text)
        self.assertIn("Local, 104/349 limits on one side of the development band, 3 missed", text)
        self.assertIn("299/349 correct, 23 missed timeouts, 27 false timeouts", text)
        self.assertIn("10/24 ratios within a factor of 1.3", text)
        self.assertIn("78.61% with equal language weight", text)
        self.assertIn("Ordinary, 65/65 stable orders correct on both CPUs, 53/78 ratios", text)
        self.assertIn("Same toolchain, B / A, 41/42 stable orders", text)
        self.assertIn("Same algorithm, Rust / C++, 19/21 stable orders", text)
        self.assertIn("Across all 6 estimates per input, 0/338 unanimous decisions changed", text)
        self.assertEqual(result["solver_matrix"]["common_order"]["growth"]["within_factor_1_3"], 48)
        self.assertIn("at most 177/187 within 30% on both boots", text)
        self.assertIn("First exposure        Current replay", text)
        self.assertIn("30%                 153/187               173/187", text)
        self.assertIn("27 other combinations of known solvers and inputs", text)
        self.assertIn("Native worker, 15/15", text)
        self.assertIn("Standalone wait4, 20/21", text)
        self.assertIn("Both sources, 8/9", text)
        self.assertIn("All worker times exceed all standalone times on 8/9 pairs", text)
        self.assertIn("1/4 within 30%, 6/6 separated pairs ordered correctly", text)
        bounds = result["launch_bounds"]["worker"]["monotone"]
        self.assertEqual(bounds["decisions"], 3 * 624)
        self.assertEqual([bounds[p]["constrained_maximum"] for p in ("10", "20", "30")],
                         [149, 174, 180])
        extra = result["transfer_worker"]["panels"]
        for name in ("order_holdout", "relaxation_holdout", "radix_holdout", "milan_transfer"):
            self.assertEqual(result[name]["ordinary"], extra[name.replace("_", "-")]["direct"])
            self.assertNotIn("distinct_cpu_limits", result[name])
        fresh = result["corpus_transfer"]
        original_seeds = result["before_transfer"]["corpus_transfer"]["ordinary"]
        self.assertEqual((original_seeds["median_pct"], original_seeds["within_30pct"]), (7.75, 160))
        self.assertEqual(fresh["ordinary"]["median_pct"], 7.41)
        self.assertNotIn("distinct_cpu_limits", fresh)
        self.assertEqual(fresh["ordinary"]["within_30pct"], 160)
        self.assertEqual(fresh["ordinary"]["within_20pct"], 158)
        self.assertEqual(fresh["reference_screen"]["native_gates"], 0)
        self.assertEqual(fresh["comparisons"]["groups_by_seeds_within_30pct"], [0, 0, 0, 0, 40])
        self.assertEqual(fresh["comparisons"]["scaling"],
                         dict(groups=32, pairs=128, median_ratio_error_pct=2.95, ratio_within_30pct=128,
                              stable_order=120, correct_order=120))
        self.assertEqual(fresh["comparisons"]["hypothetical_10pct_limits"],
                         dict(stable_inputs=155, false_pass=0, false_timeout=5, both_correct=150))
        matched = result["envelope_holdout"]
        self.assertEqual(matched["ordinary"]["n"], 36)
        self.assertEqual(matched["comparisons"]["trials"]["n"], 750)
        distinct = matched["distinct_cpu_limits"]
        self.assertEqual((distinct["n"], distinct["native_timeouts"], distinct["split"]), (124, 70, 1))
        self.assertEqual((distinct["false_pass"], distinct["false_timeout"]), (0, 0))
        self.assertEqual(matched["ordinary"]["within_30pct"], 36)
        self.assertIn("124 unanimous matched decisions", text)
        other = result["alternative_holdout"]
        self.assertEqual(other["ordinary"]["n"], 8)
        self.assertEqual(other["implementation_order"]["pairs"], 7)
        self.assertIn("on 7 shared inputs", text)
        self.assertEqual(set(result["before_transfer"]), set(study.transfer.REVISITED))
        self.assertEqual(result["before_transfer"]["native_holdout"]["ordinary"]["within_30pct"], 17)
        self.assertEqual(result["before_branch_holdout"]["within_30"], 3)
        self.assertEqual(result["before_transfer"]["contest_holdout"]["ordinary"]["within_30pct"], 17)
        first = result["before_transfer"]["deadline_holdout"]["comparisons"]["unanimous"]
        self.assertEqual((first["correct"], first["missed_timeouts"], first["false_timeouts"]), (66, 2, 2))
        self.assertIn("Division and lookup", text)
        self.assertEqual(result["local_strides"]["launches"], 864)
        self.assertEqual(len(result["local_strides"]["endpoints"]), 8)
        for name, split, missed, early in (("first", 3, 35, 4), ("repeat", 5, 35, 4)):
            local = result["local_worker"][name]["ordinary"]
            self.assertEqual(local["timing"]["n"], 48)
            self.assertEqual(local["trials"]["n"], 288)
            self.assertEqual(local["split"], split)
            self.assertEqual(local["unanimous"]["n"], 96 - split)
            self.assertEqual(local["unanimous"]["false_pass"], missed)
            self.assertEqual(local["unanimous"]["false_timeout"], early)
            self.assertEqual(local["matrix_order"]["by_language"], {"CPP20": 4, "RUST2024": 4})
            bounds = local["scale_bounds"]
            self.assertEqual((bounds["max_within_20pct"], bounds["max_within_30pct"],
                              bounds["unanimous"]["min_errors"]),
                             (28, 38, 25) if name == "first" else (27, 39, 23))

    def test_distinct_limit_ignores_oracle_but_requires_unanimous_timeout(self):
        tests = [dict(cell=name, limit_ms=1) for name in ("good", "wrong", "alternate_id")]
        row = dict(binary_sha256="elf", input_sha256="stdin", limits=tests)
        statuses = [study.contest.AC, study.contest.WA, study.contest.AC]
        cells = [dict(test, predicted_ns=1_000_000, native={s: 6}) for test, s in zip(tests, statuses)]
        self.assertEqual(contest.distinct_limits([row], cells),
                         dict(n=1, native_timeouts=0, false_pass=0, false_timeout=0, split=0))
        frozen = {"training": {"p95_error_factor_x1000": 2000}}
        counts = contest.distinct_limits([row], cells, frozen=frozen)
        self.assertEqual(counts["by_development_band"]["straddles"]["n"], 1)
        cells[0]["predicted_ns"] = cells[1]["predicted_ns"] = cells[2]["predicted_ns"] = 1_000_001
        counted = contest.distinct_limits([row], cells, frozen=frozen)
        self.assertEqual(counted["mistakes"],
                         [dict(cells=["good", "wrong", "alternate_id"], native_timeout=False,
                               predicted_ns=1_000_001, difference_ns=1, limit_ms=1)])
        # Merge all votes before exclusion, including a split under just one ID.
        for votes in ({study.contest.TLE: 6}, {study.contest.TLE: 1, study.contest.AC: 5}):
            cells[0]["native"] = votes
            counts = contest.distinct_limits([row], cells, frozen=frozen)
            self.assertEqual((counts["n"], counts["split"]), (0, 1))
            self.assertEqual(counts["mistakes"], [])
            self.assertTrue(all(group["n"] == 0 for group in counts["by_development_band"].values()))
        cells[0]["predicted_ns"] += 1
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            contest.distinct_limits([row], cells)
        # Pricing the same binary and stdin differently at a new limit
        # would silently turn one metered execution into multiple estimates.
        cells[0]["limit_ms"] = tests[0]["limit_ms"] = 2
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            contest.distinct_limits([row], cells)
