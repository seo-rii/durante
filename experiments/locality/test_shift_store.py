"""Check write-only state oracles, sampling and synthetic crossover evidence."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import shift_store as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, layout = spec["case"], spec["layout"]
        repeats[name, arm] += 1
        ns = 100 * repeats[name, arm] * spec["shifts"] * (2 if layout == "serial" else 1)
        ns *= {"fixed": 1, "ring": 2, "linear": 3}[spec["span"]]
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=600_000,
                                   **study.samples(layout))
            if arm == "current":
                pages = spec["active_bytes"] // 4096
                row["activity"].update(activity_v2(), addresses=pages, regions=pages,
                                       pressure_x128=600_000 + spec["shifts"])
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class ShiftStore(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_equal_work_and_shift_substitutions(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "a44b4d6ceb2fd590a2e1f0cf1a28591d295c3a709d7ba91a80afa02b7c9364cf")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual({s["instructions"] for s in specs}, {109_072_436})
        self.assertEqual({s["active_bytes"] * s["passes"] for s in specs}, {16 << 20})
        outputs = defaultdict(set)
        for s in specs:
            outputs[s["layout"], s["span"]].add(s["expected_sha256"])
        self.assertEqual(len(set().union(*outputs.values())), 6)
        self.assertEqual({len(v) for v in outputs.values()}, {1})

    def test_jump_ahead_matches_each_scalar_step_and_overwrite(self):
        def mix(x, distance):
            x ^= 2 * x & 0xffffffff
            return x ^ (x >> distance)

        for layout in study.LANES:
            a, b, c = 0x23456789, 0x5e13ca74, 0xd90b62f3
            buffers = [[0] * n for n in (1, 16, 256)]
            for step in range(256):
                if layout == "serial":
                    a = mix(mix(mix(a, 3), 7), 13)
                else:
                    a, b, c = mix(a, 3), mix(b, 7), mix(c, 13)
                for buffer in buffers:
                    buffer[step % len(buffer)] = a ^ b ^ c
                self.assertEqual(study.state(layout, step + 1), [a, b, c])
            for buffer in buffers:
                expected = pack("<7I", a, b, c, buffer[0], buffer[(len(buffer) - 1) // 2], buffer[-1], 0x13579bdf)
                self.assertEqual(study.output(layout, len(buffer), 256), expected)
        with self.assertRaises(ValueError):
            study.output("serial", 16, 17)

    def test_branch_and_recurrence_positions(self):
        for layout, excess in (("serial", 189888), ("parallel", 0)):
            self.assertEqual(study.samples(layout), dict(blocks=26623, branch_pairs=26618,
                             changes=0, excess_x4=excess))
        hot = study.plan()[2]
        self.assertEqual(len(hot), 26617)
        self.assertEqual(sum(i % 4096 == 4095 for i, _ in hot), 5)
        self.assertEqual(sum(offset < 4 for _, offset in hot), 4128)

    def test_crossover_and_ratios_allow_observation_of_writes(self):
        arms = defaultdict(list)
        for r in self.data["rows"]:
            arms[r["case"]].append(r["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 4200)
        self.assertEqual({r["current_regions"] for r in result["cases"]}, {0, 4, 4096})
        self.assertEqual(result["comparisons"][0]["six_over_three"],
                         dict(native=2, before=1, current=600006 / 600003))
        self.assertEqual(result["matched"][1]["serial_over_parallel"]["native"], 2)
        self.assertEqual(result["footprints"][0]["linear_over_ring"]["native"], 1.5)
        self.assertEqual(result["footprints"][0]["fixed_over_ring"]["native"], 0.5)

    def test_reject_altered_metadata_schedule_and_work(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for field in ("instructions", "movs_entries", "branch_pairs", "changes", "indirect", "excess_x4", "addresses"):
            data = deepcopy(self.data)
            variant = "before" if field == "addresses" else "current"
            for r in data["rows"]:
                if r["case"] == "serial6-ring" and r["variant"] == variant:
                    target = r if field in r else r["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
