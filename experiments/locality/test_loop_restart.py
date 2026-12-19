"""Validate single-loop trip schedules and register-only crossover observations."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import loop_restart as study
from experiments.locality.test_fixtures import activity_v2


def reference(a, n, op):
    """Expand multipliers into shifts and rotate by splitting high and low bits."""
    for i in range(n, 0, -1):
        if op == "mul":
            t = (a + (a << 5)) ^ i
            a = (t + (t << 2) + (t << 5) + i) % 2**32
        else:
            t = ((a + (a << 3)) ^ i) % 2**32
            hi, lo = divmod(t, 2**25)
            a = (lo * 128 + hi + i) % 2**32
    return a


def synthetic():
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        ns = 1000 * {"fixed": 1, "jitter": 2, "ordered": 3, "shuffled": 6}[spec["order"]]
        if spec["op"].endswith("-carry"):
            ns *= 2
        elif spec["op"].endswith("-add"):
            ns *= 3
        row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                   cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            counts, _ = study.samples(spec["mean"], spec["order"])
            costs = study.recurrence(spec["mean"], spec["order"], spec["op"], arm)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **counts, **activity_v2())
            row["activity"].update(costs)
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class LoopRestart(TestCase):
    def test_trip_tables_and_fixed_work(self):
        cases = list(study.cases())
        self.assertEqual(study.model.fingerprint(cases),
                         "51cb92184dbb080eeb56ed1769eaba2f40ebaa24df5e6c4edf9373b37d7dc470")
        self.assertEqual(study.model.fingerprint([s for s in cases if not s["op"].endswith("-add")]),
                         "a51c596a2e9f5ef9b96a983ad06be2a915127ac295a75e37273498beeda571e8")
        self.assertEqual(study.model.fingerprint([s for s in cases if s["op"] in study.OPERATIONS]),
                         "07a862b8eb2795bbebc883425f07aedf4a48ae98de58f09978a80cf6ff69f7ed")
        self.assertEqual(len({s["input_sha256"] for s in cases}), 8)
        self.assertEqual(len({s["expected_sha256"] for s in cases}), 48)
        self.assertEqual({s["visits"] for s in cases}, {16777216})
        for mean, instructions in ((8, 123731993), (16, 112197657)):
            group = [s for s in cases if s["mean"] == mean]
            self.assertEqual({s["instructions"] for s in group}, {instructions})
            self.assertEqual({s["runs"] for s in group}, {16777216 // mean})
            fixed, jitter, ordered, shuffled = [study.fixture(mean, o) for o in study.ORDERS]
            self.assertEqual(Counter(fixed), {mean: 16384})
            self.assertEqual(Counter(jitter), {mean: 12288, mean - 1: 2048, mean + 1: 2048})
            self.assertEqual(Counter(shuffled), Counter(ordered))
            expected = {n: 16384 // mean for n in range(mean // 2, 3 * mean // 2 + 1) if n != mean}
            self.assertEqual(Counter(ordered), expected)
            for table, period in ((fixed, 1), (jitter, 16384), (ordered, mean), (shuffled, 16384)):
                self.assertEqual((table + table).find(table, 1), period)
                self.assertEqual(study.stdin(table), table + pack("<I", 16777216 // mean))
                self.assertEqual(sum(table), 16384 * mean)

    def test_independent_modular_recurrence_and_weighted_checksum(self):
        # Expand the multipliers into shifts. Recover each word's total
        # weight across all prefixes using its position in the first pass.
        for op in ("rotate", "mul"):
            values = {}
            for n in range(1, 25):
                a = reference(n, n, op)
                values[n] = a
                self.assertEqual(study.value(n, op), a)
            for spec in (s for s in study.cases() if s["op"] == op):
                data = study.fixture(spec["mean"], spec["order"])
                passes = spec["passes"]
                offset = len(data) * sum(range(passes))
                total = passes * sum(values[n] for n in data)
                weighted = sum(values[n] * (passes * (len(data) - i) + offset) for i, n in enumerate(data))
                result = study.checksum(data, passes, op)
                self.assertEqual(unpack("<QQ", result), (total % 2**64, weighted % 2**64))
                self.assertEqual(study.benchmark.sha(result), spec["expected_sha256"])

    def test_carry_survives_restarts_and_wrap(self):
        specs = {(s["mean"], s["op"], s["order"]): s for s in study.cases()}
        self.assertEqual(len(study.CARRIED_OUTPUTS), 32)
        for (mean, name, order), frozen in study.CARRIED_OUTPUTS.items():
            op, mode = name.split("-")
            self.assertIn(mode, ("carry", "add"))
            reset = specs[mean, op, order]
            carry = specs[mean, name, order]
            for key in ("visits", "runs", "passes", "instructions", "input_sha256"):
                self.assertEqual(reset[key], carry[key])
            self.assertEqual(study.benchmark.sha(bytes.fromhex(frozen)), carry["expected_sha256"])
            # A shortened schedule makes the slow recurrence practical.
            # Weight the final word of each run by its number of uses.
            data = study.fixture(mean, order)[:29]
            a = len(data) + 4
            total = weighted = 0
            for end, n in enumerate(data * 3):
                a = reference(a + n if mode == "add" else a, n, op)
                total += a
                weighted += a * (3 * len(data) - end)
            self.assertEqual(study.carried_checksum(data, 3, op, add=mode == "add"), pack("<QQ", total, weighted))
            self.assertNotEqual(study.checksum(data, 3, op), pack("<QQ", total, weighted))

    def test_sampled_block_edges_wrap_and_final_exit(self):
        # Two loops of length 2 and 1 in each 40-instruction table pass.
        # Sample the first and last instruction of each dynamic block.
        positions = (0, 3, 4, 9, 10, 15, 16, 22, 23, 26, 27, 32, 33, 39)
        targets = [0, *(13 + start + i for start in (0, 40) for i in positions)]
        with mock.patch.multiple(study, fixture=lambda *_: bytes([2, 1]), VISITS=6,
                                 sample_targets=lambda _: ((i, 0) for i in targets)):
            counts, _ = study.samples.__wrapped__(2, "test")
            self.assertEqual(counts, dict(blocks=29, addresses=8, regions=1, branch_pairs=25, changes=4))
            for target in (12, 93):
                targets[:] = [0, target]
                with self.assertRaisesRegex(ValueError, "setup or exit"):
                    study.samples.__wrapped__(2, "test")
        plans = [study.samples(m, o)[0] for m in study.MEANS for o in study.ORDERS]
        self.assertEqual(study.model.fingerprint(plans),
                         "cceb83b1c626a5f300c01598990e1c8e883672954ae02d7d7fb5025453487992")


class Crossover(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_matched_client_receipts_and_order_ratios(self):
        meta = self.data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]),
                         (study.transfer.BEFORE_ALIGNMENT, study.transfer.BEFORE_ALIGNMENT_CLIENT))
        self.assertEqual((meta["current_source"], meta["current"]), (study.model.NEW_SOURCE, study.model.NEW_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"], meta["aslr_disabled"]), (False, ["-rep_bytes"], True))
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("native", "before", "current")))
        report = study.score(self.data)
        self.assertEqual((report["authority"], report["inputs"], report["launches"]), ("diagnostic_only", 48, 864))
        for case in report["cases"]:
            self.assertEqual(case["before_periodic_changes"], 0)
            self.assertLessEqual(case["current_periodic_changes"], case["changes"])
            if case["op"] not in study.OPERATIONS:
                for field in ("excess_x4", "pressure_x128"):
                    self.assertEqual(case["current_" + field], case["before_" + field])
            else:
                self.assertLess(case["current_excess_x4"], case["before_excess_x4"])
                self.assertLess(case["current_pressure_x128"], case["before_pressure_x128"])
        fixed = study.recurrence(8, "fixed", "rotate", "current")
        self.assertEqual(fixed, dict(periodic_changes=5457, pressure_x128=3418794, excess_x4=82460))
        self.assertEqual(len(report["carry"]), 16)
        self.assertEqual(len({(r["mean"], r["op"], r["order"]) for r in report["carry"]}), 16)
        for pair in report["carry"]:
            ratios = pair["carry_over_reset"]
            self.assertEqual(ratios["native"], 2)
            self.assertEqual(ratios["before"], 1)
            self.assertGreater(ratios["current"], 1)
            self.assertEqual(pair["add_over_carry"], dict(native=1.5, before=1, current=1))
            self.assertEqual(pair["add_over_reset"], dict(ratios, native=3))
        self.assertEqual(len(report["comparisons"]), 12)
        for ratios in report["comparisons"]:
            self.assertEqual(ratios["jitter_over_fixed"]["native"], 2)
            self.assertEqual(ratios["ordered_over_fixed"]["native"], 3)
            self.assertEqual(ratios["shuffled_over_fixed"]["native"], 6)
            self.assertEqual(ratios["shuffled_over_ordered"]["native"], 2)

    def test_reject_reset_discount_on_a_changed_carried_value(self):
        # The input changes EAX at every restart, but the addition
        # still consumes the last result. Keep each repeat consistent.
        data = deepcopy(self.data)
        reset = study.recurrence(8, "fixed", "rotate", "current")
        for row in data["rows"]:
            if row["case"] == "restart-8-rotate-add-fixed" and row["variant"] == "current":
                row["activity"].update(reset)
        with self.assertRaisesRegex(ValueError, "restart-8-rotate-add-fixed: unexpected restart samples"):
            study.score(data)

    def test_reject_other_binary_incomplete_orders_and_invalid_samples(self):
        self.enterContext(mock.patch.object(study, "cases", return_value=tuple(study.cases())))
        with self.assertRaisesRegex(ValueError, "different loop experiment"):
            study.score(dict(self.data, meta=dict(self.data["meta"], binaries_sha256={})))
        with self.assertRaises(ValueError):
            study.score(dict(self.data, rows=self.data["rows"][:-1]))
        for key in ("instructions", "blocks", "addresses", "branch_pairs", "changes", "periodic_changes",
                    "pressure_x128", "excess_x4", "divides"):
            changed = deepcopy(self.data)
            for row in changed["rows"]:
                if row["case"] == "restart-8-rotate-fixed" and row["variant"] == "current":
                    target = row if key == "instructions" else row["activity"]
                    target[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(changed)
        changed = deepcopy(self.data)
        next(r for r in changed["rows"] if r["variant"] == "before")["activity"]["periodic_changes"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(changed)
