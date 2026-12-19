"""Verify indexed update fixtures and replays without collecting guest timings."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import index_reuse as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        scale = spec["run"] * 2 if spec["operation"] == "update" else 1
        ns = repeats[name, arm] * 100 * scale
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **study.samples(),
                                   pressure_x128=1000000, indirect=129073, addresses=129073, regions=48,
                                   **activity_v2(periodic_changes=2 if arm == "current" else 0))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class IndexReuse(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_same_key_multiset_addresses_and_complete_output(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "e8b3d7efbedda158c2a1783520989ee997a73824215bc84d2b9147c65d7b43eb")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 20)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 1)
        orders, pairs = set(), {}
        for spec in specs:
            run, op = spec["run"], spec["operation"]
            raw = study.fixture(run, op)
            self.assertEqual((len(raw), study.benchmark.sha(raw)), (200704, spec["input_sha256"]))
            self.assertEqual((spec["visits"], spec["instructions"]), (75497472, 528488473))
            dest, source = unpack_from("<256I", raw), unpack_from("<256I", raw, 1024)
            self.assertEqual(dest, tuple(range(256)))
            self.assertEqual(raw[2048:4096], pack("<I2044x", op == "independent"))
            self.assertEqual(raw[4096:], pairs.setdefault(run, raw[4096:]))
            keys = unpack_from("<49152I", raw, 4096)
            counts = Counter(keys)
            self.assertEqual(counts, dict.fromkeys(range(256), 192))
            order = keys[:256 * run:run]
            orders.add(order)
            self.assertEqual(keys, tuple(k for k in order for _ in range(run)) * (192 // run))
            self.assertEqual(spec["adjacent_equal"], (49152 - study.transitions(keys) - 1) * 1536)
            result = tuple(start + counts[key] * 1536 for key, start in enumerate(dest))
            self.assertEqual(result, tuple(value + 1 for value in source))
            self.assertEqual(study.benchmark.sha(pack("<256I", *result)), spec["expected_sha256"])
        self.assertEqual(len(orders), 1)

    def test_sample_positions_distinguish_inner_exit_and_pass_exit(self):
        self.assertEqual(study.samples(), dict(blocks=129074, branch_pairs=129072, changes=4))
        end = 15 + study.PASS
        last = study.INSTRUCTIONS - 10
        # Inner outcomes are taken, fall through, taken. The pass
        # branch has a separate history with one change at its exit.
        positions = [14, 15, 16, 17, end - 3, end - 2, end + 2, last - 1, last]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            self.assertEqual(study.samples.__wrapped__(), dict(blocks=9, branch_pairs=3, changes=3))

    def test_six_orders_and_frozen_prices_with_no_timing_gate(self):
        meta = self.data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]),
                         (study.transfer.BEFORE_INDEXED, study.transfer.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["current_source"], meta["current"]), (study.model.NEW_SOURCE, study.model.NEW_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        result = study.score(self.data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 20, 360))
        self.assertEqual([r["native_ns"] for r in result["cases"][:2]], [700, 350])
        for item in result["comparisons"]:
            self.assertEqual(item["update_over_independent"], dict(native=2 * item["run"], before=1, current=1))
            self.assertEqual(item["relative_to_run_one"], dict(native=item["run"], before=1, current=1))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            priced = study.score(self.data)
        for row in priced["cases"]:
            self.assertEqual((row["changes"], row["before_ns"], row["current_ns"]), (4, 4, 2))

    def test_reject_drift_in_registration_schedule_and_counts(self):
        for key in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "model_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{key: ""})))
        rows = self.data["rows"]
        for altered in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=altered))
        for field in ("instructions", "movs_entries", "blocks", "branch_pairs", "changes", "divides"):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "update-1" and row["variant"] == "before":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(data)
        data = deepcopy(self.data)
        next(r for r in data["rows"] if r["variant"] == "current")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
