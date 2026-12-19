"""Verify the SMT comparison keeps the same binaries, clocks, placement and order."""
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction
from unittest import TestCase
from unittest.mock import patch

from . import trial_threads as threads
from collect import Invalid


def visits(study, cpu):
    order = iter(threads.placements(study, cpu))
    for triplet in zip(order, order, order, strict=True):
        labels = {pair[:2] for pair in triplet}
        assert len(labels) == 1
        yield labels.pop(), triplet


def sample(cpu):
    """Repeat one real unmodified panel to exercise the joins with known timings."""
    study = threads.PANELS["paths"]
    original = threads.revision.read(study.archive)[threads.CPUS.index(cpu)]
    rows = iter(row for row in original["rows"] if row["arm"] != "base")
    meta = dict(original["meta"], clients=dict(plus=threads.trial.FEEDBACK))
    del meta["registration"]
    groups = []
    start = 10
    for key, ordered in visits(study, cpu):
        row = next(rows)
        assert (row["case"], row["arm"]) == key
        for _, _, mode in ordered:
            finish = start + row["wall_ns"]
            runs = [dict(cpu=c, start=start, end=finish, reading=row) for c in threads.lanes(cpu, mode)]
            groups.append(dict(mode=mode, runs=runs))
            start = finish + 1
    panel = dict(registration=study.registration, groups=groups)
    return dict(meta=meta, topology=threads.TOPOLOGY, panels=dict(paths=panel))


class Threads(TestCase):
    def test_pinned_placements(self):
        captures = [threads.read(c) for c in threads.CPUS]
        for capture in captures:
            runs = [r for p in capture["panels"].values() for g in p["groups"] for r in g["runs"]]
            self.assertEqual(Counter(r["reading"]["arm"] for r in runs), dict(native=2400, plus=600))
        score = threads.score(captures)
        self.assertEqual(score["authority"], "diagnostic_only")
        self.assertEqual(score["client"], threads.trial.FEEDBACK)
        spans = score["spans"]
        self.assertEqual({k: (v["n"], v["equal"], v["within_one_percent"]) for k, v in spans.items()},
                         dict(native=(60, 0, 0), predicted=(60, 44, 54), cost=(60, 0, 0)))
        self.assertAlmostEqual(spans["predicted"]["worst"], 1.034682, places=6)
        for mode, total, absolute, clear, builds in (
                ("single", 1, (56, 56, 37), 29, (8, 8)),
                ("separate", 1.035426, (56, 56, 37), 30, (8, 8)),
                ("sibling", 1.580506, (60, 17, 17), 27, (9, 7))):
            row = score["placements"][mode]
            self.assertAlmostEqual(row["native_over_single_total"], total, places=6)
            summary = row["estimate"]
            times = summary["held_absolute"]
            self.assertEqual(tuple(t["within"]["130"] for t in
                                   (times["cpu"], row["single_cpu"]["absolute"], times["durante"])), absolute)
            for axis, (n, hits) in (("methods", (clear, clear)), ("changes", (40, 40)), ("builds", builds)):
                with self.subTest(mode=mode, axis=axis):
                    order = summary[axis]["agreed_125"]
                    self.assertEqual((order["n"], order["cpu"]["both"], order["durante"]["both"]), (n, n, hits))
        for mode, native, metered, cpu in (
                ("separate", (960, 163, 629), (240, 1, 238), (960, 192, 604)),
                ("sibling", (960, 91, 745), (240, 0, 240), (960, 128, 706))):
            for arm, counts in (("native", native), ("plus", metered), ("native_cpu", cpu)):
                values = score["placements"][mode][arm + "_overlap"]
                self.assertEqual((values["n"], values["zero"], values["half"]), counts)

    def test_archive_digest_and_order_across_panels(self):
        with patch.dict(threads.PINS, {0: "0" * 64}), self.assertRaisesRegex(Invalid, "different concurrency"):
            threads.read(0)
        data = threads.read(0)
        first, second, *_ = threads.PANELS
        boundary = max(r["end"] for r in data["panels"][first]["groups"][-1]["runs"])
        # Each interval remains valid, but the next panel now starts one ns too early.
        data["panels"][second]["groups"][0]["runs"][0]["start"] = boundary - 1
        with self.assertRaisesRegex(Invalid, "overlapping panels"):
            threads.checked(data, 0)

    def test_balanced_placement_and_pairing(self):
        for cpu in threads.CPUS:
            for study in threads.PANELS.values():
                by_label = defaultdict(list)
                for (key, arm), triplet in visits(study, cpu):
                    modes = tuple(tag for _, _, tag in triplet)
                    self.assertEqual(set(modes), set(threads.MODES))
                    by_label[key, arm].append(modes)
                for key in study.labels():
                    self.assertEqual(Counter(by_label[key, "native"][:6]), Counter(threads.ORDERS))
                    self.assertEqual(len(by_label[key, "plus"]), 2)
            self.assertEqual(threads.lanes(cpu, "single"), (cpu,))
            self.assertEqual(set(threads.lanes(cpu, "separate")), {0, 2})
            self.assertEqual(threads.lanes(cpu, "sibling"), (cpu, cpu + 4))
        for cpu, mode in ((4, "single"), (2, "other")):
            with self.assertRaises(Invalid):
                threads.lanes(cpu, mode)

    def test_overlap_accounts_for_launcher_delay(self):
        def interval(start, end, duration):
            return dict(start=start, end=end, reading=dict(wall_ns=duration))

        a = interval(3, 25, 20)
        self.assertEqual(threads.overlap([a]), 0)
        self.assertEqual(threads.overlap([a, interval(7, 20, 12)]), Fraction(10, 12))
        self.assertEqual(threads.overlap([a, interval(23, 37, 12)]), 0)
        with self.assertRaises(Invalid):
            threads.overlap([a, interval(5, 8, 4)])

    def test_wall_and_cpu_overlap_are_distinct(self):
        runs = [dict(start=0, end=20_000, reading=dict(wall_ns=18_000, cpu_ns=c)) for c in (15_000, 8_000)]
        self.assertEqual(threads.overlap(runs), Fraction(8, 9))
        self.assertEqual(threads.cpu_overlap(runs), 0)
        runs[1]["reading"]["cpu_ns"] = 12_000
        self.assertEqual(threads.cpu_overlap(runs), Fraction(1, 4))
        runs[0]["reading"]["cpu_ns"] = 0
        with self.assertRaises(Invalid):
            threads.cpu_overlap(runs)

    def test_recompute_primary_and_validate_peer(self):
        data = [sample(c) for c in threads.CPUS]
        with patch.object(threads, "PANELS", {"paths": threads.PANELS["paths"]}):
            result = threads.score(data)
            reference = result["placements"]["single"]["estimate"]
            for mode in threads.MODES:
                item = result["placements"][mode]
                self.assertEqual(item["estimate"], reference)
                self.assertEqual(item["native_over_single_total"], 1)
                self.assertEqual(item["single_cpu"]["absolute"], reference["held_absolute"]["cpu"])
                if mode != "single":
                    self.assertEqual(item["native_overlap"]["half"], 192)
                    self.assertEqual(item["plus_overlap"]["half"], 48)
            for field in ("cpu", "time", "output", "order", "client", "thread", "number"):
                broken = deepcopy(data[0])
                groups = broken["panels"]["paths"]["groups"]
                pair = next(g for g in groups if g["mode"] == "sibling")
                second = pair["runs"][1]
                if field == "cpu":
                    second["cpu"] = 2
                elif field == "time":
                    second["end"] = second["start"]
                elif field == "output":
                    second["reading"] = dict(second["reading"], stdout_sha256="0" * 64)
                elif field == "order":
                    groups.reverse()
                elif field == "client":
                    broken["meta"]["clients"]["plus"] = threads.trial.ARITHMETIC
                elif field == "thread":
                    broken["topology"]["0"] = [0, 6]
                else:
                    broken["topology"]["0"] = [False, 4]
                with self.subTest(field=field), self.assertRaises(Invalid):
                    threads.checked(broken, 0)
