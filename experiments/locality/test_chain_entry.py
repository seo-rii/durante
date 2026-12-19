"""Check first-hop matching independently of measured pointer-chain timings."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack
from unittest import TestCase, mock

from experiments.locality import chain_entry as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, layout, trips, order = spec["case"], spec["layout"], spec["trips"], spec["order"]
        repeats[name, arm] += 1
        ns = 100 * repeats[name, arm] * (2 if order == "far" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            raw, prediction = study.plan(layout, trips, order)
            pairs = prediction["expected_pairs" if arm == "current" else "baseline_pairs"]
            row.update(study.expected(spec))
            row["locality"] = dict(version=1, serial_pairs=pairs, serial_far=pairs if order == "far" else 0,
                                   parallel_pairs=0, parallel_far=0)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=500_000, **raw)
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=min(raw["changes"], 10)))
        rows.append(row)
    return dict(meta=study.identity(), cpu=3, model="synthetic", kernel="test", rows=rows)


class ChainEntry(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_ring_walk_and_equal_work_pairs(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "4bb978c01e8beeb117df4d3c48d14185be3aa8de5d78b47e9f7d8e8abb6a4c64")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(Counter(s["instructions"] for s in specs), {27_001_254: 4, 22_806_886: 4, 15_991_038: 4})
        for trips, order in product(study.TRIPS, study.STEPS):
            group = [s for s in specs if s["trips"] == trips and s["order"] == order]
            self.assertEqual([s["layout"] for s in group], ["direct", "padded"])
            self.assertEqual(group[0]["expected_sha256"], group[1]["expected_sha256"])
            # Direct traversal of a reduced ring checks the complete cycles
            # and the nonempty tail in the closed-form output oracle.
            ring = [(i + study.STEPS[order]) % 64 for i in range(64)]
            word = total = 0
            for _ in range(816 // trips):
                for _ in range(trips):
                    word = ring[word]
                total += word
            self.assertEqual(study.output(trips, order, 64, 816), pack("<QQ", 8 * word, 8 * total))

    def test_all_sample_positions_and_first_hop_counts(self):
        plans = {s["case"]: study.plan(s["layout"], s["trips"], s["order"]) for s in study.cases()}
        self.assertEqual(study.model.fingerprint(plans),
                         "7310803925fa028b50ac4ffda3fbe759add89f34e27d28fe230310dba5455495")
        for order in study.STEPS:
            for t, old, new, nops in ((2, 0, 1601, 354), (3, 1096, 2081, 264), (16, 2696, 2898, 35)):
                direct = plans[f"direct-{t}-{order}"][1]
                padded = plans[f"padded-{t}-{order}"][1]
                self.assertEqual((direct["baseline_pairs"], direct["expected_pairs"]), (new, new))
                self.assertEqual(padded, dict(baseline_pairs=old, expected_pairs=new,
                                 recovered_pairs=new - old, expected_far=new if order == "far" else 0,
                                 padding_samples=nops))

    def test_ignore_nop_and_exit_but_keep_last_instruction_of_first_hop(self):
        # Offset 2 is padding, 3 and 6 are the first and last instructions
        # of the first hop, 7 starts the next, and 11 starts the exit hop.
        targets = [study.START + i for i in (2, 3, 6, 7, 11, 14, 15)]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            raw, pairs = study.plan.__wrapped__("padded", 3, "far")
        self.assertEqual((raw["addresses"], raw["excess_x4"]), (6, 48))
        self.assertEqual(pairs, dict(baseline_pairs=1, expected_pairs=3, expected_far=3,
                                     recovered_pairs=2, padding_samples=1))

    def test_crossover_median_and_matched_pairs(self):
        arms = defaultdict(list)
        for r in self.data["rows"]:
            arms[r["case"]].append(r["variant"])
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: 100 + work["serial_pairs"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(result["comparisons"][0]["padded_over_direct"],
                         dict(native=1, before=100 / 1701, current=1))
        self.assertEqual(result["matched"][0]["far_over_near"], dict(native=2, before=1, current=1))

    def test_reject_incorrect_pairs_receipts_and_activity(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for arm, field in (("before", "serial_pairs"), ("current", "serial_pairs"), ("current", "serial_far"),
                           ("current", "excess_x4"), ("before", "regions"), ("current", "instructions")):
            data = deepcopy(self.data)
            for r in data["rows"]:
                if r["case"] == "padded-2-near" and r["variant"] == arm:
                    target = r if field in r else r["locality"] if field in r["locality"] else r["activity"]
                    target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
