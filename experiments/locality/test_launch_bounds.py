"""Check the integer launch intervals and the sealed transfer evidence."""
from copy import deepcopy
from unittest import TestCase, mock

from experiments.locality import launch_bounds as study, revision, transfer_replay


T = study.model.TICKS


def record(case, rest=0, medians=(200, 300)):
    # Medians are doubled. At 20% the default intervals meet at 120 ns.
    return case, medians, dict(launch=1, instructions=rest)


def score(rows, launch):
    return study._stats(rows, dict(launch=launch, instructions=1), 20)


class LaunchIntervals(TestCase):
    def test_round_once_and_accept_both_endpoints(self):
        for medians in ((200, 300), (300, 200)):
            rows = [record("a", medians=medians)]
            for ns, hit, high, low in ((119*T, 0, 0, 1), (119*T+1, 1, 0, 0),
                                       (120*T, 1, 0, 0), (120*T+1, 0, 1, 0)):
                stats = score(rows, ns)
                self.assertEqual((stats["frozen"], stats["over"], stats["under"]), (hit, high, low))
                self.assertEqual(stats["launch_alone_over"], high)

    def test_closed_intervals_share_one_tick_or_are_adjacent(self):
        # At launch 119*T+1 the two charges are 119*T+1 and 120*T.
        rows = [record("a"), record("b", T-1)]
        self.assertEqual(score(rows, 119*T+1)["frozen"], 2)
        self.assertEqual(score(rows[::-1], 0)["maximum"], 2)
        self.assertEqual(score([rows[0], record("b", T)], 0)["maximum"], 1)

    def test_zero_is_allowed_and_negative_prices_are_excluded(self):
        for rest, hits in ((120*T, 1), (120*T+1, 0)):
            stats = score([record("a", rest)], 1)
            self.assertEqual(stats["zero"], hits)
            self.assertEqual(stats["maximum"], hits)
            self.assertEqual(stats["over_at_zero"], 1 - hits)
            self.assertEqual(stats["all_prices_forced_misses"], 0)

    def test_incompatible_boot_medians_are_counted_once_outside_the_conflicts(self):
        # Raising the second median by half a ns eliminates the intersection.
        rows = [record("a", medians=(200, 301))]
        self.assertEqual(score(rows, 0)["maximum"], 0)
        # These two feasible rows require different estimates on identical units.
        rows.extend([record("b"), record("c", medians=(400, 600))])
        stats = score(rows, 120*T)
        self.assertEqual(stats["no_common_estimate"], 1)
        self.assertEqual(stats["all_prices_forced_misses"], 2)
        self.assertEqual(stats["maximum"], 1)


class LaunchEvidence(TestCase):
    def test_both_boot_bounds_without_refitting_or_loading_earlier_panels(self):
        excluded = {p.ARCHIVE for p in transfer_replay.FIRST + transfer_replay.SECOND}
        read = revision.read

        def limited(path):
            self.assertNotIn(path, excluded)
            return read(path)

        with mock.patch.object(study.model, "fit", side_effect=AssertionError), \
                mock.patch.object(revision, "read", side_effect=limited):
            result = study.verify()
        fields = ("frozen", "maximum", "over", "zero", "over_at_zero",
                  "launch_alone_over", "all_prices_forced_misses")
        for route, name, n, expected in (
                ("direct", "all", 187, ((111, 113, 55, 53, 12, 4, 13), (155, 157, 24, 81, 0, 3, 4),
                                        (173, 177, 13, 97, 0, 3, 2))),
                ("direct", "below_10ms", 146, ((82, 84, 44, 25, 4, 4, 13), (115, 117, 23, 40, 0, 3, 4),
                                               (132, 136, 13, 56, 0, 3, 2))),
                ("worker", "all", 187, ((114, 114, 54, 54, 12, 4, 11), (154, 156, 25, 81, 0, 3, 4),
                                        (173, 177, 13, 97, 0, 3, 2))),
                ("worker", "below_10ms", 146, ((85, 85, 43, 26, 4, 4, 11), (114, 116, 24, 40, 0, 3, 4),
                                               (132, 136, 13, 56, 0, 3, 2)))):
            group = result[route][name]
            self.assertEqual(group["n"], n)
            for pct, counts in zip(("10", "20", "30"), expected, strict=True):
                stats = group[pct]
                self.assertEqual(tuple(stats[k] for k in fields), counts)
                self.assertEqual(stats["no_common_estimate"], 0)
                self.assertEqual(stats["under"], n - stats["frozen"] - stats["over"])
                self.assertEqual(stats["under_at_zero"], n - stats["zero"] - stats["over_at_zero"])

        for name, maxima in (("direct", (90, 125, 139)), ("worker", (91, 124, 139))):
            divided = result[name]["by_native_launch"]
            wrapped = divided["wait4 with setarch"]
            bare = divided["wait4 direct exec"]
            self.assertEqual((wrapped["n"], bare["n"]), (143, 44))
            for pct, high, low in zip(("10", "20", "30"), maxima, (32, 43, 44), strict=True):
                overall = result[name]["all"][pct]
                self.assertEqual(overall["frozen"], wrapped[pct]["frozen"] + bare[pct]["frozen"])
                self.assertEqual((wrapped[pct]["maximum"], bare[pct]["maximum"]), (high, low))
                self.assertLessEqual(overall["maximum"], high + low)

    def test_request_order_and_priced_units_are_bound(self):
        data = revision.read(transfer_replay.ARCHIVE)
        rows = data["rows"]
        with self.assertRaisesRegex(ValueError, "requests or order"):
            study.verify(dict(data, rows=rows[::-1]))
        changed = deepcopy(rows[-1])
        changed["result"]["work_measurement"]["instructions"] += 1
        with self.assertRaisesRegex(ValueError, "different launch evidence"):
            study.verify(dict(data, rows=[*rows[:-1], changed]))
