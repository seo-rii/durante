"""Check single-load reversal delays independently of CPU timings."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import base_motion as study
from experiments.locality.test_fixtures import activity_v2


# Regions, cold reversals, long reversals, resulting delay.
EXPECTED = {
    "near": (260, 0, 0, 0),
    "split": (260, 0, 0, 0),
    "middle": (512, 33, 0, 4224),
    "scan": (3906, 0, 0, 0),
    "stride": (3889, 458, 209, 85376),
    "random": (3913, 2257, 1534, 485248),
}


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        ns = 100 * reps[name, arm] * (2 if spec["form"] == "advanced" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            regions, _, _, delay = EXPECTED[spec["profile"]]
            if arm != "current" or spec["form"] == "advanced":
                delay = 0
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=11652, branch_pairs=8566,
                                   addresses=11651, regions=regions, pressure_x128=500000,
                                   **activity_v2(load_delay_x4=delay))
        rows.append(row)
    return dict(meta=study.identity(), cpu=1, model="synthetic", kernel="test", rows=rows)


class BaseMotion(TestCase):
    def test_fixed_pairs(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "1b69a9df9fa911dc2adc00a58c7bb229fde83b0bde607cf2f31f66d7d6c438c1")
        self.assertEqual({(s["visits"], s["instructions"]) for s in specs}, {(4194304, 47710297)})
        pairs = defaultdict(set)
        for spec in specs:
            pairs[spec["input_sha256"], spec["expected_sha256"]].add(spec["form"])
        self.assertEqual(len(pairs), 6)
        self.assertTrue(all(forms == {"stationary", "advanced"} for forms in pairs.values()))

    def test_position_continues_between_passes(self):
        lines = [7, 6, 0, 2, 1]
        stream = pack("<5I", *(64 * line for line in lines))
        total = sum(pos * value for pos, value in enumerate(lines * 4, 1))
        with mock.patch.multiple(study, ROWS=5, ROUNDS=4), mock.patch.object(study, "stdin", return_value=stream):
            self.assertEqual(study.answer.__wrapped__("random"), pack("<Q", total))

    def test_only_lea_destination_changes(self):
        a = bytes.fromhex("48 8b 03 48 8d 53 40 49")
        b = bytes.fromhex("48 8b 03 48 8d 5b 40 49")
        study.check_layout(a, b)
        for left, right in ((a, a), (a * 2, b * 2), (a, b[:-1] + b"\x00")):
            with self.assertRaisesRegex(ValueError, "different base motion layout"):
                study.check_layout(left, right)

    def test_shared_page_history_and_detected_visits(self):
        for profile, (regions, count, large, delay) in EXPECTED.items():
            counts, movement = study.samples(profile)
            self.assertEqual(counts, dict(blocks=11652, branch_pairs=8566, changes=0,
                                          addresses=11651, regions=regions))
            self.assertEqual(movement, dict(reads=8183, reversals=count, large=large, delay_x4=delay))

    def test_direction_distance_and_reuse(self):
        unit = 512 * 1024
        # The first two reversals end exactly 512 KiB and 4 MiB away.
        # A short jump breaks the sequence. The last return is a hit.
        offsets = (0, 3 * unit, 2 * unit, 10 * unit, 9 * unit + 64, 8 * unit, 10 * unit + 64)
        positions = [study.START + 2 + 11 * i + 3 for i in range(len(offsets))]
        stream = pack("<7I", *offsets)
        with mock.patch.object(study, "sample_positions", return_value=positions), \
                mock.patch.object(study, "stdin", return_value=stream):
            counts, movement = study.samples.__wrapped__("random")
        self.assertEqual((counts["addresses"], counts["regions"]), (7, 6))
        self.assertEqual(movement, dict(reads=7, reversals=2, large=1, delay_x4=384))

    def test_age_includes_offset_samples(self):
        for age in (256, 257):
            offsets = [0, 2 << 20] + [0] * (age - 1) + [1 << 20]
            stream = pack(f"<{len(offsets)}I", *offsets)
            # Key occupies offsets 0..2, visit 3..10.
            positions = [study.START + 2 + 11 * i + (3 if i < 2 else 10 if i == age + 1 else 2)
                         for i in range(len(offsets))]
            with mock.patch.object(study, "sample_positions", return_value=positions), \
                    mock.patch.object(study, "stdin", return_value=stream):
                _, movement = study.samples.__wrapped__("middle")
            self.assertEqual(movement["reads"], 3)
            self.assertEqual(movement["delay_x4"], 128 if age == 256 else 0)

    def test_orders_and_ratios(self):
        data = synthetic()
        order = defaultdict(list)
        for row in data["rows"]:
            order[row["case"]].append(row["variant"])
        for sequence in order.values():
            self.assertCountEqual(zip(*[iter(sequence)] * 3), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 12, 216))
        for item in result["matched"]:
            ratios = item["stationary_over_advanced"]
            self.assertEqual((ratios["native"], ratios["before"]), (0.5, 1))
            self.assertEqual(ratios["current"] > 1, bool(EXPECTED[item["profile"]][-1]))

    def test_consistent_but_incorrect_counters(self):
        data = synthetic()
        with self.assertRaises(ValueError):
            study.score(dict(data, meta=dict(data["meta"], binary_sha256={})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for arm, form, field in (
            ("current", "stationary", "load_delay_x4"), ("current", "advanced", "load_delay_x4"),
            ("before", "stationary", "load_delay_x4"), ("current", "advanced", "pressure_x128"),
            ("before", "advanced", "regions"), ("current", "stationary", "addresses"),
        ):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == form + "-random" and row["variant"] == arm:
                    row["activity"][field] += 1
            with self.subTest(arm=arm, form=form, field=field), self.assertRaises(ValueError):
                study.score(changed)
