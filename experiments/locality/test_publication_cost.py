"""Synthetic publication comparisons without live launches or speed thresholds."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase, mock

from experiments.locality import default_model as model, publication_cost as study, revision


def reading(spec, trial, variant):
    cpp = spec["language"] == "CPP20"
    before = (12 if trial == 1 else 2) if cpp else 1
    current = 1 if cpp else 1.25
    native = study.model.native
    activity = dict.fromkeys(native.ACTIVITY, 0)
    activity.update(version=2, blocks=50, periodic_changes=0, write_evictions=0, load_delay_x4=0,
                    overlapped_divides=0, bounded_hops=0)
    return dict(case=spec["case"], arm="v15", round=trial, variant=variant,
                cpu_ns=int((before if variant == "before" else current) * 1e6),
                wall_ns=(15 if variant == "before" else 30) * 1_000_000,
                instructions=500, movs_bytes=0, stos_bytes=0, movs_entries=0, stos_entries=0,
                activity=activity, locality=dict(dict.fromkeys(native.COUNTERS, 0), version=1),
                rep_locality=dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1))


def seal(data):
    data["sha256"] = study.model.fingerprint([data["meta"], data["host"], data["rows"]])
    return data


class Registration(TestCase):
    def test_frozen_timings(self):
        self.assertEqual(model.fingerprint(revision.read(study.ARCHIVE)),
                         "586bd34c2a7746801817fed9f8502c2ef805490238d850662fdf4da2ce37a9f6")


class PublicationCost(TestCase):
    def test_registered_schedule(self):
        panels = study.references()
        self.assertEqual({k: len(v) for k, v in panels.items()}, {"solvers": 40, "expanded": 80})
        orders = list(study.schedule(panels))
        self.assertEqual(len(orders), 720)
        positions = Counter((case["case"], order) for _, case, order in orders)
        self.assertEqual(len(positions), 240)
        self.assertEqual(set(positions.values()), {3})
        for i, (trial, case, order) in enumerate(orders[120:]):
            self.assertEqual(orders[i], (trial - 1, case, order[::-1]))


class SyntheticCost(TestCase):
    def setUp(self):
        first = dict(case="first", language="CPP20", binary_sha256="a", problem="parallel-example")
        second = dict(case="second", language="RUST2024", binary_sha256="b", problem="sort")
        panels = dict(solvers=[first, second], expanded=[dict(first, case="a"), dict(second, case="b"),
                                                        dict(second, case="c")])
        self.enterContext(mock.patch.object(study, "references", return_value=panels))
        self.enterContext(mock.patch.object(study, "BEFORE_SOURCE", "1" * 40))
        self.enterContext(mock.patch.object(study, "BEFORE_CLIENT", "2" * 64))
        rows = [reading(spec, trial, k) for trial, spec, order in study.schedule(panels) for k in order]
        host = dict(cpu=5, model="synthetic", kernel="test", personality=study.NO_RANDOMIZE, affinity=[5])
        self.data = seal(dict(meta=study.identity(panels), host=host, rows=rows))

    def test_medians_rounds_order_and_shared_solver(self):
        result = study.score(self.data)
        group = result["solvers"]
        cpu = group["all"]["cpu"]
        self.assertEqual(cpu["sum_case_medians_ms"], dict(before=3, current=2.25))
        self.assertEqual((cpu["n"], cpu["faster"], cpu["improvement_pct"]), (2, 1, 25))
        self.assertEqual(cpu["round_ratios"], [round(2.25 / 13, 6)] + [0.75] * 5)
        self.assertEqual(cpu["ratio_by_first"], dict(before=round(6.75 / 19, 6), current=0.75))
        self.assertEqual(cpu["round_ratios_by_first"]["before"], [round(1 / 12, 6), 1.25, 0.5, 1.25, 0.5, 1.25])
        self.assertEqual(group["all"]["wall"]["improvement_pct"], -100)
        self.assertEqual(group["cpp"]["cpu"]["ratio"], 0.5)
        self.assertEqual(group["rust"]["cpu"]["ratio"], 1.25)
        self.assertEqual(group["counters"]["workloads"], [])
        cpu = result["expanded"]["all"]["cpu"]
        self.assertEqual(cpu["omit_one_range"], [0.75, 1.25])
        self.assertEqual(cpu["omit_solver_range"], [0.5, 1.25])

    def test_ratio_of_medians_can_hide_slower_pairs(self):
        # A large drift can affect the ratios differently across rounds.
        samples = dict(before=(10, 10, 10, 100, 100, 100), current=(11, 11, 11, 8, 110, 110))
        for row in self.data["rows"]:
            if row["case"] == "second":
                row["cpu_ns"] = samples[row["variant"]][row["round"] - 1] * 1_000_000
        checked = study.score(seal(self.data))["solvers"]["single_thread"]["cpu"]
        self.assertEqual(checked["ratio"], 0.2)
        self.assertEqual(checked["faster_pairs"], 1)
        self.assertEqual(checked["median_case_paired_ratio"], 1.1)

    def test_single_thread_check_keeps_the_registered_cohort(self):
        # Exclude the parallel case even when its counters happen to agree.
        stable = study.score(self.data)["solvers"]["single_thread"]
        self.assertEqual((stable["n"], stable["changed"]), (1, 0))
        self.assertEqual(stable["cpu"]["ratio"], 1.25)
        self.assertEqual(stable["wall"]["ratio"], 2)
        self.assertEqual(stable["cpu_share_pct"], dict(before=33.3333, current=55.5556))
        # A change to one solver, even if perfectly repeatable across
        # rounds, invalidates the same-work comparison for the whole cohort.
        for row in self.data["rows"]:
            if row["case"] == "b" and row["variant"] == "current":
                row["instructions"] -= 1
        panel = study.score(seal(self.data))["expanded"]
        self.assertEqual(panel["all"]["cpu"]["n"], 3)
        single = panel["single_thread"]
        self.assertEqual((single["n"], single["changed"]), (2, 1))
        self.assertIsNone(single["cpu"])
        self.assertIsNone(single["wall"])

    def test_pair_and_repeat_changes_are_both_visible(self):
        for row in self.data["rows"]:
            if row["case"] == "first" and row["round"] == 3 and row["variant"] == "current":
                row["instructions"] += 1
                row["activity"]["pressure_x128"] += 1
                row["locality"]["serial_pairs"] += 1
                row["movs_entries"] += 1
            if row["case"] == "second" and row["round"] == 2:
                row["stos_entries"] = 1
                row["stos_bytes"] = row["rep_locality"]["stos_wide_bytes"] = (1 << 20) + 1
        with self.assertRaises(ValueError):
            study.score(self.data)
        panel = study.score(seal(self.data))["solvers"]
        self.assertEqual(panel["single_thread"]["changed"], 1)
        self.assertIsNone(panel["single_thread"]["cpu"])
        counters = panel["counters"]
        self.assertEqual((counters["pairs"], counters["mismatched_pairs"], counters["changed_from_first_by_variant"]),
                         (12, 1, 3))
        first, second = counters["workloads"]
        self.assertTrue(first["threaded"])
        self.assertFalse(second["threaded"])
        self.assertEqual(second["mismatched_pairs"], [])
        pair, = first["mismatched_pairs"]
        self.assertEqual(pair["round"], 3)
        self.assertEqual(set(pair["fields"]), {"instructions", "activity", "locality", "movs_entries"})

    def test_replay_is_independent_of_later_client_builds(self):
        with mock.patch.object(study.model, "NEW_SOURCE", "9" * 40), \
                mock.patch.object(study.model, "NEW_CLIENT", "8" * 64):
            self.assertEqual(study.identity(study.references()), self.data["meta"])

    def test_reject_same_build_under_two_names(self):
        for key, current in (("BEFORE_SOURCE", study.AFTER_SOURCE), ("BEFORE_CLIENT", study.AFTER_CLIENT)):
            with mock.patch.object(study, key, current), self.assertRaises(ValueError):
                study.identity(study.references())

    def test_reject_resealed_invalid_runs_and_contract(self):
        for key, value in (("clock", 1), ("before", study.AFTER_CLIENT), ("current_source", "bad"),
                           ("reference_sha256", "bad"), ("client_options", []), ("affinity", [6]),
                           ("cpu", True), ("personality", 0), ("kernel", ""), ("variant", "current"),
                           ("case", "second"), ("round", True), ("arm", "v14"), ("instructions", 0),
                           ("wall_ns", True), ("cpu_ns", 0), ("locality", {}), ("activity", {}),
                           ("rep_locality", {}), ("movs_bytes", 1), ("unknown", 1)):
            data = deepcopy(self.data)
            target = next((d for d in (data["meta"], data["host"]) if key in d), data["rows"][0])
            target[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(seal(data))
        rows = self.data["rows"]
        for bad in (rows[:-1], rows + rows[:1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(seal(dict(self.data, rows=bad)))
