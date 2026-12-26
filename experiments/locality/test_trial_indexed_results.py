"""Check paired estimates at both grids, keeping the development groups separate."""
from unittest import TestCase

from . import (default_model as model, trial_indexed_results as study, trial_owner_windows,
               trial_ready, trial_ready_windows)
from .device_votes import TLE
from collect import Invalid


class IndexedChanges(TestCase):
    def test_the_peak_alone_does_not_explain_a_timeout(self):
        correction = dict(case="sample/build", ms=16, native=TLE)
        same = dict(corrected=[], regressed=[])
        changed = dict(corrected=[correction], regressed=[])
        statuses = dict(input_limits=dict(changes_to_plus=dict(base=same)),
                        submissions=dict(changes_to_plus=dict(base=changed)))
        row = dict(program=correction["case"], ms=16, pooled=TLE, timeouts=["sample/build/late"])
        replay = dict(rows=[row], results={p: statuses for p in ("original", "repeat", "pooled")})
        times = {"sample/build/late": {"plus": [16_000_001] * 3 + [16_000_000]},
                 "sample/build/early": {"plus": [32_000_000] * 4}}
        matched = study.changes(replay, times)["corrected_timeouts"]
        self.assertEqual(matched, [dict(**correction, matching_inputs=[])])
        times["sample/build/late"]["plus"][-1] += 1
        matched = study.changes(replay, times)["corrected_timeouts"]
        self.assertEqual(matched, [dict(**correction, matching_inputs=["sample/build/late"])])
        replay["results"]["repeat"] = dict(statuses, submissions=dict(changes_to_plus=dict(base=same)))
        with self.assertRaisesRegex(Invalid, "missing from a recording"):
            study.changes(replay, times)

    def test_unregistered_groups_are_rejected_before_scoring(self):
        for key in ("earlier", "reuse", "owner-span-native", "links-grid-windows"):
            with self.assertRaises(Invalid):
                study.score(key)


class IndexedResults(TestCase):
    def test_one_pair_and_one_worker_per_comparison(self):
        for key in ("links-grid", "routing-sum", "owner-span"):
            with self.subTest(key=key):
                report = study.score(key)
                development = key != "owner-span"
                plan = trial_ready_windows if development else trial_owner_windows
                panels = 2 if development else 1
                self.assertEqual(report["group"], key)
                self.assertIs(report["development_only"], development)
                self.assertFalse(report["trusted_verdict_eligible"])
                self.assertEqual(report["clients"], study.clients.CLIENTS)
                self.assertEqual(report["server"], trial_ready.SERVER)
                self.assertEqual(report["model_sha256"], model.FROZEN_SHA256)
                self.assertEqual(report["installed"], model.R1_CLIENT)
                self.assertEqual(report["requests"], plan.REQUESTS_SHA256)
                self.assertEqual(report["unique_streams"], 10240 * panels)
                self.assertEqual(report["native_launches"], 3840 * panels)
                self.assertEqual(report["control_launches"], 768 * panels)
                regular, middle = report["original"], report["windows"]
                self.assertEqual(len(regular["times_ns"]), 64)
                self.assertEqual(regular["worker_receipts"], 256)
                self.assertEqual(regular["direct"]["clients"], report["clients"])
                self.assertEqual(middle["prior_streams"], regular["unique_streams"])
                self.assertEqual(set(middle["by_limit"]), {12, 20, 24, 28})
                self.assertEqual(len(regular["replay"]["rows"]), 64)
                self.assertEqual(len(middle["rows"]), 32)
                for label, grid in (("regular", regular["replay"]), ("windows", middle)):
                    for row in grid["rows"]:
                        samples = [r for n, r in regular["times_ns"].items() if n.startswith(row["program"] + "/")]
                        self.assertEqual(len(samples), 8)
                        for arm in ("installed", "base", "plus"):
                            peaks = list(map(max, zip(*(s[arm] for s in samples), strict=True)))
                            self.assertEqual(peaks, row["peaks_ns"][arm])
                    self.assertEqual(report["changes"][label]["input_limits"],
                                     grid["results"]["pooled"]["input_limits"]["changes_to_plus"]["base"])
                    if not development:
                        self.check_transfer(report["changes"][label], grid, label)

    def check_transfer(self, changes, grid, label):
        """Count the frozen decisions, including the specific late inputs that changed them."""
        program = "lastowner/gcc-direct"
        uniform = f"{program}/2097152/uniform"
        popular = f"{program}/2097152/popular"
        if label == "regular":
            inputs = {(f"{program}/524288/uniform", 8), (uniform, 32)}
            causes = {32: {uniform}}
            counts = ((485, 17, 15), (56, 3, 2))
        else:
            inputs = {(popular, 20), (uniform, 20), (uniform, 24), (uniform, 28)}
            causes = {20: {popular, uniform}, 24: {uniform}, 28: {uniform}}
            counts = ((250, 20, 16), (32, 9, 6))
        self.assertEqual({r["ms"]: set(r["matching_inputs"]) for r in changes["corrected_timeouts"]}, causes)
        expected = dict(input_limits=inputs, submissions={(program, ms) for ms in causes})
        for (unit, fixed), (n, previous, current) in zip(expected.items(), counts, strict=True):
            for reference in grid["results"].values():
                delta = reference[unit]["changes_to_plus"]["base"]
                self.assertEqual(delta["regressed"], [])
                self.assertCountEqual([(r["case"], r["ms"], r["native"]) for r in delta["corrected"]],
                                      [(name, ms, TLE) for name, ms in fixed])
            pooled = grid["results"]["pooled"][unit]
            for arm, missed in (("installed", previous), ("base", previous), ("plus", current)):
                self.assertEqual(pooled["correct_out_of_four"][arm], [missed, 0, 0, 0, n - missed])
                self.assertEqual(pooled["stable_errors"][arm]["missed_timeouts"], missed)
                self.assertEqual(pooled["stable_errors"][arm]["false_timeouts"], 0)
