"""Validate the 64-bit restart controls without executing the guest programs."""
from collections import defaultdict
from itertools import permutations
from unittest import TestCase, mock

from experiments.locality import division_restart as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, counts = [], defaultdict(int)
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        counts[name, arm] += 1
        left = name.endswith(("-rax", "-carry", "-serial"))
        ns = counts[name, arm] * (200 if left else 100)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            price = (300 if arm == "before" else 400) if left else 100
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, blocks=100,
                                   divides=60, pressure_x128=price)
            if arm == "current":
                row["activity"].update(activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class DivisionRestart(TestCase):
    def test_original_controls_and_work(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "e795cc9efb90d66347e12eed3de0aac1b3710122cc982a741c49666566b7f91a")
        self.assertEqual(len({s["case"] for s in specs}), 22)
        for spec in specs:
            group = spec["group"]
            if group in ("short-long", "long-short"):
                work = 33292329, 5242880
            else:
                count = (42991639 if group.startswith("gap") else
                         32505879 if group == "floor" else 29884439 if group == "u64-lea" else 25690135)
                work = count, 4194304
            self.assertEqual((spec["instructions"], spec["divides"]), work)

    def test_signed_digit_exit_and_remainders(self):
        for sign in (-1, 1):
            seed = sign * 97 * 257**7
            self.assertEqual(study.checksum(seed, 3, 8, True, False, False),
                             (sign * 97, sign * 291 % (1 << 64)))
            for trips in (7, 9):
                with self.assertRaises(ValueError):
                    study.checksum(seed, 3, trips, True, False, False)

    def test_restart_oracle_against_single_steps(self):
        for carry, free in ((True, False), (False, False), (False, True)):
            seed = study.SEED
            for runs, trips in ((32, 4), (1, 83)):
                last, total = seed, 0
                for _ in range(runs):
                    if not carry:
                        last = seed
                    for _ in range(trips):
                        last = (study.DELTA + (seed if free else last)) % study.BASE
                    total += last
                self.assertEqual(study.checksum(seed, runs, trips, False, carry, free),
                                 (last, total % (1 << 64)))
                if carry:
                    seed = last

    def test_all_pairs_use_six_orders_and_the_native_median(self):
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for sequence in orders.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda x, _: x["pressure_x128"]):
            result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (22, 396))
        self.assertEqual(result["cases"][0]["native_ns"], 700)
        keys = {g + "_rax_over_rcx" for g in ("u64-test", "u64-lea", "positive-test", "negative-test")}
        keys.update(g + "_carry_over_reset" for g in ("short-long", "long-short", "gap2", "gap5", "gap6", "gap7"))
        keys.add("floor_serial_over_free")
        self.assertEqual(result["median_ratios"], dict.fromkeys(keys, dict(native=2, before=3, current=4)))

    def test_rejects_changed_receipts_schedule_and_counts(self):
        for arm, key, value in (("meta", "before_source", ""), ("meta", "binaries_sha256", ""),
                                ("meta", "cases_sha256", ""), ("meta", "clock", 0),
                                ("native", "cpu_ns", True), ("before", "variant", "current"),
                                ("current", "instructions", 1), ("before", "movs_entries", 1)):
            data = synthetic()
            row = data["meta"] if arm == "meta" else next(r for r in data["rows"] if r["variant"] == arm)
            row[key] = value
            with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                study.score(data)
        data = synthetic()
        data["rows"].pop()
        with self.assertRaises(ValueError):
            study.score(data)

    def test_rejects_unstable_counts_and_different_sample_positions(self):
        for key, value, reason in (("pressure_x128", 5, "unstable loop"), ("divides", 0, "unexpected division"),
                                   ("blocks", 101, "different restart"), ("branch_pairs", 1, "different restart")):
            data = synthetic()
            for row in data["rows"]:
                if row["case"] == "gap5-carry" and row["variant"] == "current":
                    row["activity"][key] = value
                    if key == "pressure_x128":
                        break
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                study.score(data)
