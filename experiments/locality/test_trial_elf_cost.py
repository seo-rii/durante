"""Check launch overhead separately from the host CPU cost of each guest."""
from unittest import TestCase

from . import default_model as model, trial_elf_cost as study
from collect import Invalid


class SharedLaunch(TestCase):
    def test_balance_input_counts_and_reverse_cpu_order(self):
        one, three = (list(study.schedule(cpu)) for cpu in study.CPUS)
        self.assertEqual(len(one), 216)
        self.assertEqual(sum(len(item["cases"]) for item, _ in one), 1536)
        for start in range(0, len(one), 4):
            left = one[start:start + 4]
            other = len(three) - start - 4
            right = three[other:other + 4]
            self.assertEqual([i["name"] for i, _ in left + right], [left[0][0]["name"]] * 8)
            a, b = ("batch", "separate") if start % 8 else ("separate", "batch")
            self.assertEqual([arm for _, arm in left + right], [a, b, b, a, b, a, a, b])
            for item, arm in left:
                parts = study.commands(item, arm)
                self.assertEqual(len(parts), 4 if arm == "separate" else 1)
                self.assertEqual([s for group in parts for s in group], item["cases"])
        with self.assertRaises(Invalid):
            list(study.schedule(4))

    def test_replay_both_cpus_and_all_command_and_guest_timers(self):
        result = study.score()
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["reports"].keys(), {1, 3})
        for panels in result["reports"].values():
            for key, groups in (("one_input", 48), ("eight_inputs", 6)):
                report = panels[key]
                self.assertEqual((report["groups"], report["pairs"]), (groups, 384))
                for arm, n in (("separate", 8), ("batch", 2)):
                    totals = report["totals"][arm]
                    self.assertEqual((totals["guests"], totals["commands"]), (384, n * groups))
                    self.assertGreater(totals["cpu_ns"], totals["metered_ns"])
                    self.assertGreater(totals["wall_ns"], 0)

    def test_reject_reordered_guests_incomplete_output_and_wrong_estimates(self):
        cpu = study.CPUS[0]
        data = study.trial_counters.pinned(f"elf-cost-cpu{cpu}.json.gz", study.PINS[cpu])
        job, _ = next(study.schedule(cpu))
        row = next(r for r in data["rows"][:4] if r["arm"] == "batch")
        command, = row["commands"]
        specs, rows, frozen = job["cases"], command["rows"], model.read_model()
        study.check_command(command, specs, cpu, frozen)
        wrong = dict(rows[0], estimated_cpu_ns=rows[0]["estimated_cpu_ns"] + 1)
        for bad in (dict(command, rows=rows[:-1]), dict(command, rows=rows[::-1]),
                    dict(command, rows=[wrong, *rows[1:]]), dict(command, wall_ns=1),
                    dict(command, user_us=0, system_us=0)):
            with self.assertRaises(Invalid):
                study.check_command(bad, specs, cpu, frozen)
        with self.assertRaises(Invalid):
            study.check_command(command, specs, study.CPUS[1], frozen)

    def test_crossings_within_one_command_style_stay_separate(self):
        def shot(mode, ns):
            return dict(case="test", arm=mode, commands=1, wall_ns=100, cpu_ns=80, metered_ns=50,
                        projections=[ns])
        a, b = shot("separate", 4_000_000), shot("batch", 4_000_001)
        unchanged = study.comparison([a, b, b, a])
        self.assertEqual((unchanged["changed_decisions"], unchanged["changed_on_repeat"]), (2, 0))
        split = study.comparison([a, b, dict(b, projections=[4_000_000]), a])
        self.assertEqual((split["changed_decisions"], split["changed_on_repeat"]), (1, 1))
