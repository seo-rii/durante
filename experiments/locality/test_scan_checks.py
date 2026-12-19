"""Check three scan layouts against fixed sample and pressure counts."""
from collections import defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import scan_checks as study
from experiments.locality.test_fixtures import activity_v2


# Instructions, blocks, reads, pages, base pressure, same base, alternating bases.
COUNTS = {
    "quarter": (12583702, 3077, 2045, 64, 425658, 299130, 394490),
    "middle": (25166742, 6150, 4126, 128, 856954, 597242, 792250),
    "last": (50332054, 12293, 8161, 256, 1699130, 1181178, 1576890),
    "miss": (50332182, 12293, 8120, 256, 1692570, 1177242, 1565466),
}


def synthetic():
    native = study.model.native
    rows = []
    for spec, arm in study.stream.crossover(study.cases()):
        form = spec["form"]
        ns = {"direct": 100, "alternate": 101, "taken": 200}[form]
        row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                   cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            _, blocks, addresses, regions, base, direct, alternate = COUNTS[spec["position"]]
            pressure = base if arm == "before" else dict(direct=direct, alternate=alternate, taken=base)[form]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, addresses=addresses,
                                   branch_pairs=blocks - 6, regions=regions, pressure_x128=pressure, **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class ScanChecks(TestCase):
    def test_equal_work_and_answers_across_layouts(self):
        cases = list(study.cases())
        self.assertEqual(study.model.fingerprint(cases),
                         "3c97b6b0bbc9f780d6d0a5fcc36398390293a5d76ff9afb6d90723a604d75348")
        for position, stop in study.STOPS.items():
            data = study.stdin(stop)
            offset = data.find(pack("<i", -1))
            self.assertEqual(offset, 4 * stop if position != "miss" else -1)
            answer = 0 if offset < 0 else study.ROUNDS * (offset - len(data))
            group = [s for s in cases if s["position"] == position]
            self.assertCountEqual([s["form"] for s in group], ("direct", "alternate", "taken"))
            for spec in group:
                self.assertEqual(spec["instructions"], COUNTS[position][0])
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(data))
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(pack("<q", answer)))

    def test_first_observation_then_sixteen_confirmations(self):
        for n in (1, 16, 17, 18, 19):
            one = max(0, n - 17) * 64
            self.assertEqual(study.savings("direct", (n,) * 4), 4 * one)
            self.assertEqual(study.savings("alternate", (n,) * 4), one)
            self.assertEqual(study.savings("taken", (n,) * 4), 0)

    def test_sample_edges_and_last_latch(self):
        # Both instructions in each comparison have identical descriptors.
        first = 11 + 3
        with mock.patch.object(study, "sample_positions", return_value=[0, *range(first, first + 12)]):
            self.assertEqual(study.samples.__wrapped__("quarter"),
                             (dict(blocks=13, addresses=8, regions=1, branch_pairs=7), 1690, (2, 2, 2, 2)))
        last = first + 12 * (study.WORDS // 4 - 1)
        with mock.patch.object(study, "sample_positions", return_value=[0, last + 8]):
            with self.assertRaisesRegex(ValueError, "exit sample"):
                study.samples.__wrapped__("miss")

    def test_six_order_crossover_and_taken_control(self):
        data = synthetic()
        schedule = defaultdict(list)
        for row in data["rows"]:
            schedule[row["case"]].append(row["variant"])
        for order in schedule.values():
            self.assertCountEqual(zip(*[iter(order)] * 3, strict=True), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 12, 216))
        self.assertEqual(len(result["comparisons"]), 8)
        for item in result["comparisons"]:
            ratios = item["over_direct"]
            self.assertEqual(ratios["native"], 2 if item["form"] == "taken" else 1.01)
            self.assertEqual(ratios["before"], 1)
            self.assertGreater(ratios["current"], 1)

    def test_reject_broken_schedule_and_consistent_counter_errors(self):
        data = synthetic()
        with self.assertRaisesRegex(ValueError, "different loop experiment"):
            study.score(dict(data, meta=dict(data["meta"], binary_sha256={})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for key in ("addresses", "branch_pairs", "regions", "changes", "pressure_x128"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "alternate-last" and row["variant"] == "current":
                    row["activity"][key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(changed)
