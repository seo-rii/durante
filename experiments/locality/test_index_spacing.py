"""Check key distances, sample positions and synthetic crossover records."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import index_spacing as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        ns = repeats[name, arm] * 100 * (192 // spec["gap"])
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=98345, branch_pairs=98335, changes=58,
                                   pressure_x128=1000000, indirect=98331, addresses=98331, regions=3,
                                   **activity_v2(periodic_changes=2 if arm == "current" else 0))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class IndexSpacing(TestCase):
    def test_fixed_input_histogram_and_nearest_revisit_distances(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "3963737dbba541108adf7d6e6946a951b055a331bed74186b73c75556d78ef4c")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 13)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 1)
        orders = set()
        for spec in specs:
            group, gap = spec["group"], spec["gap"]
            raw = study.fixture(group, gap)
            self.assertEqual((spec["instructions"], spec["visits"]), (402718740, 50331648))
            self.assertEqual((len(raw), study.benchmark.sha(raw)), (16384, spec["input_sha256"]))
            seed = unpack_from("<192I", raw)
            self.assertEqual(seed, tuple(range(1, 577, 3)))
            self.assertEqual(raw[768:4096], bytes(3328))
            keys = unpack_from("<3072I", raw, 4096)
            counts = Counter(keys)
            self.assertEqual(counts, dict.fromkeys(range(192), 16))
            output = pack("<192I", *(v + 16384 * counts[k] for k, v in enumerate(seed)))
            self.assertEqual(study.benchmark.sha(output), spec["expected_sha256"])
            last, distances = {}, Counter()
            for i, key in enumerate(keys):
                if key in last:
                    distances[i - last[key]] += 1
                last[key] = i
            orders.add(tuple(last))
            # Each short group contributes group-1 returns per key.
            # Across groups each intervening key has the same multiplicity.
            expected = {gap: 3072 - 3072 // group}
            if group == 2:
                expected[384 - gap] = 1344
            self.assertEqual(distances, expected)
        self.assertEqual(len(orders), 1)

    def test_sampled_visits_skip_setup_and_stop_at_pass_boundaries(self):
        counts, hits = study.sample_plan()
        self.assertEqual(counts, dict(blocks=98345, branch_pairs=98335, changes=58))
        self.assertEqual(sum(hits), 98331)
        for cell, expected in zip(study.CELLS, (49355, 49294, 49211, 49096, 49334, 49251,
                                                92260, 92354, 92067, 92180, 92291, 92174, 92218), strict=True):
            self.assertEqual(study.matches(*cell), dict(sampled_visits=98331, sampled_at_gap=expected,
                                                        sampled_adjacent=expected if cell[1] == 1 else 0))
        end, last = 10 + study.PASS, study.INSTRUCTIONS - 10
        positions = [9, 10, 11, 12, end - 3, end - 2, end + 2, last - 1, last]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            counts, hits = study.sample_plan.__wrapped__()
        self.assertEqual(counts, dict(blocks=9, branch_pairs=3, changes=3))
        self.assertEqual((hits[0], hits[-1], sum(hits)), (2, 1, 3))
        with mock.patch.object(study, "sample_plan", return_value=(counts, hits)):
            self.assertEqual(study.matches(*study.FAR), dict(sampled_visits=3, sampled_at_gap=2, sampled_adjacent=0))

    def test_pending_client_cannot_capture_a_self_comparison(self):
        with mock.patch.multiple(study.model, NEW_CLIENT=study.transfer.BEFORE_INDEXED_CLIENT, NEW_SOURCE=study.transfer.BEFORE_INDEXED):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()

    def test_six_orders_and_no_timing_gate(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]), (study.transfer.BEFORE_INDEXED, study.transfer.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 13, 234))
        self.assertEqual(result["cases"][-1]["native_ns"], 350)
        self.assertEqual(len(result["comparisons"]), 12)
        for pair in result["comparisons"]:
            self.assertEqual(pair["over_permutation"], dict(native=192 / pair["gap"], before=1, current=1))
            self.assertEqual(pair["adjacent_over_spaced"], dict(native=pair["gap"], before=1, current=1))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            for row in study.score(data)["cases"]:
                self.assertEqual((row["changes"], row["before_ns"], row["current_ns"]), (58, 58, 56))

    def test_reject_wrong_registration_order_counts_or_unstable_work(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for key in ("before_source", "current", "binary_sha256", "source_sha256", "cases_sha256", "model_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{key: ""})))
        rows = data["rows"]
        for altered in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=altered))
        for field in ("instructions", "stos_entries", "blocks", "branch_pairs", "changes", "divides"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "permutation" and row["variant"] == "before":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "current")["activity"]["load_delay_x4"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
