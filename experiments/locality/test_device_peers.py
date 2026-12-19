"""Offline checks for the native speed-ratio controls."""
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import device_candidates, device_peers as study


def sample(case, estimate, milan, peer):
    return dict(case=case, problem="p", binary_sha256=case, input_sha256="stdin", expected_sha256="out",
                boundary="direct", estimate=estimate, gce_samples_ns=milan, peer=peer)


class Contrasts(TestCase):
    def test_even_medians_and_one_constant_per_device_cancel_exactly(self):
        a = sample("a", 3, [6, 10, 9], [20, 21])
        b = sample("b", 9, [20, 27, 29], [62, 61])
        original = study.compare([a, b], "input_sha256")
        scaled = [dict(r, estimate=r["estimate"] * 11, gce_samples_ns=[n * 7 for n in r["gce_samples_ns"]],
                       peer=[n * 23 for n in r["peer"]]) for r in (b, a)]
        other = study.compare(scaled, "input_sha256")
        self.assertNotEqual(original["absolute"], other["absolute"])
        self.assertEqual(original["speed"], other["speed"])
        self.assertEqual(original["speed"]["durante_peer"]["worst"], 1)
        self.assertEqual(original["order_10pct"]["correct"], 1)

    def test_symmetric_errors_preserve_native_interval_and_nearest_rank_tail(self):
        errors = study.factors([(n, 1, 20) for n in range(1, 21)])
        self.assertEqual(errors["durante_milan"], dict(median=10.5, p95=19, worst=20))
        self.assertEqual(errors["outside_native_range"]["worst"], 1)
        self.assertEqual(study.factors([(2, 4, 6), (12, 6, 4)])["outside_native_range"]["median"], 2)
        self.assertEqual(study.factors([(1, 8, 4)])["durante_milan"]["median"], 8)

    def test_disjoint_on_each_device_and_strict_margin_without_float_rounding(self):
        n = 10 ** 16
        fast = sample("fast", 2, [n, 10 * n], [1, 2])
        slow = sample("slow", 1, [11 * n, 12 * n], [3, 4])
        self.assertEqual(study.order([(slow, fast)], 10)["unresolved"], 1)
        slow["gce_samples_ns"][0] += 1
        result = study.order([(slow, fast)], 10)
        self.assertEqual((result["stable"], result["correct"], result["inversions"]), (1, 0, 1))
        self.assertEqual(result["inversion_examples"][0]["milan_faster"], "fast")
        self.assertEqual(result["inversion_examples"][0]["durante_ratio"], .5)
        tied = study.order([(fast, dict(slow, estimate=2))], 10)
        self.assertEqual((tied["stable"], tied["tied"], tied["correct"]), (1, 1, 0))
        self.assertEqual(study.order([(fast, dict(slow, peer=[2, 5]))], 0)["unresolved"], 1)
        conflict = study.order([(fast, dict(slow, peer=[1])), (slow, dict(fast, peer=[10]))], 0)
        self.assertEqual((conflict["stable"], conflict["native_disagreement"], conflict["unresolved"]), (0, 1, 1))

    def test_keep_singletons_and_never_cross_launch_boundaries_or_problems(self):
        a = sample("a", 1, [1], [1])
        b = sample("b", 2, [2], [2])
        rows = [a, b, dict(b, binary_sha256="c", problem="other"), dict(b, binary_sha256="d", boundary="setarch")]
        result = study.compare(rows, "input_sha256")
        self.assertEqual((result["groups"], result["groups_with_pairs"], result["pairs"]), (3, 1, 1))
        self.assertIsNone(study.compare(rows, "binary_sha256")["speed"])
        with self.assertRaisesRegex(ValueError, "different expected"):
            study.compare([a, dict(b, expected_sha256="wrong")], "input_sha256")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            study.compare([a, dict(a, case="alias")], "input_sha256")
        for wrong in (dict(estimate=False), dict(gce_samples_ns=[0]), dict(peer=[])):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                study.compare([a, b | wrong], "input_sha256")


class Captures(TestCase):
    def test_every_historical_solver_field_must_match(self):
        a = dict(sample("a", 10, [11, 15], [12, 13]), source_sha256="src",
                 generator_sha256="gen", peer_samples_ns=[20, 30], original_split="training")
        a.pop("estimate")
        b = dict(a, case="b", binary_sha256="file")
        history = [dict(cpu_ns=100, **{k: v for k, v in row.items() if k not in ("boundary", "peer")})
                   for row in (b, a)]
        self.assertEqual(study.solver_indices([a, b], history), [1, 0])
        for field in ("problem", "binary_sha256", "source_sha256", "generator_sha256",
                      "input_sha256", "expected_sha256", "gce_samples_ns", "peer_samples_ns", "original_split"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "solver identity"):
                study.solver_indices([dict(a, **{field: "other"})], history)
        with self.assertRaisesRegex(ValueError, "solver identity"):
            study.solver_indices([dict(a, estimate=1)], history)
        with self.assertRaisesRegex(ValueError, "missing"):
            study.solver_indices([a], history[:1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            study.solver_indices([a], history * 2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            study.solver_indices([a, a], history)

    def test_candidate_is_bound_to_its_archive_and_clients(self):
        with self.assertRaisesRegex(ValueError, "unknown candidate"):
            study.candidate_score("../rotation")
        client, cases, historical = device_candidates.PINS["rotation"]
        with patch.dict(device_candidates.PINS, rotation=(client, cases, cases)), \
                self.assertRaisesRegex(ValueError, "historical measurements"):
            study.candidate_score("rotation")
        with patch.dict(device_candidates.PINS, rotation=(device_candidates.trial.CONTROL, cases, historical)), \
                self.assertRaisesRegex(ValueError, "direct campaign"):
            study.candidate_score("rotation")

    def check_candidate(self, name, worst_peer, *, milan=(112, 1.2718873945)):
        with patch.object(study.crossover, "read_capture", side_effect=AssertionError("ordinary estimate")):
            report = study.candidate_score(name)
        self.assertEqual(report["candidate"], name)
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["meta"]["model"], study.model.FROZEN_SHA256)
        client, _, digest = device_candidates.PINS[name]
        self.assertEqual(report["historical_sha256"], digest)
        self.assertEqual(report["meta"]["clients"], dict(base=device_candidates.trial.CONTROL, plus=client))
        self.assertEqual(report["same_elf"], dict(registered=40, measured=0))
        for batch, worst in zip(report["direct"], worst_peer, strict=True):
            self.assertEqual(batch.keys(), {"base", "plus"})
            for arm, p95, worst_ratio in zip(("base", "plus"), (1.5017142296, 1.4995644319), worst, strict=True):
                result = batch[arm]
                rome = result["milan_rome"]["all"]
                self.assertEqual((rome["cases"], rome["pairs"]), (187, 140))
                self.assertEqual((rome["order"]["correct"], rome["order"]["stable"]), (106, 106))
                self.assertAlmostEqual(rome["speed"]["durante_peer"]["p95"], p95)
                self.assertAlmostEqual(rome["speed"]["milan_peer"]["p95"], 1.6742677145)
                self.assertAlmostEqual(rome["speed"]["durante_peer"]["worst"], worst_ratio)
                strict = result["milan_rome"]["without_anchor_inputs_or_training_sources"]
                self.assertEqual((strict["cases"], strict["pairs"], strict["order"]["correct"]), (164, 117, 91))
                boots = result["milan_boots"]["all"]
                correct = 112 if arm == "base" else milan[0]
                self.assertEqual((boots["order"]["correct"], boots["order"]["stable"]), (correct, 118))
                self.assertEqual(boots["speed"]["durante_milan"], rome["speed"]["durante_milan"])
            self.assertAlmostEqual(batch["plus"]["milan_boots"]["all"]["speed"]["durante_peer"]["p95"],
                                   milan[1])

    def test_both_rotation_passes_use_their_own_counters(self):
        self.check_candidate("rotation", ((1.6306817606, 1.6333654583), (1.6306817606, 1.6306235429)))

    def test_both_traffic_passes_use_their_own_counters(self):
        self.check_candidate("traffic", ((1.6306817606, 1.6306235429), (1.6334230827, 1.6306235429)))

    def test_both_footprint_passes_use_their_own_counters(self):
        self.check_candidate("footprint", ((1.6306817606, 1.6306235429), (1.6334230827, 1.6333654583)))

    def test_both_overlap_passes_use_their_own_counters(self):
        self.check_candidate("overlap", ((1.6306817606, 1.6306235429), (1.6306817606, 1.6306235429)))

    def test_both_depth_passes_use_their_own_counters(self):
        self.check_candidate("depth", ((1.6306817606, 1.6306235429), (1.6306817606, 1.6306235429)))

    def test_both_cursors_passes_use_their_own_counters(self):
        self.check_candidate("cursors", ((1.6334230827, 1.6306235429), (1.6306817606, 1.6333654583)))

    def test_both_resident_passes_use_their_own_counters(self):
        self.check_candidate("resident", ((1.6306817606, 1.6306235429), (1.6334230827, 1.6306235429)))

    def test_both_recurrence_passes_use_their_own_counters(self):
        self.check_candidate("recurrence", ((1.6334230827, 1.6306235429), (1.6306817606, 1.6306235429)))

    def test_both_traversal_passes_use_their_own_counters(self):
        self.check_candidate("traversal", ((1.6306817606, 1.6306235429), (1.6334230827, 1.6306235429)),
                             milan=(111, 1.3172254076))

    def test_both_layout_passes_use_their_own_counters(self):
        self.check_candidate("layout", ((1.6306817606, 1.6285342132), (1.6306817606, 1.6333654583)),
                             milan=(111, 1.3172254076))

    def test_both_address_passes_use_their_own_counters(self):
        self.check_candidate("address", ((1.6306817606, 1.6333654583), (1.6334230827, 1.6306235429)),
                             milan=(111, 1.3172254076))

    def test_both_writeback_passes_use_their_own_counters(self):
        self.check_candidate("writeback", ((1.6334230827, 1.6333654583), (1.6306817606, 1.6333654583)),
                             milan=(111, 1.3172254076))

    def test_both_branches_passes_use_their_own_counters(self):
        self.check_candidate("branches", ((1.6306817606, 1.6306235429), (1.6306817606, 1.6306235429)),
                             milan=(111, 1.3172254076))

    def test_long_join_checks_original_milan_timings_and_exact_program_input(self):
        row = study.sapphire.validate(study.revision.read(study.sapphire.ARCHIVE))[0]
        for field in ("binary_sha256", "input_sha256", "gce_samples_ns"):
            changed = [dict(row, **{field: "different"})]
            with self.subTest(field=field), patch.object(study, "LONG", study.model.fingerprint(changed)), \
                    self.assertRaisesRegex(ValueError, "different long registration"):
                study.long_inputs(changed, {})

    def test_frozen_ordinary_against_two_clocks_and_separate_same_model_control(self):
        report = study.registered_score()
        self.assertEqual(report["model_sha256"], study.model.FROZEN_SHA256)
        long = report["same_elf"]
        self.assertEqual(long["registration"]["rows_overlapping_training"]["elf_and_input"], 40)
        self.assertEqual(long["all"]["pairs"], 114)
        self.assertEqual(long["all"]["order"]["correct"], 100)
        self.assertAlmostEqual(long["all"]["speed"]["durante_peer"]["p95"], 1.0589820018)
        self.assertAlmostEqual(long["all"]["speed"]["milan_peer"]["p95"], 1.0502029770)

        solvers = report["same_input"]
        self.assertEqual(solvers["registration"]["rows_overlapping_training"],
                         dict(source_sha256=18, binary_sha256=0, input_sha256=0, elf_and_input=0))
        self.assertEqual(solvers["registration"]["repeats"]["peer"], {"4": 187})
        self.assertEqual(solvers["source_anchors"], dict(rows=dict(calibration=4, training=4), inputs=6))
        rome = solvers["milan_rome"]
        self.assertEqual((rome["all"]["groups"], rome["all"]["groups_with_pairs"]), (103, 45))
        self.assertEqual((rome["all"]["order"]["correct"], rome["all"]["order_10pct"]["correct"]), (106, 102))
        self.assertEqual(rome["all"]["order"]["native_disagreement"], 1)
        self.assertAlmostEqual(rome["all"]["speed"]["durante_peer"]["p95"], 1.5040973015)
        self.assertAlmostEqual(rome["all"]["speed"]["milan_peer"]["p95"], 1.6742677145)
        control = solvers["milan_boots"]
        self.assertEqual((control["all"]["order"]["stable"], control["all"]["order"]["inversions"]), (118, 6))
        self.assertEqual(control["all"]["order_10pct"]["inversions"], 1)
        self.assertAlmostEqual(control["all"]["speed"]["milan_peer"]["p95"], 1.0522822296)
        self.assertEqual(rome["all"]["speed"]["durante_milan"], control["all"]["speed"]["durante_milan"])
        for panel in (rome, control):
            self.assertEqual(panel["all"]["pairs"], 140)
            self.assertEqual(panel["by_problem"]["3610093"]["pairs"], 90)
            self.assertEqual(sum(v["pairs"] for v in panel["by_boundary"].values()), 140)
            strict = panel["without_source_anchor_inputs"]
            self.assertEqual((strict["cases"], strict["pairs"]), (178, 136))
            unseen = panel["without_anchor_inputs_or_training_sources"]
            self.assertEqual((unseen["cases"], unseen["pairs"]), (164, 117))
        self.assertEqual(rome["without_anchor_inputs_or_training_sources"]["order"]["correct"], 91)
