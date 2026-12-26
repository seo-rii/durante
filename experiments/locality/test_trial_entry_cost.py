"""Check paired CPU accounting, case resampling and counter comparisons."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_counters, trial_entry_cost as study
from collect import Invalid


def group(base, plus):
    def reading(us):
        return dict.fromkeys(trial_counters.FIELDS, 0) | dict(
            cpu_ns=us * 1000, user_us=us - 1, system_us=1, worker_ns=1_000_000)

    return dict(base=[reading(base), reading(base)], plus=[reading(plus), reading(plus)],
                native=[999_999] * 8)


class PairedCosts(TestCase):
    def test_native_bands_use_both_cpus_and_every_round_including_the_last_control(self):
        rounds = [{cpu: {k: dict(group(8000, 6000), native=[4_000_000] * 8) for k in ("short", "long")}
                   for cpu in (4, 6)} for _ in range(2)]
        rounds[1][6]["long"]["native"][-1] += 1
        bands = study.native_bands(rounds, (4, 6))
        self.assertEqual(bands["up_to_4_ms"]["over_native"], dict(base=2, plus=1.5))
        self.assertEqual(bands["over_4_ms"]["native_runs"], 32)
        self.assertEqual(bands["over_4_ms"]["native_cpu_ns"], 128_000_001)
        rounds[1][6]["long"]["native"].pop()
        with self.assertRaisesRegex(Invalid, "native brackets"):
            study.native_bands(rounds, (4, 6))

    def test_bootstrap_samples_builds_and_inputs_in_name_order(self):
        cases = [(8, 3), (6, 8), (6, 3), (18, 20), (4, 4), (14, 10), (3, 4), (12, 8),
                 (4, 10), (9, 9), (30, 22), (13, 18), (2, 1), (21, 20), (20, 20), (14, 12)]
        groups = {f"case/{i:02}": group(*cases[i]) for i in reversed(range(len(cases)))}
        metered = {k: {a: v[a] for a in ("base", "plus")} for k, v in groups.items()}
        self.assertEqual(study.paired(metered)["total"], 172 / 184)
        lo, hi = study.interval(metered)
        self.assertAlmostEqual(lo, 0.8025458048281828)
        self.assertAlmostEqual(hi, 1.0969805194805193)
        with self.assertRaises(Invalid):
            study.interval({"a": group(2**60, 1)})

    def test_limits_and_noise_stay_within_each_cpu_and_round(self):
        first = {1: {"a": group(100, 99)}, 3: {"a": group(100, 99)}}
        second = {1: {"a": group(400, 392)}, 3: {"a": group(700, 693)}}
        clients = study.CLIENTS["byte"]
        self.assertTrue(study.summarize([first], clients)["accepted"])
        for arm in clients:
            first[1]["a"][arm][1].update(worker_ns=1_000_001, instructions=1)
        report = study.summarize([first, second], clients)
        self.assertEqual(report["overall"]["cpu_ns"], {"base": 2_600_000, "plus": 2_566_000})
        self.assertEqual(report["overall"]["median"], 1283 / 1300)
        self.assertEqual(report["between"]["exact"], 8)
        self.assertEqual(report["within"]["pairs"], 8)
        self.assertEqual(report["within"]["changed"], {"instructions": 2})
        self.assertEqual(report["within"]["different_decisions"], 2)
        self.assertTrue(report["accepted"])

        first[1]["a"]["plus"][1].update(worker_ns=1_000_000, instructions=0)
        changed = study.summarize([first, second], clients)
        self.assertEqual(changed["between"]["changed"], {"instructions": 1})
        self.assertEqual(changed["between"]["different_decisions"], 1)
        self.assertFalse(changed["accepted"])

    def test_each_cpu_median_and_upper_bound_can_independently_veto(self):
        def report(core1, core3):
            groups = {cpu: {i: group(100, p) for i, p in enumerate(costs)}
                      for cpu, costs in ((1, core1), (3, core3))}
            result = study.summarize([groups], study.CLIENTS["gpr"])
            self.assertFalse(result["accepted"])
            return result

        one_slow = report([80], [100])
        self.assertLess(one_slow["interval"][1], 1)
        ties = [100] * 11 + [70] * 10
        many_ties = report(ties, ties)
        self.assertEqual(many_ties["overall"]["median"], 1)
        self.assertLess(many_ties["interval"][1], 1)
        uncertain = report([80, 80, 120], [80, 80, 120])
        self.assertLess(uncertain["overall"]["median"], 1)
        self.assertGreater(uncertain["interval"][1], 1)


class RegisteredCosts(TestCase):
    def assert_complete(self, result, clients, cpus=(1, 3), *, changed=0):
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["cpus"], cpus)
        self.assertEqual((result["cases"], result["metered_launches"], result["native_controls"]),
                         (64, 1024 * len(clients), 2048 * len(clients)))
        self.assertEqual(set(result["comparisons"]), set(clients))
        self.assertEqual(result["deadlines_ms"], [1 << bit for bit in range(12)])
        for name, rounds in result["comparisons"].items():
            self.assertEqual(set(rounds), {"first", "second", "combined"})
            for phase, report in rounds.items():
                self.assertEqual(report["clients"], clients[name])
                self.assertEqual(set(report["cores"]), set(cpus))
                self.assertEqual(report["overall"]["count"], 64)
                for key in ("between", "within"):
                    self.assertEqual(report[key]["pairs"], 512 if phase == "combined" else 256)
                for arm in report["clients"]:
                    self.assertEqual(report["overall"]["cpu_ns"][arm],
                                     sum(core["cpu_ns"][arm] for core in report["cores"].values()))
                eligible = (max(c["total"] for c in report["cores"].values()) <= 0.99
                            and report["overall"]["median"] < 1 and report["interval"][1] < 1
                            and report["between"]["different_decisions"] == 0)
                self.assertEqual(report["accepted"], eligible)
            for cpu in cpus:
                for arm in ("base", "plus"):
                    self.assertEqual(rounds["combined"]["cores"][cpu]["cpu_ns"][arm],
                                     sum(rounds[k]["cores"][cpu]["cpu_ns"][arm] for k in ("first", "second")))
            self.assertEqual(rounds["combined"]["between"]["different_decisions"], changed)

    def test_all_twelve_captures_and_pooled_costs(self):
        result = study.score()
        self.assert_complete(result, study.CLIENTS)
        self.assertEqual(set(result["comparisons"]), {"gpr", "byte", "publish"})
        self.assertFalse(any(v["combined"]["accepted"] for v in result["comparisons"].values()))
        publication = result["comparisons"]["publish"]
        self.assertGreater(publication["first"]["overall"]["total"], 1)
        self.assertTrue(publication["second"]["accepted"])
        self.assertGreater(publication["combined"]["interval"][1], 1)

    def test_lookup_decoder_uses_its_own_control_and_two_rounds(self):
        result = study.score(lookup=True)
        self.assert_complete(result, study.LOOKUP)
        self.assertEqual(set(result["comparisons"]), {"lookup"})
        self.assertEqual(study.LOOKUP["lookup"]["base"], study.trial_gather_pairs.CLIENTS["plus"])
        data = trial_counters.pinned("lookup-cost.json.gz", study.LOOKUP_PIN)
        first, second = data["lookup"]
        with self.assertRaises(Invalid):
            study.checked(data)
        for bad in ([first, first], [first, second[::-1]], [second]):
            with self.assertRaises(Invalid):
                study.checked({"lookup": bad}, pairs=study.LOOKUP)
        with patch.object(trial_counters.revision, "read", return_value={"lookup": [second, first]}):
            with self.assertRaisesRegex(Invalid, "different counter archive"):
                study.score(lookup=True)

    def test_stream_reuses_the_original_cases_on_its_recorded_cpus(self):
        result = study.score(stream=True)
        self.assert_complete(result, study.STREAM, (4, 6))
        self.assertEqual(study.STREAM["stream"]["base"], study.trial_indexed_pairs.CLIENTS["plus"])
        data = trial_counters.pinned("stream-cost.json.gz", study.STREAM_PIN)
        with self.assertRaises(Invalid):
            study.checked(data, pairs=study.STREAM)
        with self.assertRaises(Invalid):
            study.score(lookup=True, stream=True)
        first, second = data["stream"]
        for bad in ([first, first], [first[::-1], second], [second]):
            with self.assertRaises(Invalid):
                study.checked({"stream": bad}, pairs=study.STREAM, cpus=study.STREAM_CPUS)
        with patch.object(trial_counters.revision, "read", return_value={"stream": [second, first]}):
            with self.assertRaisesRegex(Invalid, "different counter archive"):
                study.score(stream=True)

    def test_write_planning_keeps_both_rounds_and_the_original_cpu_totals(self):
        result = study.score(writes=True, breakdown=True)
        self.assert_complete(result, study.WRITES, (4, 6))
        reports = result["comparisons"]["writes"]
        self.assertEqual(study.WRITES["writes"]["base"], study.trial_checked_pairs.CLIENTS["plus"])
        for report in reports.values():
            self.assertFalse(report["accepted"])
            for costs in (report["overall"], *report["cores"].values()):
                for arm in ("base", "plus"):
                    cpu_us = costs["user_us"][arm] + costs["system_us"][arm]
                    self.assertEqual(costs["cpu_ns"][arm], cpu_us * 1000)
        self.assertEqual(reports["combined"]["overall"]["cpu_ns"], dict(base=51_929_164_000, plus=52_079_719_000))
        data = trial_counters.pinned("writes-cost.json.gz", study.WRITES_PIN)
        with self.assertRaises(Invalid):
            study.checked(data, pairs=study.STREAM, cpus=(4, 6))
        with self.assertRaises(Invalid):
            study.score(writes=True, stream=True)
        with patch.dict(data, writes=data["writes"][::-1]), patch.object(
                trial_counters.revision, "read", return_value=data), self.assertRaisesRegex(Invalid, "archive"):
            study.score(writes=True)

    def test_plt_calls_keep_both_complete_rounds_and_all_native_controls(self):
        for cohort, expected in (("updates", {"over_4_ms"}), ("reuse", {"up_to_4_ms", "over_4_ms"})):
            result = study.score(no_plt=cohort, breakdown=True)
            changed = 1 if cohort == "updates" else 0
            self.assert_complete(result, study.PLT, (4, 6), changed=changed)
            self.assertEqual(result["registration"], study.saved.PANELS[cohort].registration)
            combined = result["comparisons"]["plt"]["combined"]
            self.assertEqual(combined["within"]["different_decisions"], changed)
            self.assertFalse(combined["accepted"])
            bands = combined["native_bands"]
            self.assertEqual(set(bands), expected)
            self.assertEqual(sum(b["native_runs"] for b in bands.values()), result["native_controls"])
            self.assertEqual(sum(b["count"] for b in bands.values()), result["cases"])
            for arm in ("base", "plus"):
                for field in ("cpu_ns", "user_us", "system_us"):
                    self.assertEqual(sum(b[field][arm] for b in bands.values()), combined["overall"][field][arm])
        with self.assertRaises(Invalid):
            study.score(no_plt="updates", writes=True)
        with self.assertRaises(Invalid):
            study.score(no_plt="compute")
        data = trial_counters.pinned(*study.PLT_RECORDINGS["updates"])
        _, studies = study.checked(data, pairs=study.PLT, cpus=(4, 6))
        split = studies["plt"][1][4]["rainfall/gcc-split/262144/random"]
        self.assertEqual([r["worker_ns"] for a in ("base", "plus") for r in split[a]],
                         [16_092_501, 16_071_701, 15_958_902, 16_092_501])
        with patch.dict(data, plt=data["plt"][::-1]), patch.object(
                trial_counters.revision, "read", return_value=data), self.assertRaisesRegex(Invalid, "archive"):
            study.score(no_plt="updates")
        with self.assertRaises(Invalid):
            study.checked(data, pairs=study.PLT, cpus=(4, 6), cohort="reuse")

    def test_recording_identity_order_and_reuse(self):
        data = trial_counters.pinned("entry-cost.json.gz", study.PIN)
        first, second = data["gpr"]
        for bad in ([first], [first[::-1], second], [first, first]):
            with patch.dict(data, gpr=bad), self.assertRaises(Invalid):
                study.checked(data)
        run = first[0]
        for change in (dict(cpu=True), dict(clients=study.CLIENTS["byte"])):
            with patch.dict(run["meta"], change), self.assertRaises(Invalid):
                study.checked(data)
        rows = run["rows"]
        # Four native controls precede ABBA. Replacing B by the same
        # observation passes a check of the arm names alone.
        for start, pair in ((4, [rows[5], rows[4]]), (5, [rows[5], rows[5]])):
            changed = rows[:start] + pair + rows[start + 2:]
            with patch.dict(run, rows=changed), self.assertRaises(Invalid):
                study.checked(data)
        with patch.dict(data, gpr=[second, first]), patch.object(trial_counters.revision, "read", return_value=data):
            with self.assertRaisesRegex(Invalid, "different counter archive"):
                study.score()
