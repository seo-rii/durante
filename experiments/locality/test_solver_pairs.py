"""Same-input controls for the six solver comparisons, independent of the fit."""
from collections import Counter
from unittest import TestCase, mock

from experiments.locality import pair_oracle as oracle, solver_pairs as study


class SolverPairs(TestCase):
    def test_independent_small_cases(self):
        cases = list(oracle.controls())
        self.assertEqual(Counter(t for t, _, _ in cases), {t: 5 for t in study.SIZES})
        self.assertEqual([oracle.answer(*case) for case in cases], [
            0, 1281840, 707279, 5016775, 5809649,
            0, 98933, 539573, 765094, 816809,
            0, 1, 2, 2, 9,  # short, exact, overlapping and duplicated patterns
            5, 336, 6991, 518622, 22663411,
            1, 1, 2, 3, 4,  # the second sequence contains equal values
            409427824, 253526898, 261800410, 731136235, 84544075,
        ])

    def test_solver_labels_must_match_the_registered_requests(self):
        data = study.revision.read(study.ARCHIVE)
        with (mock.patch.dict(study.SIZES, merge=(80, *study.SIZES["merge"][1:])),
              self.assertRaisesRegex(ValueError, "registration")):
            study.score(data)

    def test_replay_verifies_each_installed_path_including_relative_paths(self):
        for _, path, _, _ in study.CAPTURES:
            capture = study.revision.read(path)
            for trial in capture["rows"][0]["trials"]:
                if trial["arm"] == "tight":
                    trial["receipt"]["request_sha256"] = "0" * 64
            derived = path.parent / ".." / path.parent.name / path.name
            with (mock.patch.object(study.revision, "read", return_value=capture),
                  self.assertRaisesRegex(ValueError, "archive")):
                study.read_capture(derived)

    def test_repeated_schedule_name_cannot_replace_an_acquisition(self):
        first, other, last = study.CAPTURES
        duplicate = (first[0], *last[1:])
        with mock.patch.object(study, "CAPTURES", (first, other, duplicate)):
            with self.assertRaisesRegex(ValueError, "duplicate solver schedule"):
                study.registered_scores()

    def test_instrumented_cpu_and_elapsed_times_only_change_costs(self):
        spec, _, _ = next(study.registration())
        group = study.revision.read(study.ARCHIVE)["rows"][0]
        frozen = study.model.read_model()
        before = study.crossover.check_group(spec, group, 0, frozen, set())
        for trial in group["trials"]:
            if trial["arm"] != "metered":
                continue
            trial["elapsed_ns"] += 3_000_000
            result = trial["receipt"]["result"]
            result["wall_time_ms"] += 2
            result["cpu_time_ms"] += 1
            result["process_cpu_time_ms"] += 1
            result["cpu_time_ns"] += 1_000_000
            for key in ("process_clock_peak_ns", "wait_user_ns", "wait_target_ns"):
                result["cpu_accounting"][key] += 1_000_000
        after = study.crossover.check_group(spec, group, 0, frozen, set())
        cpu, elapsed = before["costs"]["metered"]
        before["costs"]["metered"] = [cpu + 1_000_000, elapsed + 3_000_000]
        self.assertEqual(before, after)

    def test_registration_uses_the_same_data_and_answer_and_balances_order(self):
        rows = list(study.registration())
        self.assertEqual(study.model.fingerprint([r for r, _, _ in rows]),
                         "b4b28c5579a238d7e0d19f881366c43c373a2ff2b3885d7666c6530c04b68e42")
        self.assertEqual(len({r["case"] for r, _, _ in rows}), 48)
        self.assertEqual(len({text for _, text, _ in rows}), 24)
        first = Counter()
        for (a, x, u), (b, y, v) in zip(rows[::2], rows[1::2], strict=True):
            self.assertEqual((x, u), (y, v))
            self.assertEqual({a["language"], b["language"]}, set(study.COMMANDS))
            self.assertNotEqual(a["binary_sha256"], b["binary_sha256"])
            first[a["problem"], a["language"]] += 1
        self.assertEqual(first, {(t, lang): 2 for t in study.SIZES for lang in study.COMMANDS})

    def test_strict_order_uses_all_six_readings_and_only_the_first_estimate(self):
        def row(times, ns):
            return dict(case="case", references=times, estimates=[ns, 1, 1])

        # A one-unit error in either direction must survive conversion to
        # a ratio even when the rounded floating-point reports are equal.
        k = 2**54
        a, b = row([10] * 6, 10 * k), row([20] * 6, 26 * k)
        c = row([20] * 6, 26 * k + 1)
        d = row([20] * 6, 10 * k)
        e = row([10] + [20] * 5, 20 * k)
        out = study.relative([(a, b), (b, a), (a, c), (c, a), (a, d), (a, e)])
        self.assertEqual((out["n"], out["stable"], out["correct_stable"]), (6, 5, 4))
        self.assertEqual([p["within_factor_1_3"] for p in out["details"]], [True, True, False, False, False, True])
        self.assertEqual(out["within_factor_1_3"], 3)
        self.assertFalse(out["details"][-1]["stable"])
        self.assertFalse(out["details"][-2]["correct_order"])

    def test_order_across_all_readings_can_differ_from_each_separate_order(self):
        def run(a, b):
            left = dict(case="left", estimates=[1], references=[a] * 6)
            right = dict(case="right", estimates=[2], references=[b] * 6)
            ratios = study.relative([(left, right)])
            return dict(algorithms=ratios, growth=ratios)

        # Both runs agree exactly on the ratio and the faster solver.
        # A tie between the extremes still makes the pooled order unclear.
        for low, expected in ((19, 1), (20, 0), (21, 0)):
            runs = [run(10, 20), run(low, low * 2)]
            for result in study.common_order(runs).values():
                self.assertEqual(result["stable"], expected)
                self.assertEqual(result["correct_stable"], expected)
                self.assertEqual(result["within_factor_1_3"], 1)
        bad = run(1, 2)
        bad["growth"]["details"][0]["first"] = "another solver"
        with self.assertRaisesRegex(ValueError, "different solver contrasts"):
            study.common_order([run(1, 2), bad])

    def test_each_vote_uses_the_whole_estimate_range_and_its_own_deadline(self):
        def row(cpu, estimate, result):
            return dict(case="one", references=[cpu] * 6, estimates=[estimate] * 3,
                        cells=[dict(limit_ms=1, native={result: 3}),
                               dict(limit_ms=2, native={study.contest.AC: 1, study.contest.TLE: 2})])

        schedules = {"a": [row(1_000_000, 1_000_000, study.contest.AC)],
                     "b": [row(1_000_001, 1_000_001, study.contest.TLE)]}
        report = study.repeatability(schedules)
        self.assertEqual((report["inputs"], report["unanimous"], report["flips"]), (1, 2, 2))
        self.assertEqual(report["own_median_errors"], 0)
        self.assertEqual([(r["false_pass"], r["false_timeout"]) for r in report["other_medians"]],
                         [(0, 1), (1, 0)])

    def test_registered_schedules_keep_local_outcomes_separate(self):
        result = study.registered_scores()
        self.assertEqual(result["common_order"], dict(
            algorithms=dict(n=24, stable=21, correct_stable=21, within_factor_1_3=10),
            growth=dict(n=36, stable=28, correct_stable=28, within_factor_1_3=22)))
        repeated = result["repeatability"]
        self.assertEqual((repeated["inputs"], repeated["unanimous"], repeated["flips"]), (48, 257, 0))
        self.assertEqual(repeated["own_median_errors"], 1)
        self.assertEqual([p["false_timeout"] + p["false_pass"] for p in repeated["other_medians"]],
                         [12, 12, 11, 4, 10, 5])
        self.assertEqual([round(repeated[k]["median_pct"], 4) for k in ("estimates", "native_medians")],
                         [0.101, 9.5016])
        schedules = {"CPU 1 first": (9, 85, 49, 36, 0, 23, 26, 59),
                     "CPU 3": (16, 85, 49, 36, 0, 20, 34, 62),
                     "CPU 1 repeat": (13, 87, 49, 38, 0, 23, 36, 62)}
        orders = {"CPU 1 first": (22, 22, 12), "CPU 3": (23, 23, 13), "CPU 1 repeat": (22, 22, 12)}
        self.assertEqual(set(result["runs"]), set(schedules))
        for key, record in result["runs"].items():
            first = record["all"]
            self.assertEqual(record["authority"], "diagnostic_only")
            self.assertEqual(record["launches"], 720)
            self.assertEqual(first["unanimous_flips"], 0)
            impl = record["algorithms"]
            self.assertEqual((impl["correct_stable"], impl["stable"], impl["within_factor_1_3"]), orders[key])
            wrong = [pair["first"] for pair in impl["details"] if not pair["correct_order"]]
            self.assertEqual(wrong, ["kmer/750000/CPP20" if key == "CPU 1 first" else "lis/80000/CPP20"])
            self.assertEqual(first["timing"]["n"], 48)
            self.assertEqual(first["verdicts"]["cells"], 96)
            self.assertEqual(first["verdicts"]["trials"]["n"], 288)
            self.assertEqual([p["timing"]["n"] for p in record["by_task"].values()], [8] * 6)
            self.assertEqual([p["timing"]["n"] for p in record["by_language"].values()], [24, 24])
            v = first["verdicts"]["unanimous"]
            prior = record["prior_local_scale"]
            comparison = prior["verdicts"]["unanimous"]
            self.assertEqual(v["n"], comparison["n"])
            self.assertEqual((first["timing"]["within_30pct"], v["n"], v["correct"],
                              v["missed_timeouts"], v["false_timeouts"], record["scale_bounds"]["min_errors"],
                              prior["timing"]["within_30pct"], comparison["correct"]), schedules[key])

    def test_reject_replacing_or_reordering_one_ordinary_or_derived_request(self):
        for kind in ("reorder", "edit", "duplicate"):
            data = study.revision.read(study.ARCHIVE)
            rows = data["rows"]
            if kind == "reorder":
                rows[0], rows[1] = rows[1], rows[0]
            elif kind == "edit":
                rows[0]["trials"][-1]["receipt"]["request_sha256"] = "0" * 64
            else:
                first, second = (row["trials"][0]["receipt"] for row in rows[:2])
                second["sse_sha256"] = first["sse_sha256"]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                study.score(data)
