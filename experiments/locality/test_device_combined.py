"""Check identity, ordering, exact pricing and native labels in the paired replay."""
from unittest import TestCase
from unittest.mock import patch

from . import device_combined as trial
from collect import Invalid


class Combined(TestCase):
    def test_schedule(self):
        order = list(trial.schedule(3))
        first, second = order[:6], order[6:]
        self.assertEqual([(r, d, i) for r, d, i, _ in first], [(0, "forward", i // 2) for i in range(6)])
        self.assertEqual([(r, d, i) for r, d, i, _ in second], [(1, "reverse", 2 - i // 2) for i in range(6)])
        self.assertEqual([a for *_, a in first], ["control", "altered", "altered", "control", "control", "altered"])
        self.assertEqual([a for *_, a in first], [a for *_, a in reversed(second)])

    def test_registration_and_counters(self):
        with patch.object(trial, "ARCHIVE_SHA256", "0" * 64), self.assertRaisesRegex(Invalid, "archive"):
            trial.registered_score()
        data = trial.revision.read(trial.ARCHIVE)
        sha = trial.walk_measure.COMBINED
        rows = data["rows"]
        with self.assertRaisesRegex(Invalid, "incomplete"):
            trial.validate(dict(data, rows=rows[:-1]), sha)
        with self.assertRaisesRegex(Invalid, "protocol"):
            trial.validate(data, "0" * 64)
        for key, value in (("cpu", True), ("clock", 1), ("client", []), ("rounds", 2.0),
                           ("binaries", dict(data["header"]["binaries"], control=sha))):
            with self.subTest(header=key), self.assertRaisesRegex(Invalid, "protocol"):
                trial.validate(dict(data, header=dict(data["header"], **{key: value})), sha)
        for row in [rows[1], rows[-2], dict(rows[0], repeat=False), dict(rows[0], extra=1),
                    dict(rows[0], input_sha256=""), dict(rows[0], binary_sha256=""), dict(rows[0], stdout_sha256=""),
                    dict(rows[0], cpu_ns=1), dict(rows[0], estimate_ns=rows[0]["estimate_ns"] + 1),
                    dict(rows[0], activity=dict(rows[0]["activity"], changes=1 << 63))]:
            with self.assertRaises(ValueError):
                trial.validate(dict(data, rows=[row, *rows[1:]]), sha)
        # A changed but individually plausible wait4 reading must still fail the archive pin.
        rows[0]["cpu_ns"] += 1000
        with patch.object(trial.revision, "read", return_value=data), self.assertRaisesRegex(Invalid, "measurements"):
            trial.registered_score()

    def test_bracket_and_vote_holds(self):
        cells = {}
        ac, tle = trial.votes.AC, trial.votes.TLE
        for ms in trial.votes.limits.LIMITS:
            first, actual = (ac, tle) if ms < 16 else (tle, ac)
            cells[0, ms] = dict(cpu0=[first, actual, actual], cpu2=[first, actual, actual])
        cells[0, 8]["cpu0"][-1] = ac
        schedules = dict(forward=[dict(estimates=[16_000_000])], reverse=[dict(estimates=[4_000_000])])
        expected = dict(held=7, forward_correct=7, reverse_correct=6, bracketed=1, forward_both=1, reverse_both=0)
        self.assertEqual(trial.deadlines(cells, schedules), expected)

    def test_registered_result(self):
        result = trial.registered_score()
        self.assertEqual((result["authority"], result["launches"]), ("diagnostic_only", 1920))
        self.assertEqual(tuple(result["limits_ms"]), (2, 4, 8, 16, 32, 64, 128, 256))
        a, b = (result["scores"][k] for k in trial.ARMS)
        self.assertEqual(a["missed_2x"], {"cycle": 4})
        self.assertEqual(b["missed_2x"], {"matrix": 6})
        self.assertEqual(result["first_cpu"]["ratios"]["algorithms"], dict(n=240, agreed=234, order=222, within=229))
        self.assertEqual((a["cpu_ns"], b["cpu_ns"]), (190_733_063_000, 191_366_662_000))
        self.assertEqual((a["wall_ns"], b["wall_ns"]), (201_349_292_981, 200_166_826_901))
        self.assertEqual(a["deadlines"], dict(held=3676, forward_correct=3550, reverse_correct=3551,
                                             bracketed=450, forward_both=344, reverse_both=345))
        self.assertEqual(b["deadlines"], dict(held=3676, forward_correct=3561, reverse_correct=3561,
                                             bracketed=450, forward_both=350, reverse_both=350))
        for x, correct, strict in ((a, 98, 61), (b, 108, 69)):
            w = x["winners"]
            self.assertEqual((w["n"], w["distinct_pairs"]), (151, 110))
            for d in ("forward", "reverse"):
                self.assertEqual((w[d]["correct"], w[d]["all_limits_correct"]), (correct, strict))
        for group, n, agree, orders, ratios in (("algorithms", 240, 234, (212, 222), (145, 150)),
                                               ("growth", 360, 357, (353, 353), (347, 351)),
                                               ("distribution", 240, 221, (170, 178), (196, 206))):
            for x, order, hit in zip((a, b), orders, ratios, strict=True):
                self.assertEqual(x["ratios"][group], dict(n=n, agreed=agree, order=order, within=hit))
        for cutoff, far, near, hits, below in (("150", 128, 101, (108, 111), (80, 80)),
                                               ("200", 65, 168, (61, 59), (147, 147)),
                                               ("400", 24, 212, (10, 12), (209, 209))):
            for x, caught, close in zip((a, b), hits, below, strict=True):
                self.assertEqual(x["slowdowns"][cutoff],
                                 dict(far=far, detected=caught, near=near, below=close, reversed=0))
