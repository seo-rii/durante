"""Check the three post-freeze cohorts without launching a judge or solver."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import contest, default_model as model, revision, transfer_replay as study
from experiments.locality.archive_panel import digest


class TransferPreparation(TestCase):
    def test_register_new_inputs_before_observing_the_client(self):
        # The two earlier Aonohako journals need the external checkout.
        # Use their sealed references here and reconstruct the other nine.
        for panel in (study.radix_holdout, study.milan_transfer):
            rows = study.transfer.prior_capture(panel)["reference"]
            self.enterContext(mock.patch.object(panel, "references", return_value=rows))
        new = study.PANELS[len(study.FIRST):]
        forbidden = {study.ARCHIVE, *(panel.ARCHIVE for panel in new)}
        read = revision.read

        def prior_only(path):
            self.assertNotIn(path, forbidden)
            return read(path)

        with mock.patch.object(revision, "read", side_effect=prior_only):
            panels = study.references(None)
        self.assertEqual(tuple(panel for panel, _ in panels), study.PANELS)
        self.assertEqual([len(rows) for _, rows in panels], [6, 6, 2, 3, 9, 6, 20, 70, 67, 33, 17])
        fresh = [row for panel, rows in panels if panel in study.SECOND for row in rows]
        prior = study.capacity_holdout.prior_pairs()
        inputs = {r["input_sha256"] for r in fresh}
        binaries = {r["binary_sha256"] for r in fresh}
        self.assertEqual(len(fresh), 35)
        self.assertEqual(len(prior), 3156)
        self.assertEqual(len(inputs), 13)
        self.assertTrue(inputs.isdisjoint(s for _, s in prior))
        self.assertEqual(len(binaries), 19)
        self.assertEqual(len(binaries & {b for b, _ in prior}), 10)
        samples = [r[k] for r in fresh for k in ("gce_samples_ns", "peer_samples_ns")]
        self.assertTrue(all(len(series) == 7 for series in samples))
        self.assertEqual(sum(map(len, samples)), 490)

        panel, rows = panels[-len(study.THIRD)]
        self.assertIs(panel, study.shape_holdout)
        prior.update((r["binary_sha256"], r["input_sha256"]) for r in fresh)
        self.assertEqual(len(prior), 3191)
        self.assertEqual(model.fingerprint(sorted(prior)), panel.PRIOR)
        self.assertTrue({r["binary_sha256"] for r in rows} <= {b for b, _ in prior})
        self.assertTrue({r["input_sha256"] for r in rows}.isdisjoint(s for _, s in prior))
        for boot in ("gce_samples_ns", "peer_samples_ns"):
            self.assertTrue(all(len(r[boot]) == panel.PANELS[r["panel"]].repetitions for r in rows))
            self.assertEqual(sum(len(r[boot]) for r in rows), 494)
        extra = [r for panel, group in panels if panel in study.THIRD for r in group]
        self.assertEqual(len(extra), 187)
        self.assertEqual(len({r["input_sha256"] for r in extra}), 103)
        self.assertTrue({r["input_sha256"] for r in extra}.isdisjoint(s for _, s in prior))
        self.assertTrue({r["binary_sha256"] for r in extra} <= {b for b, _ in prior})
        for boot in ("gce_samples_ns", "peer_samples_ns"):
            self.assertEqual(sum(len(r[boot]) for r in extra), 1243)
        self.assertEqual(sum(r.get("original_split") in ("calibration", "training") for r in extra), 8)
        self.assertEqual(sum(bool(r.get("shared_input_with")) for r in extra), 1)

    def test_repetition_count_and_shared_inputs_do_not_reweight_pairs(self):
        def pair(elf, problem, n, split, worker):
            times = [10_000_000] * n
            r = dict(binary_sha256=elf, input_sha256="shared" if problem == "A" else elf,
                     problem=problem, panel="subset", original_split=split,
                     gce_samples_ns=times, peer_samples_ns=times)
            return r, times[0], worker

        result = study.additional_inputs([pair("one", "A", 5, "training", 30_000_000),
                                          pair("two", "A", 9, None, 10_000_000),
                                          pair("three", "B", 7, "calibration", 10_000_000),
                                          pair("four", "B", 7, None, 30_000_000)])
        self.assertEqual(result["all"]["inputs"], 3)
        self.assertEqual(result["all"]["worker"]["within_30pct_by_input"],
                         dict(n=3, all_executables=1, mixed=1, none=1, equal_input_pct=50.0))
        for key, n, hits in (("all", 4, 2), ("subset", 4, 2), ("without_source_anchors", 2, 1),
                             ("without_source_anchor_inputs", 1, 0), ("problem A", 2, 1), ("problem B", 2, 1)):
            self.assertEqual(result[key]["direct"]["both_within_30pct"], n)
            self.assertEqual(result[key]["worker"]["first"]["n"], n)
            self.assertEqual(result[key]["worker"]["both_within_30pct"], hits)

    def test_both_boot_transitions_include_losses_and_binary_concentration(self):
        # The lower endpoint is inclusive. The upper estimates miss
        # one of the two medians, despite fitting the other one.
        def sample(elf, stdin, ns):
            return (dict(binary_sha256=elf, input_sha256=stdin,
                         gce_samples_ns=[100], peer_samples_ns=[110]), 0, ns)

        first = [sample("A", "x", 111), sample("A", "y", 98), sample("B", "x", 110)]
        again = [sample("A", "x", 110), sample("A", "y", 99), sample("B", "x", 111)]
        changes = study.transitions(first, again)
        self.assertEqual(changes["10"], dict(gained=2, lost=1, binaries=2, inputs=2))
        self.assertEqual(changes["20"], dict(gained=0, lost=0, binaries=0, inputs=0))
        self.assertEqual(study.transitions(first[:2], again[:2])["10"],
                         dict(gained=2, lost=0, binaries=1, inputs=2))
        with self.assertRaisesRegex(ValueError, "paired transfer"):
            study.transitions(first, again[::-1])
        wrong_boot = deepcopy(again)
        wrong_boot[0][0]["peer_samples_ns"] = [112]
        with self.assertRaisesRegex(ValueError, "paired transfer"):
            study.transitions(first, wrong_boot)
        with self.assertRaises(ValueError):
            study.transitions(first, again[:-1])

    def test_shared_input_weights_and_first_boot_groups(self):
        def sample(name, stdin, a, b, ns):
            return dict(binary_sha256=name, input_sha256=stdin, panel="subset", problem="P",
                        gce_samples_ns=a, peer_samples_ns=b), ns, ns

        # Three successful executables on one input and one failure
        # on another give 75% per pair and 50% per input. Use the
        # first boot alone for duration, keeping half-nanosecond ties.
        ms = 1_000_000
        pairs = [sample("a", "x", [10*ms - 1, 10*ms], [11*ms], 10*ms),
                 sample("b", "x", [10*ms], [9*ms], 10*ms),
                 sample("c", "x", [20*ms - 1, 20*ms], [21*ms], 20*ms),
                 sample("a", "y", [20*ms], [10*ms], 10*ms)]
        scores = study.additional_inputs(pairs)
        for route in ("direct", "worker"):
            self.assertEqual(scores["all"][route]["both_within_30pct"], 3)
            self.assertEqual(scores["all"][route]["within_30pct_by_input"],
                             dict(n=2, all_executables=1, mixed=0, none=1, equal_input_pct=50.0))
            for key, size, hits in (("first below 10 ms", 1, 1),
                                    ("first 10 to <20 ms", 2, 2), ("first >=20 ms", 1, 0)):
                self.assertEqual(scores[key][route]["first"]["n"], size)
                self.assertEqual(scores[key][route]["both_within_30pct"], hits)
        self.assertEqual(study.additional_inputs(pairs[::-1])["all"], scores["all"])

    def test_common_integer_estimates_include_ties_on_either_boot(self):
        def row(a, b):
            return dict(input_sha256="shared", gce_samples_ns=a, peer_samples_ns=b)

        # [80, 120] and [120, 180] meet at a single nanosecond.
        # A half-nanosecond increase of the larger median removes it.
        same = row([100], [150])
        apart = row([100], [150, 151])
        for rows in ([same, apart], [row(r["peer_samples_ns"], r["gce_samples_ns"]) for r in (same, apart)]):
            result = study.both_boots(rows, [120, 120])
            self.assertEqual([result[f"both_within_{pct}pct"] for pct in (10, 20, 30)], [0, 1, 2])
            self.assertEqual(result["no_common_estimate"], {"10": 2, "20": 1, "30": 0})
        # Both medians are 1.5 ns. The 30% real interval contains no integer.
        result = study.both_boots([row([1, 2], [1, 2])], [2])
        self.assertEqual(result["no_common_estimate"]["30"], 1)

    def test_reject_changed_reference_before_building_inputs(self):
        with mock.patch.object(study.order_holdout, "references", return_value=[]), \
                mock.patch.object(study.order_holdout, "inputs") as build, \
                self.assertRaisesRegex(ValueError, "different native reference"):
            next(study.packets(SimpleNamespace(sources=None)))
        build.assert_not_called()

    def test_reject_repeated_pairs_across_panels_and_prior_registrations(self):
        first = dict(binary_sha256="solver", input_sha256="first")
        second = dict(first, input_sha256="second")
        with mock.patch.object(study.order_holdout, "prior_pairs", return_value={("solver", "prior")}):
            study.check_cohort([[first], [second]], 2)
            with self.assertRaisesRegex(ValueError, "repeated transfer pair"):
                study.check_cohort([[first], [dict(first)]], 2)
            with self.assertRaisesRegex(ValueError, "different transfer cohort"):
                study.check_cohort([[first], [dict(second, input_sha256="prior")]], 2)
            with self.assertRaisesRegex(ValueError, "different transfer cohort"):
                study.check_cohort([[first]], 2)


class SharedLimit(TestCase):
    def test_first_boot_tie_stays_at_smaller_limit_and_checks_mixed_repeats(self):
        # On boot one, 2 and 3 ms each expose two errors. Only the
        # second boot has more errors at 3 ms, so it must not break the tie.
        rows = [
            dict(gce_samples_ns=[2_000_001], peer_samples_ns=[3_000_001]),
            dict(gce_samples_ns=[2_000_000], peer_samples_ns=[2_000_000, 2_000_001]),
            dict(gce_samples_ns=[3_000_001], peer_samples_ns=[3_000_001]),
            dict(gce_samples_ns=[3_000_000], peer_samples_ns=[3_000_000]),
        ]
        estimates = [2_000_000, 2_000_001, 3_000_000, 3_000_001]
        result = study.shared_limit(rows, estimates)
        self.assertEqual(result["limit_ms"], 2)
        self.assertEqual(result["first"], dict(n=4, native_timeouts=3, false_pass=1, false_timeout=1))
        self.assertEqual(result["repeat"], dict(n=3, native_timeouts=3, false_pass=1, false_timeout=0))
        self.assertEqual(result["both"], result["repeat"])
        self.assertEqual(result["distance_to_limit_pct"]["5"]["false_pass"], 1)
        self.assertEqual(result["distance_to_limit_pct"]["over_30"]["n"], 2)
        with self.assertRaises(ValueError):
            study.shared_limit(rows, estimates[:-1])

    def test_clipping_and_absence_of_a_first_boot_counterexample(self):
        def trial(a, b, ns):
            return study.shared_limit([dict(gce_samples_ns=[a], peer_samples_ns=[b])], [ns])

        cap = 600_000_000_000
        self.assertIsNone(trial(1_000_000, 1_000_001, 0))
        self.assertIsNone(trial(cap + 1, cap, cap + 2))
        self.assertEqual(trial(cap, cap, cap + 1)["limit_ms"], 600_000)
        self.assertEqual(trial(cap + 1, cap, 1_000_000)["limit_ms"], 1)
        result = trial(1_000_001, 1_000_000, 1_000_000)
        self.assertEqual(result["repeat"]["n"], 1)
        self.assertEqual(result["both"]["n"], 0)

    def test_matches_exhaustive_legal_limits_on_small_panels(self):
        from random import Random

        rng = Random(20261215)

        def sample():
            return rng.randrange(8)*1_000_000 + rng.choice((0, 1))

        for _ in range(50):
            rows = [dict(gce_samples_ns=[sample(), sample()], peer_samples_ns=[sample()]) for _ in range(8)]
            estimates = [sample() for _ in rows]

            def errors(ms):
                limit = ms * 1_000_000
                return sum(all((ns > limit) != (x > limit) for x in row["gce_samples_ns"])
                           for row, ns in zip(rows, estimates, strict=True))

            # No reading or estimate reaches 8 ms. Later limits always pass.
            worst = max(range(1, 9), key=errors)
            result = study.shared_limit(rows, estimates)
            if errors(worst):
                self.assertEqual(result["limit_ms"], worst)
                self.assertEqual(result["first"]["false_pass"] + result["first"]["false_timeout"], errors(worst))
            else:
                self.assertIsNone(result)


class TransferHistory(TestCase):
    def test_preserve_original_seventeen_and_reject_replacements(self):
        data = revision.read(study.FIRST_ARCHIVE)
        for panel, digest in zip(study.FIRST, (
                "197080eea32dfd11db3f1a784c0fd525757a3dfd5374ad3182cde800dfab028b",
                "843faae04596351cf1ac7a71f55d1a1fea78e874e9cd20500d104c9dc303ca89",
                "270c429e800fa9ab76605b4fc4128caa4d4d48f7251abe8b57135ebfc1e74edb",
                "54ca4c18abae1f0a6794f1217e1fdcd8987d9fe43acf502355a5226635c0e755",
        ), strict=True):
            self.assertEqual(model.fingerprint(study.transfer.prior_capture(panel)), digest)
        result = study.score(data, panels=study.FIRST)
        self.assertNotIn("new_inputs", result)
        self.assertNotIn("additional_inputs", result)
        self.assertEqual(model.fingerprint(result),
                         "d87bc7d45f37b3e67e61490d823d57b1b0db697b2c8799a1f47a3d361de40a8f")
        data["rows"][0]["result"]["work_measurement"]["instructions"] += 1
        with self.assertRaisesRegex(ValueError, "changed original"):
            study.score(data, panels=study.FIRST)

    def test_preserve_next_thirty_five_with_original_client_and_order(self):
        for panel, digest in zip(study.SECOND, (
                "a12b5cc4bc673937a275d2e0cb91e46f96adc546963ddedef664a44c3362cc98",
                "f8b455b0c96503a76020fb688b92f4c390d7282b76d03571036e6cad025068e3",
                "7720b39580b18efaea5a3a2f3ba15546ca9870741a67e796e9691b82a03ea989",
        ), strict=True):
            self.assertEqual(model.fingerprint(study.transfer.prior_capture(panel)), digest)
        data = revision.read(study.SECOND_ARCHIVE)
        self.assertEqual(len(data["rows"]), 52)
        result = study.score(data, panels=study.SECOND)
        self.assertNotIn("additional_inputs", result)
        self.assertEqual(result["statuses"], {"Accepted": 35})
        self.assertEqual(result["requests_sha256"], study.SECOND_REQUESTS)
        for route in ("direct", "worker"):
            self.assertEqual(result["new_inputs"]["all"][route]["both_within_30pct"], 25)
        # Enforce even the unscored prefix since it preceded the new requests.
        data["rows"][0]["result"]["work_measurement"]["instructions"] += 1
        with self.assertRaisesRegex(ValueError, "changed original"):
            study.score(data, panels=study.SECOND)

    def test_preserve_additional_inputs_with_original_client_and_prefix(self):
        for panel, digest in zip(study.THIRD, (
                "442612289be2b3bc06e4c89e8300466a7f7bca47025ac482f664cb8a5a25164f",
                "234d991b1d11973f93598d1f56405aee5d08d415a5941357dd9a2a619b1135ce",
                "432d2bc1f10290925c76f6b6493d9d12679ded132e1dfe22a36d85a9f580bd79",
                "51ff8c437f899b5200ba4ff330653f6579076ded7e0a0671d82595b92eafefbf",
        ), strict=True):
            self.assertEqual(model.fingerprint(study.transfer.prior_capture(panel)), digest)
        data = revision.read(study.THIRD_ARCHIVE)
        self.assertEqual(len(data["rows"]), 239)
        result = study.score(data, panels=study.THIRD)
        self.assertNotIn("new_inputs", result)
        self.assertEqual(result["statuses"], {"Accepted": 187})
        self.assertEqual(result["requests_sha256"], study.REQUESTS)
        for route, coverage in (("direct", (95, 133, 153)), ("worker", (98, 132, 153))):
            group = result["additional_inputs"]["all"][route]
            self.assertEqual(tuple(group[f"both_within_{pct}pct"] for pct in (10, 20, 30)), coverage)
        for index in (0, 51, 52, 238):
            with self.subTest(index=index), mock.patch.dict(data["rows"][index], sse_sha256="0" * 64), \
                    self.assertRaisesRegex(ValueError, "changed original"):
                study.score(data, panels=study.THIRD)

    def test_current_client_additional_inputs(self):
        for panel, digest in zip(study.THIRD, (
                "6faa7014df67731cbfcb1e23372f739963a61e3d83200cf94d178f358cfb359c",
                "6571588a144bef13d8a7dcb27360715a0ac36f3e700760dbe6d5e27d2335e0b4",
                "c3121e4a85909de2208643054db817240cba82b0f5775c23698b84bd3eee7457",
                "b5766805b3609e47b48adf5d0173af8132569b1e1a52cac2153a4dc7a973821e",
        ), strict=True):
            self.assertEqual(model.fingerprint(revision.read(panel.ARCHIVE)), digest)


class TransferReplay(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = revision.read(study.ARCHIVE)
        cls.panels = study.registered()
        results = study.compare_additional(revision.read(study.THIRD_ARCHIVE), cls.capture)
        cls.results = results["transfer_worker"]
        cls.changes = results["transfer_transitions"]

    def test_changes_in_the_additional_worker_inputs(self):
        self.assertEqual(self.changes, {
            "10": dict(gained=17, lost=1, binaries=1, inputs=18),
            "20": dict(gained=22, lost=0, binaries=2, inputs=22),
            "30": dict(gained=20, lost=0, binaries=1, inputs=20),
        })
        self.assertEqual(self.results, study.score(self.capture))

    def test_distinct_pairs_and_reference_boundaries(self):
        self.assertEqual(model.fingerprint(self.capture),
                         "e64833e8db2483a40e3947a59824614f55ce778b7de953c4694d071d5af94dc0")
        self.assertEqual([len(rows) for _, rows, _ in self.panels], [6, 6, 2, 3, 9, 6, 20, 70, 67, 33, 17])
        pairs = {(r["binary_sha256"], r["input_sha256"]) for _, rows, _ in self.panels for r in rows}
        self.assertEqual(len(pairs), 239)
        previous = study.order_holdout.prior_pairs()
        self.assertEqual(len(previous), 3139)
        self.assertTrue(pairs.isdisjoint(previous))
        score = self.results
        self.assertEqual(score["authority"], "diagnostic_only")
        self.assertEqual(score["statuses"], {contest.AC: 238, contest.WA: 1})
        self.assertEqual(score["model_sha256"], model.fingerprint(model.read_model()))
        hits_by_panel = ((5, 5), (3, 3), (2, 2), (3, 3), (8, 7), (6, 6),
                         (20, 20), (70, 70), (65, 65), (30, 30), (10, 10))
        drift = (0.05366, 0.62198, 0.00931, 1.53295, 1.66014, 2.2564,
                 3.5824, 7.76585, 3.52495, 2.24256, 1.62843)
        for (panel, specs, _), hits, largest in zip(self.panels, hits_by_panel, drift, strict=True):
            group = score["panels"][panel.ARCHIVE.name.split(".")[0]]
            for key, count in zip(("direct", "worker"), hits, strict=True):
                self.assertEqual((group[key]["n"], group[key]["within_30pct"]), (len(specs), count))
            self.assertEqual(group["max_change_pct"], largest)
            self.assertEqual("third_boot" in group, panel is study.radix_holdout)
        radix = score["panels"]["radix-holdout"]
        self.assertEqual(radix["third_boot"]["worker"]["within_20pct"], 2)
        self.assertEqual(radix["worker_comparisons"]["trials"]["correct"], 12)

    def test_original_new_inputs_on_the_current_client(self):
        results = self.results["new_inputs"]
        for key, bins, n, first, repeat, both in (("all", 19, 35, (34, 33), 33, 33),
                                                 ("known_binaries", 10, 23, (22, 21), 21, 21),
                                                 ("new_binaries", 9, 12, (12, 12), 12, 12)):
            self.assertEqual(results[key]["binaries"], bins)
            for path, hits in zip(("direct", "worker"), first, strict=True):
                group = results[key][path]
                for boot, correct in (("first", hits), ("repeat", repeat)):
                    self.assertEqual((group[boot]["n"], group[boot]["within_30pct"]), (n, correct))
                self.assertEqual(group["both_within_30pct"], both)
        self.assertEqual(results["all"]["inputs"], 13)

    def test_additional_pairs_by_source_use_and_first_boot_duration(self):
        results = self.results["additional_inputs"]
        for key, n, inputs, firsts, repeat, both in (
                ("all", 187, 103, (175, 175), 174, 173),
                ("without_source_anchors", 179, 98, (169, 169), 168, 167),
                ("without_source_anchor_inputs", 178, 97, (168, 168), 167, 166),
                ("wait4 with setarch", 143, 90, (141, 141), 139, 139),
                ("wait4 direct exec", 44, 13, (34, 34), 35, 34),
                ("first below 10 ms", 146, 99, (134, 134), 133, 132),
                ("first 10 to <20 ms", 20, 16, (20, 20), 20, 20),
                ("first >=20 ms", 21, 15, (21, 21), 21, 21)):
            self.assertEqual(results[key]["inputs"], inputs)
            for path, first in zip(("direct", "worker"), firsts, strict=True):
                group = results[key][path]
                self.assertEqual(group["first"]["n"], n)
                self.assertEqual(group["first"]["within_30pct"], first)
                self.assertEqual(group["repeat"]["within_30pct"], repeat)
                self.assertEqual(group["both_within_30pct"], both)
        self.assertEqual(results["all"]["binaries"], 22)
        self.assertEqual(results["wait4 with setarch"]["binaries"], 7)
        self.assertEqual(results["wait4 direct exec"]["binaries"], 16)
        for path, ten, twenty in (("direct", 111, 155), ("worker", 114, 154)):
            metrics = results["all"][path]
            self.assertEqual(metrics["both_within_10pct"], ten)
            self.assertEqual(metrics["both_within_20pct"], twenty)
            self.assertEqual(metrics["within_30pct_by_input"], dict(
                n=103, all_executables=93, mixed=3, none=7, equal_input_pct=92.23))

    def test_hypothetical_integer_deadlines_keep_cohorts_and_measurement_paths_separate(self):
        for cohort, path, ten, twenty, gaps in (
                ("new_inputs", "direct", (32, 27, 3, 4, 20), (35, 31, 0, 0, 31), (10, 10, 18)),
                ("new_inputs", "worker", (32, 27, 2, 4, 21), (35, 31, 0, 0, 31), (9, 10, 17)),
                ("additional_inputs", "direct", (177, 173, 6, 24, 143), (166, 166, 2, 5, 159), (19, 57, 65)),
                ("additional_inputs", "worker", (177, 173, 6, 24, 143), (166, 166, 2, 5, 159), (19, 58, 66))):
            metrics = self.results[cohort]["all"][path]
            for pct, expected in ((10, ten), (20, twenty)):
                first, both, missed, early, correct = expected
                self.assertEqual(metrics[f"hypothetical_{pct}pct_limits"], dict(
                    first_stable_inputs=first, stable_inputs=both, false_pass=missed,
                    false_timeout=early, both_correct=correct))
            missed, early, within = gaps
            self.assertEqual(metrics["hypothetical_integer_ms_gaps"], dict(
                n=missed + early, false_pass=missed, false_timeout=early, both_within_30pct=within))

    def test_one_limit_across_all_additional_inputs(self):
        for path in ("direct", "worker"):
            shared = self.results["additional_inputs"]["all"][path]["hypothetical_shared_limit"]
            self.assertEqual(shared["limit_ms"], 5)
            self.assertEqual(shared["first"], dict(n=178, native_timeouts=75, false_pass=5, false_timeout=4))
            self.assertEqual(shared["repeat"], dict(n=179, native_timeouts=77, false_pass=6, false_timeout=4))
            self.assertEqual(shared["both"], dict(n=176, native_timeouts=75, false_pass=5, false_timeout=4))
            distances = shared["distance_to_limit_pct"]
            self.assertEqual(distances["over_30"]["false_pass"], 0)
            for key, total in shared["both"].items():
                self.assertEqual(sum(group[key] for group in distances.values()), total)

    def test_keep_first_boot_limits_and_check_every_repeat_including_ties(self):
        # The first median gives limits of 9 and 12 ms. A tie passes.
        first = [10_000_001] * 7
        repeat = [9_000_001, *([11_000_000] * 5), 12_000_000]

        def limits(second, estimate):
            row = dict(gce_samples_ns=first, peer_samples_ns=second)
            return study.hypothetical_limits([row], [estimate], 10)

        self.assertEqual(limits(repeat, 9_000_000)["false_pass"], 1)
        self.assertEqual(limits(repeat, 9_000_001)["both_correct"], 1)
        self.assertEqual(limits(repeat, 12_000_000)["both_correct"], 1)
        self.assertEqual(limits(repeat, 12_000_001)["false_timeout"], 1)
        for second in ([9_000_000, *repeat[1:]], [*repeat[:-1], 12_000_001]):
            self.assertEqual(limits(second, 9_000_000), dict(
                first_stable_inputs=1, stable_inputs=0, false_pass=0, false_timeout=0, both_correct=0))

    def test_skip_illegal_limits_without_shifting_subsequent_rows(self):
        # At a 20% margin only the second case has both limits in 1..600,000 ms.
        times = (500_000_000_001, 500_000_000_000, 1_000_000)
        rows = [dict(gce_samples_ns=[ns], peer_samples_ns=[ns]) for ns in times]
        self.assertEqual(study.hypothetical_limits(rows, [1, 600_000_000_000, 1], 20), dict(
            first_stable_inputs=1, stable_inputs=1, false_pass=0, false_timeout=0, both_correct=1))

    def test_one_whole_ms_limit_must_separate_the_estimate_from_both_boots(self):
        def row(name, a, b):
            return dict(binary_sha256=name, input_sha256=name,
                        gce_samples_ns=[a] * 7, peer_samples_ns=[b] * 7)

        # At 10 ms the direct estimates disagree with every reading.
        # One nanosecond in either direction removes the respective gap
        # for the worker, even though one boot alone still has a gap.
        with mock.patch.object(study.capacity_holdout, "prior_pairs", return_value={("old", "other")}):
            results = study.new_inputs([(row("old", 11_000_001, 10_000_001), 10_000_000, 10_000_001),
                                        (row("new", 9_000_000, 10_000_000), 10_000_001, 10_000_000)])
        self.assertEqual(results["all"]["direct"]["hypothetical_integer_ms_gaps"], dict(
            n=2, false_pass=1, false_timeout=1, both_within_30pct=2))
        self.assertEqual(results["all"]["worker"]["hypothetical_integer_ms_gaps"]["n"], 0)

    def test_both_boot_count_requires_the_same_pair_and_includes_equality(self):
        def row(name, a, b):
            return dict(binary_sha256=name, input_sha256=name, gce_samples_ns=[a], peer_samples_ns=[b])

        with mock.patch.object(study.capacity_holdout, "prior_pairs", return_value={("old", "other")}):
            results = study.new_inputs([(row("old", 100, 200), 130, 140), (row("new", 200, 100), 130, 140)])
        for path in ("direct", "worker"):
            result = results["all"][path]
            self.assertEqual(result["first"]["within_30pct"], 1)
            self.assertEqual(result["repeat"]["within_30pct"], 1)
            self.assertEqual(result["both_within_30pct"], 0)

    def test_request_identity_order_and_third_boot(self):
        for field in ("missing", "reversed", "modified", "other_boot"):
            batch = deepcopy(self.capture)
            rows = batch["rows"]
            if field == "missing":
                rows.pop()
            elif field == "reversed":
                rows.reverse()
            elif field == "modified":
                rows[0]["request_sha256"] = "0" * 64
            else:
                batch["radix_samples"][0][0] += 1000
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "requests or order|third Milan boot"):
                study.score(batch)

    def test_reject_reused_response_for_solvers_with_the_same_answer(self):
        data = deepcopy(self.capture)
        first, second = data["rows"][:2]
        # The two inversion counters solve the same input. Their equal
        # stdout must not let one HTTP receipt stand in for both runs.
        self.assertEqual(first["stdout_sha256"], second["stdout_sha256"])
        self.assertNotEqual(first["request_sha256"], second["request_sha256"])
        self.assertNotEqual(first["sse_sha256"], second["sse_sha256"])
        data["rows"][1] = dict(first, request_sha256=second["request_sha256"])
        with self.assertRaisesRegex(ValueError, "reused transfer response"):
            study.score(data)

    def test_preserve_wrong_solver_output_and_request_the_correct_answer(self):
        wrong, = [r for r in self.capture["rows"] if r["result"]["status"] == contest.WA]
        specs = self.panels[2][1]
        spec, = [r for r in specs if r["expected_sha256"] != r["oracle_sha256"]]
        self.assertEqual(wrong["stdout_sha256"], spec["expected_sha256"])
        self.assertNotEqual(wrong["stdout_sha256"], spec["oracle_sha256"])
        data = dict(spec, binary_sha256=digest(b"elf"), input_sha256=digest(b"stdin"))
        with mock.patch.object(study, "references", return_value=[(study.radix_holdout, [data])]), \
                mock.patch.object(study.radix_holdout, "inputs", return_value=[(data, b"elf", b"stdin")]):
            packet, = study.packets(SimpleNamespace(sources=None))
            self.assertEqual(packet[-1], spec["oracle"].encode())
        edited = deepcopy(wrong)
        edited["result"]["status"] = contest.AC
        with self.assertRaisesRegex(ValueError, "verdict"):
            study.worker_replay.checked_work(spec, edited, model.read_model())

    def test_worker_time_cannot_change_score_or_replace_missing_counters(self):
        data = deepcopy(self.capture)
        result = data["rows"][0]["result"]
        result.update(wall_time_ms=15, time_ms=15, cpu_time_ms=12, cpu_time_ns=12_000_000,
                      process_cpu_time_ms=12, cpu_accounting=dict(
                          selected_source="wait_rusage", process_clock_peak_ns=10_000_000,
                          wait_user_ns=11_000_000, wait_system_ns=1_000_000,
                          wait_target_ns=12_000_000, rusage_baseline_ns=0))
        with mock.patch.object(study, "registered", return_value=self.panels):
            self.assertEqual(study.score(data), study.score(self.capture))
            del result["work_measurement"]["activity"]["bounded_hops"]
            with self.assertRaises(ValueError):
                study.score(data)
