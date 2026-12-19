"""Validate the two-read experiment independently of client timings."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import paired_reads as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, form = spec["case"], spec["form"]
        repeats[name, arm] += 1
        ns = 100 * repeats[name, arm] * (tuple(study.STEPS).index(form) + 1)
        if spec["destination"] == "separate":
            ns *= 2
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=600_000,
                                   **study.samples(form))
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=12),
                                       pressure_x128=600_000 + spec["left_step"])
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class PairedReads(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_same_work_and_designated_controls(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "c7e96711aa68f427ee884540cc5c14bccb41ac75baee1605d6a1962f297b8d10")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 16)
        self.assertEqual({(s["instructions"], s["visits"]) for s in specs}, {(67_223_596, 8_388_608)})
        self.assertEqual(Counter(s["form"] for s in specs if s["candidate"]),
                         {"forward4": 2, "reverse4": 2, "forward8": 2})
        for s in specs:
            args = pack("<iii", s["left_step"], s["right_step"], s["destination"] == "separate")
            self.assertEqual(study.benchmark.sha(args), s["input_sha256"])

    def test_complete_memory_after_repeated_stores(self):
        # Iterate directly rather than combining all passes algebraically.
        for form, (a, b) in study.STEPS.items():
            for destination in study.DESTINATIONS:
                left = list(range(1, 33))
                right = list(range(7, 103, 3))
                out = [0] * 32
                target = left if destination == "inplace" else out
                for _ in range(3):
                    for i in range(8):
                        x = (i if a > 0 else 7 - i) * abs(a) // 4
                        y = (i if b > 0 else 7 - i) * abs(b) // 4
                        target[x] = left[x] + right[y]
                expected = pack("<32I64x32I64x32I", *left, *right, *out)
                self.assertEqual(study.output(form, destination, rows=8, rounds=3), expected)

    def test_samples_and_loop_exits(self):
        for form in study.STEPS:
            self.assertEqual(study.samples(form), dict(blocks=16405, branch_pairs=16378, changes=56,
                             addresses=16368, regions=2 if form in ("forward12", "forward16") else 1))
        self.assertEqual(study.plan()[2], 16340)
        end = study.START + study.SPAN
        targets = [study.START, study.START + 4, end - 3, end - 2, end + 4]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            counters, visits, steps = study.plan.__wrapped__()
        self.assertEqual((visits, steps), ((0, 511, 0), 2))
        self.assertEqual(counters, dict(blocks=5, addresses=3, branch_pairs=2, changes=2))

    def test_crossover_median_and_ratios_in_either_direction(self):
        arms = defaultdict(list)
        for r in self.data["rows"]:
            arms[r["case"]].append(r["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"], result["sampled_steps"]), (16, 288, 16340))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(result["comparisons"][0]["over_forward4"],
                         dict(native=2, before=1, current=599996 / 600004))
        self.assertEqual(result["matched"][3]["separate_over_inplace"], dict(native=2, before=1, current=1))

    def test_reject_altered_receipts_schedule_and_counters(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for field in ("instructions", "movs_entries", "addresses", "regions", "changes", "indirect", "excess_x4"):
            data = deepcopy(self.data)
            for r in data["rows"]:
                if r["case"] == "forward4-inplace" and r["variant"] == "current":
                    target = r if field in r else r["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
        data = deepcopy(self.data)
        for r in data["rows"]:
            if r["variant"] == "current":
                r["activity"]["version"] = 1
                del r["activity"]["periodic_changes"], r["activity"]["write_evictions"]
                del r["activity"]["load_delay_x4"], r["activity"]["overlapped_divides"], r["activity"]["bounded_hops"]
        with self.assertRaisesRegex(ValueError, "activity version"):
            study.score(data)
