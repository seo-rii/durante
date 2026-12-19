"""The first Atlas observation is a closed historical cohort, never a new installation."""
from unittest import TestCase

from experiments.locality import atlas_first as first, atlas_replay, default_model as model, revision, transfer, validation
from experiments.locality.test_default_model import forwarded
from experiments.locality.test_fixtures import activity_v2


class FirstAtlas(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = revision.read(atlas_replay.ARCHIVE)["reference"]
        cls.data = revision.read(first.ARCHIVE)
        cls.prices = validation.candidates()

    def test_initial_fresh_pairs(self):
        result = first.score(self.reference, self.prices)
        self.assertEqual(model.fingerprint(result["meta"]["host"]),
                         "25ee89151c262abf33587c1c5c61d1f78d68e9181f8656989c13d1fc8c0082db")
        for key, expected in (("additional", (1144, 7.38, 24.24, 1026, 1110)),
                              ("median_at_least_20ms", (67, 22.86, 44.33, 23, 54)),
                              ("long", (27, 23.79, 43.18, 8, 22))):
            row = result[key]["ordinary"]
            self.assertEqual(tuple(row[k] for k in ("n", "median_pct", "p95_pct", "within_20pct", "within_30pct")),
                             expected)
        # The original score file had no per-problem counts or 20ms cut.
        for key, digest in (("additional", "a9a2ca2ac34d7dbd2f0bfa3d0b23aab51e15fe94540fd653c42a8c291291ef66"),
                            ("long", "48b1e61bb3ba1f8ec14eee5493e832ff5b748b71984466f8fc222af19cd1e024")):
            original = {k: v for k, v in result[key].items() if k != "problems"}
            self.assertEqual(model.fingerprint(original), digest)

    def test_capture_integrity(self):
        measured = self.data["measured"]
        self.assertEqual(len(measured), 2150)
        for data, reference in (
            (self.data, self.reference[::-1]),
            (dict(self.data, labels=self.data["labels"][1:]), self.reference),
            (dict(self.data, meta=dict(self.data["meta"], client=model.NEW_CLIENT)), self.reference),
            (dict(self.data, measured=[dict(measured[0], instructions=1), *measured[1:]]), self.reference),
        ):
            with self.assertRaisesRegex(ValueError, "first Atlas capture"):
                first.attach(data, reference)
        with self.assertRaisesRegex(ValueError, "prices"):
            first.score(self.reference, dict(self.prices, work=self.prices["ordinary"]))

    def test_no_historical_worker_acceptance(self):
        frozen = self.prices["ordinary"]
        report = forwarded(frozen["engine"])
        report["activity"].update(activity_v2())
        report["rep_locality"] = dict(dict.fromkeys(model.native.REP_LOCALITY, 0), version=1)
        report["installation"].update(source_commit=transfer.BEFORE_SPACING,
                                      client_sha256=transfer.BEFORE_SPACING_CLIENT)
        with self.assertRaisesRegex(ValueError, "incompatible installation"):
            model.predict(report, frozen)
