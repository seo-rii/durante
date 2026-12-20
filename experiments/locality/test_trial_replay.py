"""Check the join of a paired replay with the original native timing references."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import trial_replay as replay
from collect import Invalid


def metered(study):
    original = replay.revision.read(study.archive)
    fresh = [dict(reference=study.digest,
                  metered=dict(meta=run["meta"].copy(),
                               rows=[r.copy() for r in run["rows"] if r["arm"] != "native"]))
             for run in original]
    return fresh, original


class Replay(TestCase):
    def test_reference_roundtrip(self):
        study = replay.STUDIES["unroll"]
        fresh, original = metered(study)
        merged = replay.join(study, fresh, original, study.clients["plus"])
        self.assertEqual(merged["arms"], study.registered_score()["arms"])
        for panel in merged["arms"].values():
            self.assertEqual({row["spec"]["problem"] for pair in panel["timings"].values() for row in pair},
                             {"unroll"})
        self.assertEqual((merged["launches"], merged["native_reused"]), (384, 768))
        changed = fresh[0]["metered"]["rows"][0]
        changed["cpu_ns"] += 1_000
        scored = replay.join(study, fresh, original, study.clients["plus"])
        k = changed["arm"]
        self.assertEqual(scored["arms"][k]["cpu_ns"], merged["arms"][k]["cpu_ns"] + 1_000)

    def test_held_references_are_the_same_for_cpu_and_meter(self):
        rows = [dict(references=[120, 80, 50, 70], estimates=[65, 1000]),
                dict(references=[50, 100, 50, 40], estimates=[50, 1000])]
        original = deepcopy(rows)
        result = replay.absolute_errors(replay.held_pair(rows, 0))
        self.assertEqual(result["cpu"], replay.Fraction(120, 70))
        self.assertEqual(result["durante"], replay.Fraction(70, 65))
        other = replay.held_pair(rows, 1)
        self.assertEqual(other[0]["references"], [80, 120, 50, 70])
        self.assertEqual(other[1]["references"], [100, 50, 50, 40])
        self.assertEqual(replay.absolute_errors(other)["cpu"], 2)
        self.assertEqual(rows, original)
        for i in (-1, 4, 0.5, True):
            with self.assertRaises(Invalid):
                replay.held_pair(rows, i)

    def test_each_native_round_can_be_reserved_without_changing_the_client(self):
        panels = {"unroll": replay.STUDIES["unroll"].registered_score()}
        original = deepcopy(panels)
        seen = set()
        for i in range(8):
            a, b = (replay.summary(panels, arm, hold=i) for arm in ("base", "plus"))
            self.assertEqual(a["held_absolute"]["cpu"], b["held_absolute"]["cpu"])
            self.assertEqual(a["methods"]["cpu"], b["methods"]["cpu"])
            self.assertEqual(a["methods"]["n"], 36)
            seen.add(a["held_absolute"]["cpu"]["worst"])
        self.assertGreater(len(seen), 1)
        self.assertEqual(panels, original)

    def test_reject_mismatched_envelopes(self):
        study = replay.STUDIES["unroll"]
        fresh, original = metered(study)
        candidate = study.clients["plus"]
        with self.assertRaises(Invalid):
            replay.join(study, fresh, original, replay.trial.CONTROL)
        with self.assertRaises(Invalid):
            replay.join(study, fresh, original[::-1], candidate)
        with self.assertRaises(Invalid):
            replay.join(study, fresh[::-1], original, candidate)
        for key in ("machine", "kernel", "registration", "clients"):
            bad = deepcopy(fresh)
            bad[1]["metered"]["meta"][key] = "other"
            with self.assertRaises(Invalid):
                replay.join(study, bad, original, candidate)
        fresh[0]["reference"] = "0" * 64
        with self.assertRaises(Invalid):
            replay.join(study, fresh, original, candidate)
        with self.assertRaises(Invalid):
            replay.score([{}, {}], candidate)

    def test_never_mix_old_or_unmetered_rows(self):
        study = replay.STUDIES["unroll"]
        fresh, original = metered(study)
        for key, wrong in (("arm", "native"), ("case", "missing"), ("stdout_sha256", "0" * 64)):
            bad = deepcopy(fresh)
            bad[0]["metered"]["rows"][0][key] = wrong
            with self.assertRaises(Invalid):
                replay.join(study, bad, original, study.clients["plus"])
        fresh[0]["metered"]["rows"].pop()
        with self.assertRaises(ValueError):
            replay.join(study, fresh, original, study.clients["plus"])

    def test_transfer_runs_use_one_candidate_and_eight_fresh_native_references(self):
        for studies, names in ((replay.UNSEEN, {"midrank", "routecost", "windowmax"}),
                               (replay.PROSPECTIVE, {"districts", "hullarea", "runlength"})):
            with self.subTest(problems=names):
                self.check_direct_runs(studies, names)

    def check_direct_runs(self, studies, names):
        result = replay.transfer_score(studies)
        self.assertEqual(result["candidate"], replay.trial.DISPATCH)
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual(result["launches"], 1728)
        self.assertEqual(set(result["panels"]), names)
        self.assertEqual(len(result["alternative_rounds"]), 7)
        for panel in result["panels"].values():
            base = panel["arms"]["base"]["timings"]
            plus = panel["arms"]["plus"]["timings"]
            self.assertEqual(len(base), 24)
            self.assertEqual(base.keys(), plus.keys())
            for key in base:
                for a, b in zip(base[key], plus[key], strict=True):
                    self.assertEqual(a["references"], b["references"])
                    self.assertEqual(len(a["references"]), 8)
                    self.assertEqual((len(a["estimates"]), len(b["estimates"])), (2, 2))

    def test_disjoint_primary_comparisons(self):
        self.assertTrue(replay.STUDIES.keys().isdisjoint(replay.TRANSFER))
        self.assertTrue(replay.EXTENSION.keys().isdisjoint(replay.STUDIES | replay.TRANSFER))
        self.assertTrue(replay.HOLDOUT.keys().isdisjoint(replay.STUDIES | replay.TRANSFER | replay.EXTENSION))
        studies = replay.STUDIES | replay.TRANSFER | replay.EXTENSION | replay.HOLDOUT
        self.assertTrue(replay.ARITHMETIC.keys().isdisjoint(studies))
        studies |= replay.ARITHMETIC
        for batch in (replay.SEQUENCES, replay.SUSTAINED, replay.COMPLEXITY, replay.THRESHOLDS,
                      replay.AFFINE, replay.ACCESS, replay.TRANSFERS, replay.ARRAYS, replay.RECORDS, replay.ROUTES, replay.QUERIES,
                      replay.LINEAGE, replay.STRINGS, replay.SEARCHES, replay.WORKLOADS, replay.SCANS,
                      replay.STRUCTURES, replay.GRIDS, replay.CHALLENGES, replay.ARRANGEMENTS, replay.DENSITY,
                      replay.UNSEEN, replay.PROSPECTIVE):
            self.assertTrue(batch.keys().isdisjoint(studies))
            studies |= batch
        self.assertEqual(studies.keys(), replay.AXES.keys())
        for name, study in studies.items():
            def contrast_names(timings, pairs, *, choices=False):
                return dict(pairs=list(pairs))

            with self.subTest(study=name), patch.object(replay.trial, "contrasts", contrast_names):
                groups = study.comparisons(None)
                rows = [p for field in replay.AXES[name] for p in groups[field]["pairs"]]
                self.assertEqual(len({frozenset(pair) for pair in rows}), len(rows))
                labels = set(study.labels())
                for left, right in rows:
                    self.assertIn(left, labels)
                    self.assertIn(right, labels)
                    self.assertNotEqual(left, right)

    def test_full_median_and_held_reference_have_separate_thresholds(self):
        def observation(label, refs, estimate):
            return [dict(case=label, references=refs, estimates=[estimate, estimate],
                         work=estimate, spec=dict(problem="digits")) for _ in range(2)]

        # All eight rounds give 199/100. The seven after the held run
        # give 200/100. Only the latter has reached the inclusive cutoff.
        timings = {"a": observation("a", [100] * 8, 100),
                   "b": observation("b", [198] * 4 + [200] * 4, 200)}
        score = replay.trial.contrasts(timings, [("a", "b")], choices=True)
        self.assertEqual(score["thresholds"]["200"]["closer"], 1)
        held = score["first"]["slowdowns"]["200"]
        self.assertEqual((held["slower"], held["cpu"]["detected"], held["durante"]["detected"]),
                         (1, 0, 1))

    def test_cross_build_comparisons(self):
        pairs = []
        for study in replay.TRANSFER.values():
            comparisons = replay.build_pairs(study)
            self.assertCountEqual((key for pair in comparisons for key in pair), study.labels())
            for first, second in comparisons:
                self.assertTrue(first.startswith("gcc-"))
                self.assertEqual(first.split("-", 1)[1], second.split("-", 1)[1])
            pairs.extend(comparisons)
        self.assertEqual(len(pairs), 180)
        with patch.object(replay, "CANDIDATE", replay.trial.CONTROL), self.assertRaisesRegex(Invalid, "client"):
            replay.transfer_score()

    def check_archive(self, digest, base, plus):
        result = replay.registered_score(digest)
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual(result["candidate"], digest)
        self.assertEqual((result["launches"], result["native_reused"]), (9952, 23104))
        self.assertEqual(result["panels"].keys(), replay.STUDIES.keys())
        for arm, reference in (("base", base), ("plus", plus)):
            row = result["aggregate"][arm]
            self.assertEqual((row["absolute"]["n"], row["repeat"]["n"]), (1244, 2488))
            self.assertEqual(row["absolute"]["within"]["130"], reference[0])
            for axis, (n, clear, large, closer), scores in (
                ("methods", (626, 255, 109, 506), reference[1]),
                ("changes", (1432, 520, 228, 1170), reference[2]),
            ):
                group = row[axis]
                big = group["slowdowns"]["200"]
                self.assertEqual((group["n"], group["agreed_125"]["n"], big["slower"], big["closer"]),
                                 (n, clear, large, closer))
                self.assertEqual((group["durante"]["worse_of_two"]["within"]["130"],
                                  group["agreed_125"]["durante"]["both"],
                                  big["durante"]["detected"], big["durante"]["closer"]), scores)
        # The first CPU run gets the same reserved references as each client.
        for axis in ("methods", "changes"):
            a, b = (result["aggregate"][arm][axis] for arm in ("base", "plus"))
            self.assertEqual(a["cpu"], b["cpu"])
            self.assertEqual(a["agreed_125"]["cpu"], b["agreed_125"]["cpu"])
            self.assertEqual(a["slowdowns"]["200"]["cpu"], b["slowdowns"]["200"]["cpu"])

    def test_adaptive_archive(self):
        self.check_archive(replay.trial.ADAPTIVE,
                           (312, (226, 195, 50, 363), (1001, 443, 101, 1127)),
                           (791, (367, 238, 82, 475), (1100, 495, 192, 1127)))

    def test_rejected_unified_archive(self):
        self.check_archive(replay.trial.UNIFIED,
                           (311, (226, 194, 50, 363), (1002, 439, 101, 1127)),
                           (860, (399, 242, 86, 470), (1148, 515, 211, 1123)))

    def test_balanced_archive(self):
        self.check_archive(replay.trial.BALANCED,
                           (312, (226, 195, 50, 363), (1000, 441, 101, 1127)),
                           (861, (400, 242, 87, 471), (1149, 514, 210, 1122)))

    def test_first_transfer_and_all_rounds(self):
        result = replay.transfer_score()
        self.assertEqual(result["candidate"], replay.trial.BALANCED)
        self.assertEqual(result["launches"], 8640)
        self.assertEqual(len(result["alternative_rounds"]), 7)
        for groups in (result["aggregate"], *result["alternative_rounds"]):
            a, b = groups["base"], groups["plus"]
            self.assertEqual(a["held_absolute"]["cpu"], b["held_absolute"]["cpu"])
            for arm in (a, b):
                self.assertEqual(arm["held_absolute"]["durante"]["n"], 360)
                self.assertEqual(arm["absolute"], result["aggregate"]["base" if arm is a else "plus"]["absolute"])
                self.assertEqual(arm["repeat"]["n"], 720)
            for axis, n in (("methods", 180), ("changes", 612), ("builds", 180)):
                self.assertEqual((a[axis]["n"], b[axis]["n"]), (n, n))
                self.assertEqual(a[axis]["cpu"], b[axis]["cpu"])
                self.assertEqual(a[axis]["agreed_125"]["cpu"], b[axis]["agreed_125"]["cpu"])
        first = result["aggregate"]["plus"]
        for axis, cpu, meter, agreed, both in (("methods", 65, 61, 65, 119),
                                              ("changes", 301, 302, 305, 426),
                                              ("builds", 15, 10, 16, 146)):
            group = first[axis]
            clear = group["agreed_125"]
            self.assertEqual((clear["cpu"]["both"], clear["durante"]["both"], clear["n"]),
                             (cpu, meter, agreed))
            self.assertEqual(group["durante"]["worse_of_two"]["within"]["130"], both)
        self.assertEqual(first["held_absolute"]["durante"]["within"]["130"], 81)
        self.assertEqual(first["held_absolute"]["cpu"]["within"]["130"], 306)

    def test_extension_with_child_clock(self):
        result = replay.transfer_score(replay.EXTENSION)
        self.assertEqual(result["candidate"], replay.trial.BALANCED)
        self.assertEqual(result["panels"].keys(), {"echo", "bundles", "closure"})
        self.assertTrue(all(s.isolated_timer for s in replay.EXTENSION.values()))
        self.assertEqual(result["launches"], 3456)
        self.assertEqual(len(result["alternative_rounds"]), 7)
        for groups in (result["aggregate"], *result["alternative_rounds"]):
            a, b = groups["base"], groups["plus"]
            self.assertEqual(a["held_absolute"]["cpu"], b["held_absolute"]["cpu"])
            for arm in (a, b):
                self.assertEqual(arm["held_absolute"]["durante"]["n"], 144)
                self.assertEqual(arm["repeat"]["n"], 288)
            for axis, n in (("methods", 72), ("changes", 228), ("builds", 72)):
                self.assertEqual((a[axis]["n"], b[axis]["n"]), (n, n))
                self.assertEqual(a[axis]["cpu"], b[axis]["cpu"])
                self.assertEqual(a[axis]["agreed_125"]["cpu"], b[axis]["agreed_125"]["cpu"])
        first = result["aggregate"]["plus"]
        for axis, cpu, meter, agreed, both in (("methods", 58, 59, 59, 42),
                                              ("changes", 143, 143, 143, 186),
                                              ("builds", 53, 40, 53, 41)):
            group = first[axis]
            clear = group["agreed_125"]
            self.assertEqual((clear["cpu"]["both"], clear["durante"]["both"], clear["n"]),
                             (cpu, meter, agreed))
            self.assertEqual(group["durante"]["worse_of_two"]["within"]["130"], both)
        self.assertEqual(first["held_absolute"]["cpu"]["within"]["130"], 123)
        self.assertEqual(first["held_absolute"]["durante"]["within"]["130"], 92)

    def test_holdout_after_memory_changes(self):
        result = replay.transfer_score(replay.HOLDOUT)
        self.assertEqual(result["candidate"], replay.trial.PHASE)
        self.assertEqual(result["panels"].keys(), {"skyline", "divisor", "tiles", "reach", "radius"})
        self.assertTrue(all(s.isolated_timer for s in replay.HOLDOUT.values()))
        self.assertEqual(result["launches"], 5760)
        self.assertEqual(len(result["alternative_rounds"]), 7)
        for groups in (result["aggregate"], *result["alternative_rounds"]):
            a, b = groups["base"], groups["plus"]
            self.assertEqual(a["held_absolute"]["cpu"], b["held_absolute"]["cpu"])
            for arm in (a, b):
                self.assertEqual(arm["held_absolute"]["durante"]["n"], 240)
                self.assertEqual(arm["repeat"]["n"], 480)
            for axis, n in (("methods", 120), ("changes", 364), ("builds", 120)):
                self.assertEqual((a[axis]["n"], b[axis]["n"]), (n, n))
                self.assertEqual(a[axis]["cpu"], b[axis]["cpu"])
                self.assertEqual(a[axis]["agreed_125"]["cpu"], b[axis]["agreed_125"]["cpu"])

        first = result["aggregate"]["plus"]
        for axis, count, within in (("methods", 62, 62), ("changes", 160, 288), ("builds", 95, 92)):
            group = first[axis]
            for key in ("cpu", "durante"):
                self.assertEqual(group["agreed_125"][key]["both"], count)
            self.assertEqual(group["agreed_125"]["n"], count)
            self.assertEqual(group["durante"]["worse_of_two"]["within"]["130"], within)
        gaps = first["methods"]["slowdowns"]["200"]
        self.assertEqual((gaps["slower"], gaps["cpu"]["detected"], gaps["durante"]["detected"]),
                         (29, 26, 20))
        self.assertEqual(first["held_absolute"]["cpu"]["within"]["130"], 206)
        self.assertEqual(first["held_absolute"]["durante"]["within"]["130"], 125)

    def test_new_problems_on_short_and_long_inputs(self):
        for batch, size, accuracy, order, ratio, agreed, changes in (
                (replay.SEQUENCES, 96, (55, 56), (15, 80, 22), (32, 134, 27), (38, 47), 160),
                (replay.SUSTAINED, 36, (8, 8), (15, 24, 4), (12, 19, 15), (15, 15), 24),
                (replay.COMPLEXITY, 24, (8, 12), (12, 16, 5), (6, 8, 4), (12, 12), 16),
                (replay.THRESHOLDS, 40, (28, 25), (17, 34, 17), (7, 46, 5), (20, 20), 52),
                (replay.AFFINE, 12, (0, 0), (6, 8, 0), (6, 8, 6), (6, 6), 8),
                (replay.ACCESS, 60, (18, 19), (17, 45, 14), (16, 37, 14), (22, 27), 64),
                (replay.TRANSFERS, 48, (10, 16), (12, 31, 4), (6, 19, 10), (13, 21), 44),
                (replay.ARRAYS, 40, (23, 24), (9, 26, 6), (14, 20, 9), (14, 18), 32),
                (replay.RECORDS, 24, (4, 6), (8, 24, 4), (2, 9, 5), (10, 10), 28),
                (replay.ROUTES, 48, (24, 24), (13, 51, 10), (10, 20, 10), (15, 22), 56),
                (replay.QUERIES, 48, (19, 19), (18, 41, 4), (11, 31, 10), (22, 23), 56),
                (replay.LINEAGE, 24, (4, 8), (6, 21, 0), (7, 19, 10), (8, 12), 28),
                (replay.STRINGS, 48, (11, 11), (16, 44, 12), (13, 31, 7), (21, 24), 56),
                (replay.SEARCHES, 48, (22, 22), (13, 50, 10), (13, 35, 15), (19, 20), 56),
                (replay.WORKLOADS, 48, (16, 15), (18, 41, 10), (11, 20, 11), (22, 23), 56),
                (replay.SCANS, 48, (19, 20), (17, 33, 5), (5, 34, 6), (19, 24), 56),
                (replay.STRUCTURES, 48, (12, 12), (0, 44, 1), (5, 35, 15), (5, 19), 56),
                (replay.GRIDS, 48, (13, 13), (13, 36, 13), (15, 29, 5), (22, 23), 56),
                (replay.CHALLENGES, 96, (31, 30), (25, 79, 19), (28, 50, 24), (37, 42), 112),
                (replay.ARRANGEMENTS, 48, (6, 6), (11, 39, 14), (16, 37, 12), (21, 22), 56),
                (replay.DENSITY, 48, (26, 26), (18, 34, 16), (11, 37, 10), (21, 24), 56)):
            data = replay.transfer_score(batch)
            expected = (replay.trial.WRITEBACK if batch in (replay.ARRANGEMENTS, replay.DENSITY) else
                        replay.trial.BRANCHES if batch in (replay.GRIDS, replay.CHALLENGES) else
                        replay.trial.ADDRESS if batch is replay.STRUCTURES else
                        replay.trial.LAYOUT if batch is replay.SCANS else
                        replay.trial.TRAVERSAL if batch in (replay.SEARCHES, replay.WORKLOADS) else
                        replay.trial.RECURRENCE if batch is replay.STRINGS else
                        replay.trial.RESIDENT if batch is replay.LINEAGE else
                        replay.trial.CURSORS if batch is replay.QUERIES else
                        replay.trial.DEPTH if batch is replay.ROUTES else
                        replay.trial.OVERLAP if batch is replay.RECORDS else
                        replay.trial.FOOTPRINT if batch is replay.ARRAYS else
                        replay.trial.TRAFFIC if batch is replay.TRANSFERS else
                        replay.trial.ROTATION if batch in (replay.AFFINE, replay.ACCESS) else replay.trial.FEEDBACK)
            self.assertEqual(data["candidate"], expected)
            self.assertEqual(data["panels"].keys(), batch.keys())
            self.assertEqual(data["launches"], 24 * size)
            self.assertTrue(all(s.isolated_timer for s in batch.values()))
            a, b = (data["aggregate"][k] for k in ("base", "plus"))
            self.assertEqual(a["held_absolute"]["cpu"], b["held_absolute"]["cpu"])
            self.assertEqual(tuple(s["held_absolute"]["durante"]["within"]["130"] for s in (a, b)), accuracy)
            for name, pairs, hits, near in zip(("methods", "changes", "builds"), (size // 2, changes, size // 2),
                                               order, ratio, strict=True):
                with self.subTest(axis=name, programs=list(batch)):
                    result = b[name]
                    self.assertEqual(result["n"], pairs)
                    self.assertEqual(result["agreed_125"]["durante"]["both"], hits)
                    self.assertEqual(result["durante"]["worse_of_two"]["within"]["130"], near)
                    self.assertEqual(a[name]["cpu"], result["cpu"])
            methods = b["methods"]["agreed"]
            self.assertEqual((methods["durante"]["both"], methods["n"]), agreed)
            clear = (19 if batch is replay.ROUTES else 18 if batch is replay.TRANSFERS else
                     21 if batch in (replay.ACCESS, replay.SCANS, replay.DENSITY) else
                     1 if batch is replay.STRUCTURES else 27 if batch is replay.CHALLENGES else order[0])
            self.assertEqual(b["methods"]["agreed_125"]["n"], clear)

    def test_two_new_arithmetic_problems(self):
        result = replay.transfer_score(replay.ARITHMETIC)
        self.assertEqual(result["candidate"], replay.trial.ARITHMETIC)
        self.assertEqual(result["panels"].keys(), {"fractions", "newton"})
        self.assertTrue(all(s.isolated_timer for s in replay.ARITHMETIC.values()))
        self.assertEqual(result["launches"], 2304)
        for name, hits, ordered, ratios in (("base", 44, (34, 86, 12), (17, 125, 30)),
                                            ("plus", 71, (35, 85, 12), (20, 140, 36))):
            arm = result["aggregate"][name]
            absolute = arm["held_absolute"]["durante"]
            self.assertEqual((absolute["n"], absolute["within"]["130"]), (96, hits))
            for key, n, clear, winners, close in zip(("methods", "changes", "builds"), (48, 160, 48),
                                                      (35, 88, 12), ordered, ratios, strict=True):
                group = arm[key]
                agreed = group["agreed_125"]
                self.assertEqual((group["n"], agreed["n"], agreed["cpu"]["both"]), (n, clear, clear))
                self.assertEqual(agreed["durante"]["both"], winners)
                self.assertEqual(group["durante"]["worse_of_two"]["within"]["130"], close)

    def test_archive_digest_before_join(self):
        with patch.object(replay.revision, "read", return_value=[]), self.assertRaisesRegex(Invalid, "archive"):
            replay.registered_score()
