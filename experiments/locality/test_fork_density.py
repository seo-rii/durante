"""Independent checks for adjacent forks, including chance matches."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import accumulate, permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import fork_density as study, revision
from experiments.locality.test_fixtures import activity_v2


COUNTS = dict(blocks=16_376, addresses=0, regions=0, branch_pairs=16_370,
              indirect=13_260, divides=0, excess_x4=0)
CHANGES = {"balanced": (6580, 6576, 6601), "biased": (5071, 4960, 5092),
           "sparse": (2907, 2819, 2880), "coupled": (4621, 4574, 4517)}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, order = spec["case"], spec["order"]
        repeats[name, arm] += 1
        factor = {"repeat": 1, "fragments": 4, "shuffled": 2}[order]
        ns = repeats[name, arm] * 100 * factor
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            changes = CHANGES[spec["group"]][study.ORDERS.index(order)]
            periodic = 100 * (factor if arm == "current" else 1)
            row["activity"] = dict(**COUNTS, changes=changes, pressure_x128=500_000,
                                   **activity_v2(periodic_changes=periodic))
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class ForkDensity(TestCase):
    def test_only_a_repeated_order_earns_the_periodic_discount(self):
        captured = study.score(revision.read(study.ARCHIVE))
        self.assertEqual(len(captured["cases"]), 12)
        for row in captured["cases"]:
            with self.subTest(case=row["case"]):
                self.assertEqual(row["current_periodic_changes"] > 0, row["order"] == "repeat")

    def test_joint_outcomes_and_independent_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "96b5dcd7dc756c73c708b015506a0c85e2c75120267dffa613e62cd30d9ff02b")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 12)
        joint = {"balanced": [16, 16, 16, 16], "biased": [36, 12, 12, 4],
                 "sparse": [49, 7, 7, 1], "coupled": [28, 4, 4, 28]}
        for s in specs:
            group, order = s["group"], s["order"]
            data = study.stdin(group, order)
            self.assertEqual((len(data), data[-1]), (65_536, 3))
            self.assertEqual(Counter(data), {i: 1024 * v for i, v in enumerate(joint[group])})
            self.assertEqual(s["joint"], [data.count(i) for i in range(4)])
            self.assertEqual(s["input_sha256"], study.benchmark.sha(data))
            self.assertEqual((s["visits"], s["instructions"]), (4_194_304, 67_108_888))
            # Each signed outcome contributes to every following prefix.
            sums = []
            for mask in (1, 2):
                first = sum(accumulate(-1 if v & mask else 1 for v in data))
                net = sum(-1 if v & mask else 1 for v in data)
                sums.append(64 * first + 65_536 * net * sum(range(64)))
            self.assertEqual(s["expected_sha256"], study.benchmark.sha(pack("<2q", *sums)))

    def test_varying_successors_and_short_window_collisions(self):
        paths = {}
        for spec in study.cases():
            group, order = spec["group"], spec["order"]
            self.assertEqual(spec["period_blocks"], 192 if order == "repeat" else 196_608)
            self.assertEqual(study.samples(group, order),
                             dict(COUNTS, changes=CHANGES[group][study.ORDERS.index(order)]))
            # Expand the actual site visits. The first test selects one
            # of two sources for the second test and either can reach
            # either latch. Exactly two of every three visits can vary.
            data = study.stdin(group, order)
            pcs = bytes(pc for v in data for pc in (0, 1 + v % 2, 3 + v // 2))
            successors = defaultdict(set)
            for a, b in zip(pcs, pcs[1:] + pcs[:1], strict=True):
                successors[a].add(b)
            self.assertEqual(successors, {0: {1, 2}, 1: {3, 4}, 2: {3, 4}, 3: {0}, 4: {0}})
            circular = pcs + pcs[:64]
            for width in (32, 64):
                count = len({circular[i:i + width] for i in range(0, len(pcs), 3)})
                self.assertEqual(count, spec[f"paths_{width}"])
                paths[group, order, width] = count
        self.assertEqual(paths["balanced", "shuffled", 32], 64_462)
        self.assertEqual(paths["sparse", "shuffled", 32], 13_189)
        self.assertEqual(paths["sparse", "shuffled", 64], 57_941)

    def test_six_orders_receipts_and_ratios(self):
        prior = study.transfer
        with mock.patch.multiple(study.model, NEW_SOURCE=prior.BEFORE_COMPARISONS,
                                 NEW_CLIENT=prior.BEFORE_COMPARISONS_CLIENT):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]),
                         (prior.BEFORE_COMPARISONS, prior.BEFORE_COMPARISONS_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["periodic_changes"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual(len(result["comparisons"]), 4)
        for item in result["comparisons"]:
            self.assertEqual(item["shuffled_over_repeat"], dict(native=2, before=1, current=2))
            self.assertEqual(item["shuffled_over_fragments"], dict(native=0.5, before=1, current=0.5))
            self.assertEqual(item["fragments_over_repeat"], dict(native=4, before=1, current=4))

    def test_reject_changed_program_schedule_samples_and_unstable_discount(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: ""})))
        rows = data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=changed))
        for field in ("instructions", "stos_entries", *COUNTS, "changes", "write_evictions", "load_delay_x4"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "sparse-shuffled" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "before")["activity"]["periodic_changes"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
