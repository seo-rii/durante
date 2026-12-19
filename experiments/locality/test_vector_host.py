"""Test the native-only topology control and comparison with fixed predictions."""
from copy import deepcopy
from fractions import Fraction
from itertools import permutations
import subprocess
from unittest import TestCase, mock

from experiments.locality import revision, vector_host as study


class VectorHost(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(study.ARCHIVE)
        # Keep mutation tests independent of the cost of generating input bytes.
        cls.inputs = study.specs()
        cls.enterClassContext(mock.patch.object(study, "specs", return_value=cls.inputs))

    def test_frozen_native_crossover(self):
        self.assertEqual(study.model.fingerprint(self.data),
                         "99d1db985a9de28bf6781d5da45f97d3da93487cabcb2b2bbea65840df0a84e5")
        seq = self.data["rows"]
        orders = [tuple(row["arm"] for row in seq[i:i + 3]) for i in range(0, len(seq), 3)]
        self.assertCountEqual(orders, permutations(("alone", "other", "sibling")))
        for i, block in enumerate(seq):
            self.assertEqual(block["trial"], i // 3)
            if block["arm"] != "alone":
                self.assertGreater(block["peer_ns"], sum(t[2] for t in block["times"]))
        results = study.score(self.data)
        self.assertEqual((results["authority"], results["launches"]), ("diagnostic_only", 1584))
        self.assertEqual([results["panels"][k]["n"] for k in self.inputs], [12, 44, 32])
        self.assertEqual(results["panels"]["all"], {
            "n": 88, "median_sibling_ratio": 1.464, "median_other_ratio": 1.0003,
            "min_ratio": 1.0072, "max_ratio": 2.3669, "median_min_worst_pct": 18.8156,
            "max_min_worst_pct": 40.5984, "incompatible_20pct": 43, "incompatible_30pct": 32,
        })

    def test_topology_and_receipts(self):
        meta = self.data["meta"]
        changes = [dict(unexpected=1), dict(peer=""), dict(reference=""), dict(model=""),
                   dict(kernel=None), dict(cpu=False), dict(siblings="0,1"), dict(separate="1,3"),
                   dict(siblings="0,4,6"), dict(separate="2,6,6"), dict(siblings="4,0"),
                   dict(siblings="0-4"), dict(separate="2-1,6"), dict(separate="2,"),
                   dict(placement=dict(meta["placement"], other=4)),
                   dict(placement=dict(meta["placement"], alone=0))]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.validate(dict(self.data, meta=dict(meta, **change)))
        pair = dict(meta, siblings="0-1,4-5", separate="2-3,6-7")
        self.assertEqual(len(study.validate(dict(self.data, meta=pair))), 88)

    def test_schedule_order_and_peer_progress(self):
        original = self.data["rows"]
        for replacement in (original[:-1], original + original[:1], original[::-1]):
            with self.assertRaises(ValueError):
                study.validate(dict(self.data, rows=replacement))
        for i, change in ((0, dict(peer_ns=1)), (0, dict(trial=False)), (0, dict(arm="other")),
                          (1, dict(chunks=0)), (2, dict(peer_ns=0)), (2, dict(chunks=True))):
            rows = original.copy()
            rows[i] = dict(rows[i], **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.validate(dict(self.data, rows=rows))
        t = original[1]["times"]
        for first in ([t[0][0], True, 1], [t[0][0], 1, 0], [*t[0], 1], t[1], None):
            rows = original.copy()
            rows[1] = dict(rows[1], times=[first, *t[1:]])
            with self.subTest(first=first), self.assertRaises(ValueError):
                study.validate(dict(self.data, rows=rows))

    def test_integer_minimum_over_both_orderings(self):
        for a, b in ((10, 15), (70, 130), (7, 13), (21, 6), (Fraction(5, 2), Fraction(9, 2))):
            direct = min(max(Fraction(abs(p - t), t) for t in (a, b)) for p in range(1, 131))
            self.assertEqual(study.minimum_worst(a, b), direct)
            self.assertEqual(study.minimum_worst(b, a), direct)
        self.assertEqual(study.minimum_worst(70, 130), Fraction(3, 10))
        self.assertGreater(study.minimum_worst(7, 13), Fraction(3, 10))

    def test_one_prediction_for_both_and_exact_threshold(self):
        data = deepcopy(self.data)
        for row in data["rows"]:
            for sample in row["times"]:
                sample[1] = {"sibling": 70, "alone": 130, "other": 91}[row["arm"]]
        score = study.score(data)["panels"]["all"]
        self.assertEqual((score["incompatible_20pct"], score["incompatible_30pct"]), (88, 0))
        panels = {name: dict(cases=[dict(spec, before_ns=90, current_ns=91) for spec in cases])
                  for name, cases in self.inputs.items()}
        result = study.score_predictions(data, panels)["all"]
        self.assertEqual(result["other"]["current"]["median_pct"], 0)
        self.assertEqual(result["both"]["current"]["within_30"], 88)
        self.assertEqual(result["both"]["before"]["within_30"], 0)
        self.assertEqual(result["sibling"]["before"]["within_30"], 88)
        for change in (dict(input_sha256=""), dict(instructions=1), dict(current_ns=False)):
            broken = deepcopy(panels)
            broken["vector-update"]["cases"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.score_predictions(data, broken)

    def test_stalled_peer_is_reaped(self):
        popen = self.enterContext(mock.patch.object(subprocess, "Popen"))
        self.enterContext(mock.patch.object(study.select, "select", return_value=([1], [], [])))
        self.enterContext(mock.patch.object(study.os, "sched_getaffinity", return_value={4}))
        proc = popen.return_value.__enter__.return_value
        proc.stdout.readline.return_value = "ready\n"
        proc.wait.side_effect = [subprocess.TimeoutExpired("peer", 10), -9]
        with self.assertRaises(subprocess.TimeoutExpired), study.load(4, {}):
            pass
        proc.stdin.close.assert_called_once()
        proc.kill.assert_called_once()
        self.assertEqual(proc.wait.call_args_list, [mock.call(timeout=10), mock.call()])
