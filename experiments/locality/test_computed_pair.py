"""Check matched scalar comparisons without using a measured time as an oracle."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack
from unittest import TestCase, mock

from experiments.locality import computed_pair as study
from experiments.locality.test_fixtures import activity_v2


REGIONS = {"near": (260, 260), "scan": (3529, 3508), "random": (3493, 3518)}
CHANGES = {"sorted": 31, "mixed": 3065}


def synthetic():
    native = study.model.native
    rows, repetitions = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        profile, order = spec["profile"], spec["order"]
        computed = spec["form"] == "calculated"
        repetitions[name, arm] += 1
        ns = 100 * repetitions[name, arm] * (2 if computed else 1) * (3 if profile == "random" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            lost = computed and arm == "before"
            regions = REGIONS[profile][study.ORDERS.index(order)]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=16953, branch_pairs=10776,
                                   changes=CHANGES[order], addresses=3661 if lost else 9812,
                                   regions=256 if lost else regions, pressure_x128=400000 if lost else 300000,
                                   **activity_v2(periodic_changes=2, load_delay_x4=4 if lost else 0))
        rows.append(row)
    return dict(meta=study.identity(), cpu=7, model="synthetic", kernel="test", rows=rows)


class ComputedPair(TestCase):
    def test_equal_work_and_two_encodings_per_input(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "3476d12750597b88cb2768bfe09d46516384187cdff37ca4ecb193bacf2c2da0")
        self.assertEqual({(s["visits"], s["instructions"]) for s in specs}, {(4194304, 69468251)})
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 6)
        paired = defaultdict(set)
        for spec in specs:
            paired[spec["input_sha256"], spec["expected_sha256"]].add(spec["form"])
        self.assertEqual(len(paired), 6)
        self.assertTrue(all(forms == {"calculated", "direct"} for forms in paired.values()))

    def test_weighted_sums_include_the_pass_number(self):
        sequence = [5, 2, 0, 4, 1, 3]
        data = pack("<6I", *(64 * i for i in sequence))
        expected = [0, 0]
        for turn, left in enumerate(sequence * 3, 1):
            right = left ^ 1
            expected[left > right] += turn * max(left, right)
        with mock.patch.multiple(study, ROWS=6, ROUNDS=3), mock.patch.object(study, "stdin", return_value=data):
            self.assertEqual(study.answer.__wrapped__("random", "mixed"), pack("<QQ", *expected))

    def test_only_the_two_load_operands_differ(self):
        direct = bytes.fromhex("48 89 df 48 83 c7 20 48 8b 43 00 48 8b 53 08 48 39 d0 77 09")
        computed = bytes.fromhex("48 89 df 48 83 c7 20 48 8b 47 e0 48 8b 57 e8 48 39 d0 77 09")
        study.check_layout(direct, computed)
        for a, b in ((direct, direct), (direct * 2, computed * 2), (direct, computed[:-1] + b"\x08")):
            with self.assertRaisesRegex(ValueError, "different pair layout"):
                study.check_layout(a, b)

    def test_pages_and_visits(self):
        for profile, order in product(study.PROFILES, study.ORDERS):
            counts, index_only, full = study.samples(profile, order)
            self.assertEqual(counts, dict(blocks=16953, branch_pairs=10776, changes=CHANGES[order]))
            self.assertEqual(index_only, dict(addresses=3661, regions=256))
            self.assertEqual(full, dict(addresses=9812, regions=REGIONS[profile][study.ORDERS.index(order)]))

    def test_sample_boundaries_and_shared_pages(self):
        start = 10 + 9 * 262144 + 5
        stop = start + 2 + 16 * 262144
        end = 69468251 - 12
        positions = [0, 9, 10, 18, start - 6, start - 5, start, start + 1]
        for first in (start + 2, stop - 16):
            positions.extend(first + i for i in (0, 2, 3, 8, 9, 11, 12, 15))
        positions.extend((stop, stop + 1, end - 2, end - 1, end, end + 11))
        with mock.patch.object(study, "sample_positions", return_value=positions):
            counts, index_only, full = study.samples.__wrapped__("scan", "sorted")
        self.assertEqual(counts, dict(blocks=30, branch_pairs=11, changes=4))
        self.assertEqual(index_only, dict(addresses=7, regions=2))
        self.assertEqual(full, dict(addresses=11, regions=4))

    def test_six_orders_and_matching_estimates(self):
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 12, 216))
        self.assertEqual({r["pair_samples"] for r in result["cases"]}, {6151})
        self.assertEqual((len(result["matched"]), len(result["comparisons"])), (6, 4))
        for item in result["matched"]:
            self.assertEqual(item["calculated_over_direct"], dict(native=2, before=4 / 3, current=1))
        for item in result["comparisons"]:
            self.assertEqual(item["random_over_scan"], dict(native=3, before=1, current=1))

    def test_reject_unmatched_or_consistently_wrong_captures(self):
        data = synthetic()
        for key in ("pressure_x128", "load_delay_x4"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == "current" and row["case"] == "calculated-random-mixed":
                    row["activity"][key] += 1
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different pair work"):
                study.score(changed)
        for key in ("binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different loop experiment"):
                study.score(dict(data, meta=dict(data["meta"], **{key: None})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for arm, key in product(("before", "current"), ("instructions", "blocks", "changes", "addresses", "regions")):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == arm and row["case"] == "calculated-scan-mixed":
                    target = row if key in row else row["activity"]
                    target[key] += 1
            with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                study.score(changed)
