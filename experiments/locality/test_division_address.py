"""Check the division/index controls, their exact work and six-order capture."""
from collections import defaultdict
from itertools import permutations
from unittest import TestCase

from experiments.locality import revision, division_address as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows = []
    repeats = defaultdict(int)
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        ns = repeats[name, arm] * (200 if spec["form"].startswith("clobber") else 300)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2*ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict.fromkeys(native.COUNTERS, 0)
            row["locality"]["version"] = 1
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1, blocks=100, divides=50)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1,
                                       stos_wide_bytes=1 << 24 if spec["span"] == 1 << 22 else 0)
            if arm == "current":
                row["activity"].update(activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class DivisionControls(TestCase):
    def test_work_per_case(self):
        specs = list(study.cases())
        self.assertEqual(len({s["case"] for s in specs}), 54)
        self.assertEqual({s["form"] for s in specs}, {"direct", "copy", "clobber", "register", "direct2", "clobber2"})
        self.assertEqual({s["span"] for s in specs}, {1024, 262144, 4194304})
        for spec in specs:
            count = {1: 34603020, 2: 44040204, 4: 62914572}[spec["depth"]]
            if spec["form"] in ("direct2", "clobber2"):
                count += 3145728
            self.assertEqual(study.expected(spec), dict(instructions=count, movs_bytes=0, movs_entries=0,
                                                        stos_bytes=spec["span"] * 4, stos_entries=1))

    def test_six_orders_and_paired_native_medians(self):
        data = synthetic()
        result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (54, 972))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        self.assertEqual(result["cases"][0]["native_ns"], 1050)
        for comparison, ratio in result["median_ratios"].items():
            self.assertEqual(ratio["native"], 1 if comparison == "register_over_direct" else 1.5)

    def test_rejects_drift_across_all_six_repeats(self):
        for field, key, value in ((None, "stos_bytes", 0), (None, "stos_entries", 0),
                                  ("rep_locality", "stos_wide_bytes", 4096), ("activity", "divides", 51)):
            data = synthetic()
            for row in data["rows"]:
                if row["case"] == "1-1024-copy" and row["variant"] == "current":
                    (row if field is None else row[field])[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(data)


class DivisionCapture(TestCase):
    def test_registered_capture(self):
        data = revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data), "20cf6cd2e2b2aff5286a93110a3d799dd96e48181f5028459e6878c040c1aeb4")
        result = study.score(data)
        self.assertEqual((result["inputs"], result["launches"]), (54, 972))
