"""Test input registration, instruction oracles and schedule across assembly controls."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from . import (assembly_clock, fanout_clock, forwarding_clock, fp_units_clock, phase_replay,
               sweeps_clock, walk_measure as trial)
from collect import Invalid


PANELS = (sweeps_clock.STUDY, fanout_clock.STUDY, forwarding_clock.STUDY, fp_units_clock.STUDY)


class Assembly(TestCase):
    def test_small_panels_keep_rotating_after_the_last_input(self):
        for study in phase_replay.PATTERNS.values():
            with self.subTest(name=study.archive.name):
                count = len(study.labels())
                self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=trial.BRANCHES))
                first, second = (study.schedule(cpu) for cpu in trial.CPUS)
                self.assertEqual(first[:8 * count], second[:8 * count][::-1])
                # The final two coordinates describe the four treatments.
                groups = [key.rsplit("/", 2)[0] for key, arm in first if arm == "native"]
                initial = groups[:count:4]
                self.assertEqual(len(set(initial)), count // 4)
                for r in range(8):
                    k = r % len(initial)
                    self.assertEqual(groups[r * count:(r + 1) * count],
                                     [s for s in initial[k:] + initial[:k] for _ in range(4)])

    def test_registration_and_order(self):
        for study, n in zip(PANELS, (16, 24, 16, 32), strict=True):
            with self.subTest(archive=study.archive.name):
                plan = study.plan()
                names = study.labels()
                problem, = study.commands
                self.assertEqual(len(names), n)
                self.assertEqual(set(names), {problem + "/" + k for k in plan["samples"]})
                self.assertTrue(all(s["instructions"] > 0 for s in plan["samples"].values()))
                a, b = [study.schedule(cpu) for cpu in trial.CPUS]
                self.assertEqual(a[:8*n], b[:8*n][::-1])
                for key, count in (("native", 8), ("base", 2), ("plus", 2)):
                    for order in (a, b):
                        self.assertEqual(Counter(label for label, arm in order if arm == key),
                                         dict.fromkeys(names, count))
                for axis, pairs in plan["comparisons"].items():
                    self.assertTrue(pairs, axis)
                    self.assertEqual(len(pairs), len({frozenset(pair) for pair in pairs}))
                    for left, right in pairs:
                        self.assertNotEqual(left, right)
                        self.assertIn(left, plan["samples"])
                        self.assertIn(right, plan["samples"])

    def test_repeated_pattern_estimates_and_distinctions(self):
        values = {}
        for name, study in phase_replay.PATTERNS.items():
            capture = study.registered_score()
            self.assertEqual(capture["launches"], 24 * len(study.labels()))
            for label, pair in capture["arms"]["plus"]["timings"].items():
                self.assertTrue(label.startswith(name + "/"))
                ns = [t for row in pair for t in row["estimates"]]
                self.assertEqual(ns, [ns[0]] * 4, label)
                values[label] = ns[0]
        self.assertEqual(len(values), 84)
        # An equivalent copy must not extend a chain. Independent work
        # eventually competes for issue slots, even beside that chain.
        for length in ("short", "long"):
            times = {v for k, v in values.items() if k.startswith("copies/") and f"/{length}/" in k}
            self.assertEqual(len(times), 1)
        for chain in ("add", "imul"):
            for work in (0, 4, 8, 12, 16, 24, 32):
                key = f"issue/{work}/{chain}"
                self.assertEqual(values[key + "/mov"], values[key + "/lea"])
            self.assertLess(values[f"issue/0/{chain}/mov"], values[f"issue/32/{chain}/mov"])
        for size in (256, 2048, 16384):
            for loop in ("map", "filter"):
                self.assertLess(values[f"gates/{size}/periodic/{loop}"], values[f"gates/{size}/shuffled/{loop}"])
        for size in (512, 32768, 1048576):
            for check in ("plain", "checked"):
                self.assertGreater(values[f"tiered/{size}/linked/{check}"], values[f"tiered/{size}/split/{check}"])

    def test_fp_operations_at_equal_work(self):
        study = fp_units_clock.STUDY
        data = study.registered_score()
        self.assertEqual(data["launches"], 768)
        for side in ("base", "plus"):
            result = data["arms"][side]
            self.assertEqual(result["repeat"]["worst"], 1)
            for axis, within, detected in (("operations", 1, 0), ("dependencies", 12, 12)):
                group = result[axis]
                self.assertEqual((group["n"], group["error"]["within"]["130"]), (16, within))
                threshold = group["thresholds"]["200"]
                self.assertEqual((threshold["slower"], threshold["durante"]["detected"]),
                                 (16, detected))

    def test_missing_or_duplicate_treatments(self):
        source = fanout_clock.fanout
        cases = source.SAMPLES
        for bad in (cases[:-1], (cases[1], *cases[1:]), cases[::2]):
            sample = SimpleNamespace(SOURCE=source.SOURCE, SAMPLES=bad)
            with self.assertRaisesRegex(Invalid, "assembly control"):
                assembly_clock.study(sample, None, None, "", "")

    def test_instruction_and_output_tampering(self):
        frozen = trial.model.read_model()
        for study in (*PANELS, *phase_replay.PATTERNS.values()):
            if study in phase_replay.PATTERNS.values():
                client = trial.BRANCHES
            else:
                client = trial.PHASE if study is fp_units_clock.STUDY else trial.BALANCED
            self.assertEqual(study.clients, dict(base=trial.CONTROL, plus=client))
            run = trial.revision.read(study.archive)[0]
            plan = study.plan()
            self.assertTrue(all(s["instructions"] > 0 for s in plan["samples"].values()))
            study.checked(run, 0, plan, frozen)
            for field in ("instructions", "stdout_sha256"):
                bad = deepcopy(run)
                target = next(row for row in bad["rows"] if row["arm"] == "plus")
                if field == "instructions":
                    target[field] += 1
                else:
                    target[field] = "0" * 64
                with self.subTest(archive=study.archive.name, field=field), self.assertRaises(Invalid):
                    study.checked(bad, 0, plan, frozen)
