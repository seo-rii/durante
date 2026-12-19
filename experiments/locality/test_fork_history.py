"""Verify exact fork streams, outcomes and an artificial six-order replay."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import accumulate, permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import fork_history as study
from experiments.locality.test_fixtures import activity_v2


COUNTS = dict(blocks=27643, addresses=0, regions=0, branch_pairs=27633,
              indirect=18437, divides=0, excess_x4=0)


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        group = {"independent": 1, "paired": 2, "locked": 3}[spec["group"]]
        factor = {"repeat": 2, "fragments": 4, "shuffled": 1}[spec["order"]]
        ns = repeats[name, arm] * 100 * group * factor
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            changes = study.samples(spec["group"], spec["skew"], spec["order"])["changes"]
            periodic = 100 * (group * factor if arm == "current" else 1)
            row["activity"] = dict(**COUNTS, changes=changes, pressure_x128=500_000,
                                   **activity_v2(periodic_changes=periodic))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class ForkHistory(TestCase):
    def test_histograms_and_weighted_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "3ad17f1565604df1abad7869e145048546b6ebadef576c300c1da2d7773f19f4")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 18)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 18)
        self.assertEqual({s["instructions"] for s in specs}, {113_246_234})
        self.assertEqual({s["visits"] for s in specs}, {4_194_304})
        for spec in specs:
            group, skew, order = spec["group"], spec["skew"], spec["order"]
            data = study.stdin(group, skew, order)
            self.assertEqual((len(data), data[-1]), (65536, 7))
            p = 1 if skew == "balanced" else 3
            n = {"independent": 3, "paired": 2, "locked": 1}[group]
            joint = []
            for flags in range(8):
                ones = (flags & ((1 << n) - 1)).bit_count()
                copies = 65536 * p ** (n - ones) // (1 + p) ** n
                if (n == 2 and flags not in (0, 2, 5, 7)) or (n == 1 and flags not in (0, 7)):
                    copies = 0
                joint.append(copies)
            self.assertEqual([data.count(i) for i in range(8)], joint)
            self.assertEqual(spec["joint"], joint)
            self.assertEqual(spec["input_sha256"], study.benchmark.sha(data))
            # Summing signed prefix sums over 64 passes independently
            # weights each outcome by its remaining number of visits.
            sums = []
            for mask in (1, 2, 4):
                first = sum(accumulate(-1 if v & mask else 1 for v in data))
                net = 65536 - 2 * (65536 // (1 + p))
                sums.append(64 * first + net * 65536 * sum(range(64)))
            self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<3q", *sums)))

    def test_partial_paths_and_accidental_matches(self):
        for spec in study.cases():
            key = spec["group"], spec["skew"], spec["order"]
            self.assertEqual(spec["period_blocks"], 384 if spec["order"] == "repeat" else 393216)
            counts = study.samples(*key).copy()
            self.assertGreater(counts.pop("changes"), 0)
            self.assertEqual(counts, COUNTS)
        # Expand PC sequences without packing, including wraparound.
        for group, skew in (("independent", "balanced"), ("locked", "biased")):
            paths = {}
            for order in study.ORDERS:
                data = study.stdin(group, skew, order)
                pcs = bytes(pc for v in data for pc in (0, 1 + (v & 1), 3, 4 + (v >> 1 & 1), 6, 7 + (v >> 2)))
                circular = pcs + pcs[:128]
                for width in (64, 128):
                    paths[order, width] = len({circular[i:i + width] for i in range(0, len(pcs), 6)})
                    self.assertEqual(study.distinct_paths(data, width), paths[order, width])
            if group == "independent":
                self.assertEqual(paths["repeat", 128], 64)
                self.assertEqual(paths["fragments", 64], 34004)
                self.assertEqual(paths["fragments", 128], 65415)
                self.assertEqual(paths["shuffled", 128], 65536)
            else:
                self.assertEqual(paths["shuffled", 64], 1800)
                self.assertEqual(paths["shuffled", 128], 47678)
        self.assertEqual(study.samples("independent", "balanced", "fragments")["changes"], 9180)
        self.assertEqual(study.samples("locked", "biased", "shuffled")["changes"], 6965)

    def test_client_identity_six_orders_and_ratios(self):
        prior = study.transfer
        with mock.patch.multiple(study.model, NEW_CLIENT=prior.BEFORE_INDEXED_CLIENT, NEW_SOURCE=prior.BEFORE_INDEXED):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]), (prior.BEFORE_INDEXED, prior.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["periodic_changes"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 18, 324))
        self.assertEqual(result["cases"][0]["native_ns"], 700)
        self.assertEqual((len(result["comparisons"]), len(result["correlations"])), (6, 6))
        for item in result["comparisons"]:
            self.assertEqual(item["shuffled_over_repeat"], dict(native=0.5, before=1, current=0.5))
            self.assertEqual(item["shuffled_over_fragments"], dict(native=0.25, before=1, current=0.25))
            self.assertEqual(item["fragments_over_repeat"], dict(native=2, before=1, current=2))
        for item in result["correlations"]:
            self.assertEqual(item["paired_over_independent"], dict(native=2, before=1, current=2))
            self.assertEqual(item["locked_over_independent"], dict(native=3, before=1, current=3))

    def test_reject_changed_receipt_path_counts_or_unstable_discount(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: ""})))
        rows = data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=changed))
        for field in ("instructions", "stos_entries", *COUNTS, "changes", "write_evictions"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "locked-biased-shuffled" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "before")["activity"]["periodic_changes"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
