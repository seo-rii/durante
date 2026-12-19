"""Verify the limits of a single price vector without an optimizer."""
import json
from unittest import TestCase, mock

from experiments.locality import parallel, revision, timing_certificate as study


class TimingCertificate(TestCase):
    def test_milan_cohort(self):
        _, development, external, *_ = revision.validate(revision.read())
        worker = [r for r in external if r["reference"] == "aonohako_wait_rusage"]
        rows = development + worker + parallel.load()
        self.assertEqual(study.model.fingerprint(json.loads(study.WITNESSES.read_bytes())),
                         "9a783e1bc446d28b00711ef831e384f661d9b8418d79e9c9dae232d2f70fbfb2")
        with mock.patch.object(study.model, "estimate_ns", side_effect=AssertionError):
            proof = study.verify(rows)
        self.assertEqual((proof["n"], proof["features"]), (298, 22))
        for target, expected in (("median", [11, 1]), ("any_reading", [8, 0])):
            self.assertEqual([proof[target][key]["forced_misses"] for key in ("20", "30")], expected)
            self.assertEqual(proof[target]["30"]["minimum_misses"], expected[1])
        self.assertEqual(proof["any_reading"]["30"]["witnesses"], [])
        # Removing the example's qualifying rates cannot establish zero errors.
        data = json.loads(study.WITNESSES.read_bytes())
        data["any_reading"]["example_30_ticks"] = [0] * len(study.KEYS)
        with mock.patch.object(study, "WITNESSES") as file:
            file.read_bytes.return_value = json.dumps(data).encode()
            with self.assertRaisesRegex(ValueError, "no timing witnesses"):
                study.verify(rows)
        with self.assertRaisesRegex(ValueError, "cohort"):
            study.verify(rows[:-1] + [rows[0]])
        with self.assertRaisesRegex(ValueError, "boundary"):
            study.verify([dict(rows[0], reference="standalone_wait4"), *rows[1:]])
        index = next(i for i, r in enumerate(rows) if min(r["gce_samples_ns"]) > 20_000_000
                     and max(r["gce_samples_ns"]) - min(r["gce_samples_ns"]) < 1_000_000)
        changed = rows.copy()
        changed[index] = dict(rows[index], instructions=rows[index]["instructions"] + 1)
        with self.assertRaisesRegex(ValueError, "stable timing panel"):
            study.verify(changed)

    def test_rounding_and_relaxation(self):
        # A reported ceiling of 80 ns requires a charge strictly above 79.
        self.assertEqual(study.bounds([100] * 7, 20, False), (79, 120))
        self.assertEqual(study.bounds([101] * 7, 20, False), (80, 121))
        self.assertEqual(study.bounds([97] + [100] * 5 + [103], 20, True), (77, 123))

    def test_inequality_in_every_term_and_overlapping_rows(self):
        units = (1,) + (0,) * (len(study.KEYS) - 1)
        data = {"long": ([151] * 7, units), "short": ([100] * 7, units)}
        proof = dict(copies=1, terms={"long": 1, "short": -1})
        # The strict lower bound is 120 and the inclusive upper is also 120.
        self.assertEqual(study.contradictions(data, [proof], 20, False)["forced_misses"], 1)
        # Duplicating a group, even with a high weight, cannot prove a second error.
        many = study.contradictions(data, [proof, dict(proof, copies=99)], 20, False)
        self.assertEqual((many["forced_misses"], many["copies"], many["max_overlap"]), (1, 100, 100))
        # Three pairwise contradictions sharing endpoints in a triangle
        # need two errors. No two of these groups are disjoint.
        triangle = dict(data, longer=([300] * 7, units))
        other = [dict(copies=1, terms={"longer": 1, k: -1}) for k in data]
        self.assertEqual(study.contradictions(triangle, [proof, *other], 20, False)["forced_misses"], 2)
        for copies in (True, 0, -1, 1.0):
            with self.assertRaisesRegex(ValueError, "copies"):
                study.contradictions(data, [dict(proof, copies=copies)], 20, False)
        with self.assertRaisesRegex(ValueError, "intervals"):
            study.contradictions(data, [proof], 30, False)
        for weight in (True, 0, 1.0):
            with self.assertRaisesRegex(ValueError, "multiplicity"):
                study.contradictions(data, [dict(proof, terms=dict(proof["terms"], long=weight))], 20, False)
        data["long"] = [151] * 7, units[:-1] + (1,)
        with self.assertRaisesRegex(ValueError, "every term"):
            study.contradictions(data, [proof], 20, False)

    def test_attainability_checks_exact_nanosecond_rounding_and_nonnegative_rates(self):
        units = (1,) + (0,) * (len(study.KEYS) - 1)
        data = {"one": ([100] * 7, units)}
        for ticks, expected in ((69_000_000_000, ["one"]), (69_000_000_001, []),
                                (130_000_000_000, []), (130_000_000_001, ["one"])):
            rates = [ticks, *units[1:]]
            self.assertEqual(study.misses_at_30(data, rates, False), expected)
        for invalid in (-1, False, 0.0):
            with self.assertRaisesRegex(ValueError, "timing example"):
                study.misses_at_30(data, [invalid, *units[1:]], False)
