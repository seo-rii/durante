"""Check the finite list oracle, matched work and synthetic crossover reports."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack
from unittest import TestCase, mock

from experiments.locality import linked_update as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, form = spec["case"], spec["form"]
        repeats[name, arm] += 1
        ns = 100 * repeats[name, arm] * (study.FORMS.index(form) + 1)
        if spec["order"] == "mixed":
            ns *= 3
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            raw, visits, tails = study.plan(spec["bits"])
            heads = len(visits)
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, pressure_x128=200_000,
                                   indirect=heads, addresses=heads + (tails if form == "reload" else 0), **raw)
            if arm == "current":
                row["activity"].update(activity_v2(periodic_changes=min(1, raw["changes"]),
                                                   load_delay_x4=study.delay(spec["bits"], spec["order"])))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class LinkedUpdate(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_registration_and_equal_setup_per_pair(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "5a05e0a157985d29a608d525c2dbeb61352e9ee41d6ae121da547eb35cf90049")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 18)
        self.assertEqual(Counter(s["instructions"] for s in specs), {18_334_781: 6, 18_325_637: 6, 18_325_574: 6})
        self.assertEqual({s["updates"] for s in specs}, {516096})
        self.assertEqual({s["active_bytes"] * s["passes"] for s in specs}, {64 << 20})
        for b, order in product(study.BITS, study.ORDERS):
            group = {s["form"]: s for s in specs if s["bits"] == b and s["order"] == order}
            self.assertEqual(len({s["instructions"] for s in group.values()}), 1)
            self.assertEqual(group["update"]["expected_sha256"], group["reload"]["expected_sha256"])
            self.assertNotEqual(group["update"]["expected_sha256"], group["shadow"]["expected_sha256"])

    def test_direct_unlink_matches_reverse_suffix_oracle(self):
        n = 1024
        for order, (mul, add) in study.ORDERS.items():
            original = [(i * mul + add) % n for i in range(n)]
            p, cycle = 0, set()
            for _ in range(n):
                cycle.add(p)
                p = original[p]
            self.assertEqual((p, len(cycle)), (0, n))
            for form in study.FORMS:
                links, shadow = original.copy(), [0] * n
                p = total = 0
                for _ in range(504):
                    previous = p
                    q = links[p]
                    successor = links[q]
                    total += q
                    if form == "shadow":
                        shadow[p] = successor
                    else:
                        links[p] = successor
                    p = links[p] if form == "reload" else successor
                self.assertNotEqual(p, 0)
                self.assertEqual((links[p], shadow[p]), (original[p], 0))
                fields = [total * 1024, p, links[0], shadow[0], links[previous], shadow[previous], links[p], shadow[p]]
                self.assertEqual(study.output(form, 10, order), pack("<8Q", *(64 * x for x in fields)))

    def test_delay_ignores_adjacent_nodes_and_counts_cold_endpoints(self):
        self.assertEqual([study.delay(b, "linear") for b in (10, 17, 20)], [0, 0, 0])
        self.assertEqual([study.delay(b, "mixed") for b in (10, 17, 20)], [336, 66_144, 672_736])

    def test_positions_around_call_and_return(self):
        for b, count, pairs, changes, heads, tails in ((10, 4482, 3856, 2, 497, 785),
                                                       (17, 4480, 3851, 0, 481, 769),
                                                       (20, 4480, 3856, 0, 481, 768)):
            actual, visits, latches = study.plan(b)
            self.assertEqual(actual, dict(blocks=count, branch_pairs=pairs, changes=changes))
            self.assertEqual((len(visits), latches), (heads, tails))
        first = study.START + 6 + 12 * 1024
        with mock.patch.object(study, "sample_positions", return_value=range(first, first + 11)):
            _, heads, tails = study.plan.__wrapped__(10)
        self.assertEqual((heads, tails), ((0, 0, 0, 0), 6))

    def test_crossover_ratios_and_unconstrained_current_link_counts(self):
        data = deepcopy(self.data)
        arms = defaultdict(list)
        for r in data["rows"]:
            arms[r["case"]].append(r["variant"])
            if r["variant"] == "current" and r["case"] == "update-10-linear":
                r["locality"]["serial_pairs"] = 1
        for order in arms.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", return_value=100):
            result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (18, 324))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(result["cases"][0]["current_serial_pairs"], 1)
        self.assertEqual(result["comparisons"][0]["mixed_over_linear"], dict(native=3, before=1, current=1))
        self.assertEqual(result["matched"][0]["reload_over_update"]["native"], 2)
        self.assertEqual(result["matched"][1]["update_over_shadow"]["native"], 1 / 3)

    def test_reject_changed_receipts_order_and_work(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for field in ("instructions", "stos_entries", "branch_pairs", "indirect", "addresses",
                      "changes", "load_delay_x4"):
            data = deepcopy(self.data)
            for r in data["rows"]:
                arm = "current" if field == "load_delay_x4" else "before"
                if r["case"] == "reload-17-mixed" and r["variant"] == arm:
                    target = r if field in r else r["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
