"""The cross-language test vector contains only the quantities being checked."""
from collections import Counter
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

from . import (trial_checked_pairs, trial_compute_pairs, trial_counters as counters, trial_gather_pairs,
               trial_indexed_baseline, trial_indexed_pairs, trial_operands, trial_ready_clients, trial_reload_pairs,
               trial_saved_update, trial_stride_history, trial_stride_pairs, trial_terminal_pairs, trial_tested_pairs,
               trial_tested_reads, trial_uniform_pairs, trial_update_pairs as updates)
from collect import Invalid


class Counters(TestCase):
    def test_pricing_is_independent_of_host_timings(self):
        f = counters.model.read_model()
        row = counters.revision.read(counters.model.HERE / "adaptive-cases.json.gz")["rows"][0]
        first = counters.vector("case", row, f)
        for fields in (dict(cpu_ns=1000, wall_ns=1000), dict(cpu_ns=10**15, wall_ns=10**16)):
            self.assertEqual(first, counters.vector("case", dict(row, **fields), f))
        self.assertEqual(first["expected_ns"], 28_823_959)
        self.assertEqual(set(first), {"case", "expected_ns", *counters.FIELDS})
        with self.assertRaisesRegex(Invalid, "estimate"):
            counters.vector("case", dict(row, estimate_ns=row["estimate_ns"] + 1), f)

    def test_archive_and_distinct_repeats(self):
        with self.assertRaisesRegex(Invalid, "archive"):
            counters.pinned("adaptive-cases.json.gz", "0" * 64)
        row = counters.revision.read(counters.model.HERE / "adaptive-cases.json.gz")["rows"][0]
        buf = StringIO()
        with patch.object(counters, "batches", return_value=[("first", [row, row]), ("second", [row])]):
            self.assertEqual(counters.export("adaptive", buf), 3)
        rows = list(map(json.loads, buf.getvalue().splitlines()))
        self.assertEqual(len({v.pop("case") for v in rows}), 3)
        self.assertEqual(rows, [rows[0]] * 3)

    def test_dispatch_exports_both_clocks_without_using_host_times(self):
        row = counters.revision.read(counters.model.HERE / "dispatches.json.gz")[0]["rows"]
        row = next(r for r in row if r["arm"] == "plus")
        frozen = counters.model.read_model()
        result = counters.vector("dispatch/test", row, frozen)
        self.assertEqual(set(result), {"case", "expected_ns", "expected_worker_ns", *counters.FIELDS})
        self.assertNotEqual(result["expected_ns"], result["expected_worker_ns"])
        self.assertEqual(result, counters.vector("dispatch/test", dict(row, cpu_ns=1, wall_ns=2), frozen))
        self.assertTrue(set(counters.ROW_TRIALS).isdisjoint(counters.device_candidates.PINS))
        for label in ("rows", *counters.ROW_TRIALS):
            name = label + "/test"
            self.assertEqual(dict(result, case=name),
                             counters.vector(name, dict(row, cpu_ns=2, wall_ns=3), frozen))
            for wrong in (label, label + "-old/test", "other/" + name):
                self.assertNotIn("expected_worker_ns", counters.vector(wrong, row, frozen))
        for name in ("short/test", "feedback/test"):
            self.assertNotIn("expected_worker_ns", counters.vector(name, row, frozen))
        with self.assertRaisesRegex(ValueError, "unknown row trial"):
            list(counters.row_batches("row-total-old"))

    def test_entry_export_prices_each_measurement_once(self):
        source = next(iter(counters.row_batches("entry")))[1][:4]
        frozen = counters.model.read_model()
        expected = [counters.vector(f"entry/paired/0/{i}/{r['arm']}/{r['case']}", r, frozen)
                    for i, r in enumerate(source)]
        buf = StringIO()
        with patch.object(counters, "batches", return_value=[("paired/0", source)]), \
                patch.object(counters.model, "features", side_effect=AssertionError("priced again")):
            self.assertEqual(counters.export("entry", buf), 4)
        self.assertEqual(list(map(json.loads, buf.getvalue().splitlines())), expected)

    def test_entry_vectors_keep_every_run_in_capture_order(self):
        batches = list(counters.batches("entry"))
        self.assertEqual([key for key, _ in batches], ["paired/0", "paired/3"])
        for _, rows in batches:
            self.assertEqual(len(rows), 4 * 1964)
            self.assertEqual(Counter(r["arm"] for r in rows), {"base": 3928, "plus": 3928})
            self.assertEqual(rows[0]["arm"], rows[3]["arm"])
            self.assertNotEqual(rows[0]["arm"], rows[1]["arm"])

    def test_origin_vectors_keep_metered_repeats_only(self):
        common = {"paired/0": 1964, "paired/3": 1964, "transfer/1": 24, "transfer/2": 24}
        controls = {"controls/1": 46, "controls/2": 46}
        walks = {"walk/1": 12, "walk/2": 12, "roads/1": 12, "roads/2": 12}
        full = walks | {"transducer/1": 24, "transducer/2": 24}
        warm = full | controls | {"scales/1": 40, "scales/2": 40}
        total = warm | {"codebook/1": 24, "codebook/2": 24}
        layouts = total | {"branches/1": 24, "branches/2": 24}
        for name, extra in (("origins", controls), ("cadence", controls), ("index-walk", walks),
                            ("record-walk", full), ("table-loop", full), ("warm-rows", warm),
                            ("row-total", total), ("tree-rows", layouts), ("loop-rows", layouts),
                            ("final-rows", layouts)):
            with self.subTest(name=name):
                sizes = common | extra
                batches = dict(counters.batches(name))
                self.assertEqual(batches.keys(), sizes.keys())
                for label, records in batches.items():
                    self.assertEqual(len(records), 4 * sizes[label])
                    self.assertEqual({r["arm"] for r in records}, {"base", "plus"})
                    counts = Counter((r["case"], r["arm"]) for r in records)
                    self.assertEqual(set(counts.values()), {2})

    def test_holdout_keeps_both_metered_passes_and_no_native_times(self):
        for name, key, family, endings in (("row-holdout", "xornearest", "xornearest", {"local", "global"}),
                                           ("row-xor-count", "count", "xor-count", {"one", "all"})):
            batches = dict(counters.batches(name))
            self.assertEqual(batches.keys(), {f"{key}/1", f"{key}/2"})
            for rows in batches.values():
                self.assertEqual(len(rows), 24 * 4)
                self.assertEqual({r["arm"] for r in rows}, {"base", "plus"})
                self.assertEqual({r["case"].split("/")[0] for r in rows}, {family})
                self.assertEqual({r["case"].split("/")[-1] for r in rows}, endings)
                self.assertEqual(set(Counter((r["arm"], r["case"]) for r in rows).values()), {2})

    def test_new_panel_exports_unadjusted_clocks_for_each_direct_client(self):
        self.check_direct_panel("changes", ("linehaul", "suffixorder", "roomkeys"), ("1", "2"), 72)
        self.check_direct_panel("keyslots", ("keyslots",), ("1", "3"), 40)

    def check_direct_panel(self, panel, problems, cpus, cases):
        frozen = counters.model.read_model()
        name = "row-" + panel
        captures = dict(counters.batches(name))
        output = StringIO()
        self.assertEqual(counters.export(name, output), 8 * cases)
        rows = list(map(json.loads, output.getvalue().splitlines()))
        self.assertEqual(len({r["case"] for r in rows}), 8 * cases)
        groups = Counter()
        for row in rows:
            family, key, cpu, index, arm, problem, label = row["case"].split("/", 6)
            self.assertEqual((family, key), (name, panel))
            self.assertIn(cpu, cpus)
            self.assertIn(int(index), range(4 * cases))
            self.assertIn(arm, ("base", "plus"))
            self.assertIn(problem, problems)
            groups[cpu, arm, problem, label] += 1
            self.assertEqual(set(row), {*counters.FIELDS, "case", "expected_ns", "expected_worker_ns"})
            original = captures[f"{key}/{cpu}"][int(index)]
            self.assertEqual((original["case"], original["arm"]), (problem + "/" + label, arm))
            self.assertEqual(counters.vector(row["case"], original, frozen), row)
        self.assertEqual(len(groups), 4 * cases)
        self.assertEqual(set(groups.values()), {2})

    def test_scalar_update_vectors_keep_both_metered_passes_per_panel_cpu_and_arm(self):
        panels = ("paired", "branches", "xornearest", "changes", "address", "motion", "updates")
        self.check_metered_passes("row-updates", updates, panels, 17_824)

    def test_operand_vectors_keep_both_metered_passes_per_panel_cpu_and_arm(self):
        panels = ("paired", "branches", "xornearest", "changes", "updates", "keyslots", "operands")
        self.check_metered_passes("row-operands", trial_operands, panels, 18_016)

    def test_compute_vectors_include_both_repetitions_and_the_read_only_control(self):
        panels = ("paired", "branches", "xornearest", "changes", "updates", "keyslots", "operands", "compute")
        self.check_metered_passes("row-compute", trial_compute_pairs, panels, 18_528)

    def test_saved_vectors_keep_both_orders_including_the_two_new_problems(self):
        panels = ("paired", "branches", "xornearest", "changes", "updates", "keyslots", "operands", "compute", "reuse")
        self.check_metered_passes("row-saved", trial_saved_update, panels, 19_040)

    def test_read_diagnostic_keeps_each_metered_pass_on_cpus_zero_and_two(self):
        self.check_metered_passes("row-tested", trial_tested_reads, ("reuse",), 512, cpus=("0", "2"))

    def test_all_two_load_and_lookup_inputs_keep_both_clocks(self):
        panels = (*trial_saved_update.PANELS, "links-grid")
        self.check_metered_passes("row-tested-pairs", trial_tested_pairs, panels, 19_552)
        self.check_metered_passes("row-gather", trial_gather_pairs, (*panels, "routing-sum"), 20_064)

    def test_indexed_vectors_cover_the_three_pairs_of_problems(self):
        panels = ("links-grid", "routing-sum", "owner-span")
        self.check_metered_passes("row-indexed", trial_indexed_pairs, panels, 1_536, cpus=("0", "2"))

    def test_direct_installed_comparison_includes_worker_ineligible_cases(self):
        self.check_metered_passes("row-indexed-baseline", trial_indexed_baseline, trial_saved_update.PANELS,
                                  19_040, cpus=("0", "2"))

    def test_guarded_lookup_clocks_use_the_direct_cpus_on_both_groups(self):
        self.check_metered_passes("row-checked", trial_checked_pairs, ("owner-span", "ids-steps"),
                                  1_024, cpus=("4", "6"))
        self.check_metered_passes("row-reload", trial_reload_pairs, ("ids-steps", "join-pairs"),
                                  1_024, cpus=("4", "6"))

    def test_both_clocks_on_the_same_pair_across_ten_problems(self):
        groups = ("links-grid", "routing-sum", "owner-span", "ids-steps", "join-pairs")
        self.check_metered_passes("row-ready-clients", trial_ready_clients, groups, 2_560, cpus=("4", "6"))

    def test_final_access_pair_includes_the_two_independent_problems(self):
        groups = ("links-grid", "routing-sum", "owner-span", "ids-steps", "join-pairs", "price-flow")
        self.check_metered_passes("row-terminal", trial_terminal_pairs, groups, 3_072, cpus=("4", "6"))

    def test_checked_cursors_include_both_new_problems(self):
        groups = (*trial_terminal_pairs.PANELS, "depot-zone")
        self.check_metered_passes("row-stride", trial_stride_pairs, groups, 3_584, cpus=("4", "6"))

    def test_checked_cursors_in_the_original_schedules_include_unmatched_inputs(self):
        self.check_metered_passes("row-stride-history", trial_stride_history, trial_saved_update.PANELS,
                                  19_040, cpus=("4", "6"))

    def test_same_client_across_both_workers_includes_unmatched_inputs(self):
        groups = (*trial_saved_update.PANELS, *trial_terminal_pairs.PANELS)
        self.check_metered_passes("row-uniform", trial_uniform_pairs, groups, 22_112, cpus=("4", "6"))

    def check_metered_passes(self, name, study, panels, count, *, cpus=None):
        expected = {(key, cpu, arm, spec["name"]): 2
                    for key in panels for spec in study.cases(key)
                    for cpu in (cpus or (("0", "2") if key in ("address", "motion") else ("1", "3")))
                    for arm in ("base", "plus")}
        output = StringIO()
        self.assertEqual(counters.export(name, output), count)
        output.seek(0)
        groups, positions = Counter(), Counter()
        fields = {*counters.FIELDS, "case", "expected_ns", "expected_worker_ns"}
        for row in map(json.loads, output):
            self.assertEqual(row.keys(), fields)
            family, key, cpu, index, arm, case = row["case"].split("/", 5)
            self.assertEqual(family, name)
            self.assertEqual(index, str(positions[key, cpu]))
            positions[key, cpu] += 1
            groups[key, cpu, arm, case] += 1
        self.assertEqual(groups, expected)

    def test_row_vectors_include_both_reports_and_exclude_native_runs(self):
        panels = dict(counters.batches("rows"))
        self.assertEqual(len(panels), 2 * (61 + 1))
        self.assertEqual(sum(map(len, panels.values())), 15_136 + 48)
        for cpu in (0, 2):
            self.assertEqual(len(panels[f"paired/{cpu}/copied_rows"]), 24)
        for label, rows in panels.items():
            self.assertEqual({r["arm"] for r in rows}, {"base", "plus"}, label)
            counts = Counter((r["case"], r["arm"]) for r in rows)
            self.assertEqual(set(counts.values()), {2}, label)

    def test_candidate_sources_and_counts(self):
        for name, expected, transfer in (("adaptive", 14488, 0), ("unified", 14488, 0),
                                         ("balanced", 18968, 22), ("phase", 21224, 12),
                                         ("arithmetic", 21912, 4), ("feedback", 23864, 18),
                                         ("rotation", 24728, 12), ("traffic", 25464, 8),
                                         ("footprint", 25976, 6), ("overlap", 26424, 4),
                                         ("depth", 27000, 6),
                                         ("cursors", 27384, 4),
                                         ("resident", 27960, 6),
                                         ("recurrence", 28536, 6),
                                         ("traversal", 29688, 12),
                                         ("layout", 30072, 4),
                                         ("address", 30456, 4),
                                         ("branches", 32280, 22),
                                         ("writeback", 33048, 8)):
            with self.subTest(candidate=name):
                batches = list(counters.batches(name))
                self.assertEqual(sum(len(rows) for _, rows in batches), expected)
                long_rows = dict(batches).get("long", [])
                if name in counters.sapphire_pair.CAPTURES:
                    self.assertEqual(len(long_rows), 160)
                    self.assertEqual({row["arm"] for row in long_rows}, {"base", "plus"})
                else:
                    self.assertEqual(long_rows, [])
                fresh = [(label, rows) for label, rows in batches if label.startswith("transfer/")]
                self.assertEqual(len(fresh), transfer)
                for _, rows in fresh:
                    self.assertEqual({r["arm"] for r in rows}, {"base", "plus"})
                    counts = {}
                    for row in rows:
                        key = row["case"], row["arm"]
                        counts[key] = counts.get(key, 0) + 1
                    self.assertEqual(set(counts.values()), {2})
