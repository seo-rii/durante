"""Check launcher separation, native pairing and the use of a single CPU clock."""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from . import trial_clock as clock
from collect import Invalid


class NativeClock(TestCase):
    def test_measure_reads_the_child_and_rejects_failed_or_wrong_runs(self):
        case = clock.benchmark.Case(Path("/program"), b"a\x00b", clock.benchmark.sha(b"3"))
        run = dict(pid=18, launcher=dict(pid=17), reaped=True, error=None, timed_out=False,
                   output_limit=False, exit_code=0, stderr=b"", stdout=b"3",
                   metrics=dict(user_seconds=0.002, system_seconds=0.000123, cpu_seconds=0.002123,
                                wall_seconds=0.003, peak_rss_kib=72))

        def sample(exe, path, command, *, stdin):
            self.assertEqual((exe, path, command), ("timer", "usage", [case.binary]))
            self.assertEqual(stdin.read(), case.stdin)
            return run

        with patch.object(clock.overhead, "run_sample", side_effect=sample):
            self.assertEqual(clock.measure(case, "timer", "timer", "usage"),
                             dict(stdout_sha256=case.stdout_sha256, user_us=2000, system_us=123,
                                  wall_ns=3000000, peak_kib=72))
            for field, value, message in (("pid", 17, "launcher"), ("stdout", b"4", "wrong answer"),
                                          ("timed_out", True, "failed child")):
                with self.subTest(field=field), patch.dict(run, {field: value}):
                    with self.assertRaisesRegex(Invalid, message):
                        clock.measure(case, "timer", "timer", "usage")

    def test_each_transfer_input_has_both_orders_and_identical_commands(self):
        for study in clock.PANELS["transfer"].values():
            for cpu in clock.CPUS:
                original = [name for name, arm in study.schedule(cpu) if arm == "native"]
                rows = list(clock.schedule(study, cpu, True))
                orders = defaultdict(Counter)
                for name, (a, first), (b, second) in zip(original, rows[::2], rows[1::2], strict=True):
                    self.assertEqual((a, b), (name, name))
                    self.assertCountEqual([first, second], ["timer", "direct"])
                    orders[name][first] += 1
                self.assertTrue(all(freq == dict(timer=4, direct=4) for freq in orders.values()))
                self.assertEqual(list(clock.schedule(study, cpu, False)), [(k, "timer") for k in original])
            self.assertNotEqual(next(clock.schedule(study, 0, True))[1], next(clock.schedule(study, 2, True))[1])

    def test_exact_integer_components_and_delivery(self):
        study = clock.PANELS["transfer"]["border"]
        name = next(iter(study.labels()))
        subset = replace(study, schedule=lambda cpu: [(name, "native")] * 2)
        digest = study.plan()["samples"][name.split("/", 1)[1]]["stdout"]
        original = dict(registration=study.registration, rows=[
            dict(case=k, launch=launch, stdout_sha256=digest, peak_kib=0,
                 user_us=i, system_us=4, wall_ns=1_000_000)
            for i, (k, launch) in enumerate(clock.schedule(subset, 0, True))])
        self.assertEqual(clock.validate_panel(original, subset, 0, True),
                         dict(timer={name: [4_000, 7_000]}, direct={name: [5_000, 6_000]}))
        with self.assertRaises(Invalid):
            clock.validate_panel(original, subset, 2, True)
        for field, item in (("case", "extra"), ("launch", "direct"), ("stdout_sha256", "0" * 64),
                            ("wall_ns", 0), ("peak_kib", -1), ("system_us", 0), ("system_us", True),
                            ("user_us", 1.0), ("user_us", 1 << 64), ("other", 0)):
            bad = deepcopy(original)
            bad["rows"][0][field] = item
            with self.subTest(field=field), self.assertRaises(Invalid):
                clock.validate_panel(bad, subset, 0, True)
        with self.assertRaises(Invalid):
            clock.validate_panel(dict(original, rows=original["rows"][1:]), subset, 0, True)

    def test_child_clock_cannot_be_read_as_direct_or_vice_versa(self):
        old = clock.PANELS["transfer"]["digits"]
        sample = clock.revision.read(old.archive)[0]
        new = replace(old, isolated_timer=True)
        plan = old.plan()
        frozen = clock.model.read_model()
        with self.assertRaisesRegex(Invalid, "launch"):
            new.checked(sample, 0, plan, frozen)
        sample["meta"].update(timer=clock.BINARY, timer_source=clock.SOURCE)
        with self.assertRaisesRegex(Invalid, "protocol"):
            old.checked(sample, 0, plan, frozen)
        for r in sample["rows"]:
            r.update(user_us=r["cpu_ns"] // 1_000, system_us=0, peak_kib=0)
        self.assertEqual(new.checked(sample, 0, plan, frozen).keys(), set(old.labels()))
        sample["rows"][-1]["system_us"] = 1
        with self.assertRaisesRegex(Invalid, "total"):
            new.checked(sample, 0, plan, frozen)
        sample["meta"]["timer"] = "0" * 64
        with self.assertRaisesRegex(Invalid, "launch"):
            new.checked(sample, 0, plan, frozen)

    def test_replacement_discards_old_scores_and_keeps_estimates(self):
        panel = clock.PANELS["transfer"]["digits"].registered_score()
        arm = panel["arms"]["plus"]
        rows = arm["timings"]
        times = [{k: [i] * 8 for k in rows} for i in (31, 37)]
        new = clock.replace_references(panel, times)
        self.assertEqual(new["arms"]["plus"]["methods"], dict(pairs=arm["methods"]["pairs"]))
        self.assertNotIn("absolute", new["arms"]["plus"])
        for name, target in new["arms"].items():
            for key, data in target["timings"].items():
                for index, row in enumerate(data):
                    old = panel["arms"][name]["timings"][key][index]
                    self.assertNotEqual(old["references"], row["references"])
                    self.assertEqual(row, dict(old, references=times[index][key]))
        with self.assertRaises(Invalid):
            clock.replace_references(panel, times[:1])
        times[1][next(iter(rows))].pop()
        with self.assertRaises(Invalid):
            clock.replace_references(panel, times)
        times[1].popitem()
        with self.assertRaises(Invalid):
            clock.replace_references(panel, times)

    def test_reject_unpinned_or_missing_launchers(self):
        with self.assertRaises(Invalid):
            clock.score("development", launch="direct")
        with patch.object(clock.revision, "read", return_value=[]), \
                patch.object(clock, "PINS", {"transfer": {0: "0" * 64}}), self.assertRaises(Invalid):
            clock.read("transfer", 0)

    def test_reject_mismatched_protocol_or_relabelled_panel(self):
        raw = clock.read("transfer", 0)
        for key, value in (("cpu", 2), ("cpu", False), ("timer", clock.SOURCE), ("source", clock.BINARY),
                           ("child_env", {}), ("aslr_disabled", True), ("aslr_disabled", 0), ("kernel", "")):
            changed = dict(raw, meta={**raw["meta"], key: value})
            with self.subTest(field=key, value=value), self.assertRaises(Invalid):
                clock.validate("transfer", changed, 0)
        with self.assertRaises(Invalid):
            clock.validate("development", raw, 0)
        raw["panels"]["border"]["registration"] = raw["panels"]["ranking"]["registration"]
        with self.assertRaisesRegex(Invalid, "different native panel"):
            clock.validate("transfer", raw, 0)
        with patch.object(clock.revision, "read", return_value=raw), self.assertRaisesRegex(Invalid, "capture"):
            clock.read("transfer", 0)

    def test_paired_differences_use_matched_rounds(self):
        groups = clock.impact()
        self.assertEqual(sum(r["pairs"] for r in groups.values()), 5760)
        self.assertEqual(groups["border/0"], dict(pairs=768, user_us=-202.5, system_us=3230,
                                                  cpu_us=2675, peak_kib=52740))
        self.assertEqual(groups["range_min/2"], dict(pairs=384, user_us=102, system_us=5083,
                                                     cpu_us=5558.5, peak_kib=180792))

    def check_scores(self, result, original, launches, cases, within, orders):
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual(result["candidate"], clock.replay.trial.BALANCED)
        self.assertEqual(result["native_launches"], launches)
        self.assertEqual(result["panels"].keys(), original["panels"].keys())
        for name, panel in result["panels"].items():
            for arm, values in panel["arms"].items():
                before = original["panels"][name]["arms"][arm]["timings"]
                for case, rows in values["timings"].items():
                    self.assertEqual([r["estimates"] for r in rows], [r["estimates"] for r in before[case]])
        a, b = result["aggregate"]["base"], result["aggregate"]["plus"]
        for arm, scores in result["aggregate"].items():
            for key in ("cpu_ns", "repeat"):
                self.assertEqual(scores[key], original["aggregate"][arm][key])
        self.assertEqual(a["held_absolute"]["cpu"], b["held_absolute"]["cpu"])
        self.assertEqual(b["held_absolute"]["cpu"]["n"], cases)
        stats = ((a, "cpu"), (a, "durante"), (b, "durante"))
        self.assertEqual(tuple(r["held_absolute"][k]["within"]["130"] for r, k in stats), within)
        for axis, n, clear, hits in orders:
            for r in (a, b):
                self.assertEqual((r[axis]["n"], r[axis]["agreed_125"]["n"]), (n, clear))
            self.assertEqual(tuple(r[axis]["agreed_125"][k]["both"] for r, k in stats), hits)

    def test_paired_transfer_clocks_keep_identical_estimates(self):
        original = clock.replay.transfer_score()
        timer = clock.score("transfer", original=original)
        direct = clock.score("transfer", launch="direct", original=original)
        self.assertEqual((timer["launcher"], direct["launcher"]), ("timer", "direct"))
        self.check_scores(timer, original, 5760, 360, (266, 145, 145), [
            ("methods", 180, 97, (92, 91, 91)),
            ("changes", 612, 380, (366, 371, 371)),
            ("builds", 180, 27, (23, 17, 17)),
        ])
        self.check_scores(direct, original, 5760, 360, (241, 51, 51), [
            ("methods", 180, 64, (63, 60, 60)),
            ("changes", 612, 279, (266, 277, 277)),
            ("builds", 180, 10, (10, 6, 6)),
        ])
        runs = [clock.read("transfer", cpu) for cpu in clock.CPUS]
        runs[1]["meta"]["kernel"] = "another kernel"
        with patch.object(clock, "read", side_effect=runs), self.assertRaisesRegex(Invalid, "different host"):
            clock.score("transfer", original=original)

    def test_development_clock_includes_every_native_round(self):
        original = clock.replay.registered_score()
        timer = clock.score("development", original=original)
        self.check_scores(timer, original, 23104, 1244, (1006, 388, 743), [
            ("methods", 626, 313, (306, 242, 289)),
            ("changes", 1432, 550, (536, 476, 539)),
        ])
        for name, panel in timer["panels"].items():
            count = {"walk": 10, "orbit": 12}.get(name, 8)
            for pair in panel["arms"]["plus"]["timings"].values():
                self.assertEqual([len(row["references"]) for row in pair], [count, count])
