"""Check the rotate recurrence, matched work and synthetic crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import rotate_chains as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    reps, rows = Counter(), []
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        ns = reps[name, arm] * (100 if spec["chains"] == 1 else 200)
        row = dict(case=name, arm="native" if arm == "native" else "v15", variant=arm, cpu_ns=ns, wall_ns=3 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=400_000,
                                   **study.samples(spec["layout"], spec["steps"]))
            if arm == "current":
                row["activity"].update(activity_v2(), pressure_x128=300_000 * spec["chains"])
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class RotateChains(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_four_consecutive_intervals(self):
        # Compute from the first seed alone without using any ELF or
        # intermediate checkpoint as input.
        value = 0xB27C39D45A01E6F8
        states = [value]
        mask = (1 << 64) - 1
        for _ in range(4):
            for _ in range(1 << 22):
                rotated = (value << 13) | (value >> 51)
                value = ((rotated + 0x13579BDF) & mask) ^ 0x2468ACE1
            states.append(value)
        self.assertEqual(tuple(states), study.STATES)
        digest = study.benchmark.sha(pack("<4Q", *states[1:]))
        self.assertEqual({s["expected_sha256"] for s in study.cases()}, {digest})

    def test_registration_and_equal_work(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "713b9837fa162a4d654de46f2d37dfcd8643f14584ef62276a616f132a9f0220")
        self.assertEqual({s["case"] for s in specs}, set(study.BINARIES))
        self.assertEqual(len(set(study.BINARIES.values())), 12)
        for steps, instructions in ((4, 67_108_884), (8, 58_720_276), (16, 54_525_972)):
            group = [s for s in specs if s["steps"] == steps]
            self.assertEqual({(s["layout"], s["chains"]) for s in group},
                             {("call", 1), ("call", 4), ("forward", 1), ("forward", 4)})
            for s in group:
                self.assertEqual(s["rounds"] * steps, 1 << 24)
                self.assertEqual(s["instructions"], instructions)
                self.assertEqual(s["input_sha256"], study.benchmark.sha(b""))

    def test_only_forward_guard_and_latch_are_conditional(self):
        last = 6 + 16 * ((1 << 22) - 1)
        targets = [0, 6, 7, 19, 20, 22, last + 13, last + 14, last + 16]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            call = study.samples.__wrapped__("call", 4)
            forward = study.samples.__wrapped__("forward", 4)
        self.assertEqual(call, dict(blocks=9, addresses=0, regions=0, branch_pairs=1, changes=1))
        self.assertEqual(forward, dict(call, branch_pairs=5))
        samples = [study.samples(s["layout"], s["steps"]) for s in study.cases()]
        self.assertEqual(study.model.fingerprint(samples),
                         "89441bb295a8052a97231e1e724d4e1ab90b257a313e13d6b5f35615a781ab29")

    def test_six_orders_and_ratios_without_speed_assumptions(self):
        variants = defaultdict(list)
        for row in self.data["rows"]:
            variants[row["case"]].append(row["variant"])
        for sequence in variants.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, prices: work["pressure_x128"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(len(result["comparisons"]), 6)
        for pair in result["comparisons"]:
            self.assertEqual(pair["serial_over_parallel"], dict(before=1, current=0.25, native=0.5))

    def test_reject_changed_identity_work_and_samples(self):
        for key in ("source_sha256", "binaries_sha256", "cases_sha256", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for field in ("instructions", "blocks", "addresses", "branch_pairs", "changes", "write_evictions"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "call-8-4" and row["variant"] == "current":
                    target = row if field == "instructions" else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
