"""Check the full native AC/WA/TLE matrix against the registered nine contest cells."""
from collections import Counter
from copy import deepcopy
import gzip
import json
from unittest import TestCase, mock

from experiments.locality import contest as c


class Contest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(gzip.decompress(c.ARCHIVE.read_bytes()), object_pairs_hook=c.model.unique)
        cls.rows = c.validate(cls.data)
        cls.frozen = c.model.read_model()

    def test_original_six_are_a_subset_not_an_additional_sample(self):
        self.assertEqual(c.model.fingerprint(self.data),
                         "31db4f70fdd9585a9f7790e4596705ab3f708f0d52a6a290ff78cc19a1dbf4e4")
        self.assertEqual(len({r["binary_sha256"] for r in self.rows}), 12)
        self.assertEqual(len({r["input_sha256"] for r in self.rows}), 9)
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in self.rows}), 24)
        rows = {r["case"]: r for r in self.rows}
        self.assertEqual(len(rows), 24)
        for r in c.boundary.load(c.validation.LIMITS, c.validation.INPUTS)[1]:
            full = rows[r["case"]]
            self.assertEqual(c.model.features(full), c.model.features(r))
            for a, b in zip(r["limits"], full["limits"][:2], strict=True):
                self.assertEqual(a["request_sha256"], b["request_sha256"])
                self.assertEqual([t["trial_sha256"] for t in a["trials"]],
                                 [t["trial_sha256"] for t in b["trials"]])

    def test_output_and_cpu_are_separate(self):
        summary = c.score(self.rows, self.frozen)
        self.assertEqual(summary["all"]["split_cells"], 0)
        counts = summary["all"]["trials"]
        self.assertEqual((counts["correct"], counts["n"]), (264, 324))
        self.assertEqual((counts["missed_timeouts"], counts["false_timeouts"]), (36, 24))
        matrix = summary["all"]["unanimous"]["actual_to_predicted"]
        self.assertEqual(matrix[c.TLE], {c.AC: 4, c.WA: 2, c.TLE: 15})
        self.assertEqual(matrix[c.WA], {c.AC: 0, c.WA: 13, c.TLE: 2})
        self.assertEqual(summary["tight"]["unanimous"]["correct"], 20)
        self.assertEqual(summary["contest"]["unanimous"]["correct"], 9)
        self.assertEqual(summary["ample_timing"]["n"], 12)
        self.assertEqual(Counter(x["boundary"] for x in summary["cells"]),
                         dict(low=15, high=15, contest=9, stress=3, ample=12))
        self.assertEqual(len({r["trial_sha256"] for row in self.rows for t in row["limits"]
                              for r in t["trials"]}), 324)

    def test_equality_preserves_wrong_answer_and_split_votes_are_not_unanimous(self):
        ns = 1_000_000
        wa = dict(status=c.WA, verdict_source="stdout", stdout_sha256="bad")
        tle = dict(status=c.TLE, verdict_source="cpu_time_final")
        row = dict(role="wrong", held_out=True, expected_sha256="bad", oracle_sha256="good",
                   limits=[dict(boundary="low", cell="one", limit_ms=1, trials=[wa, tle] * 3)])
        for estimate, want in ((ns, c.WA), (ns + 1, c.TLE)):
            with mock.patch.object(c.validation, "times", return_value={"price": [estimate]}):
                cells = c.decisions([row], {})
                self.assertEqual(cells[0]["predicted"], want)
                result = c.totals(cells)
                self.assertEqual(result["split_cells"], 1)
                self.assertEqual(result["unanimous"]["n"], 0)
                self.assertEqual(result["trials"]["correct"], 3)

    def test_changed_receipt_or_omitted_timeout_fails(self):
        for key in ("limit_ms", "trials", "request_sha256"):
            data = deepcopy(self.data)
            cell = data["rows"][0]["limits"][0]
            cell[key] = None
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "contest receipts"):
                c.validate(data)
