"""Check the frozen Milan replay, measurement joins, and two-boot error boundary."""
from unittest import TestCase
from unittest.mock import patch

from . import device_historical as study


class Historical(TestCase):
    def test_registered_results(self):
        report = study.registered_score()
        self.assertEqual((report["authority"], report["launches"]), ("diagnostic_only", 2616))
        limits = dict(n=624, split=12, native_timeouts=249, false_pass=0, false_timeout=0)
        worker = report["worker"]
        self.assertEqual(worker["limits"], limits)
        self.assertEqual(worker["groups"]["third"]["within_30pct"], 173)
        self.assertEqual(worker["groups"]["third"]["per_boot"], [175, 174])
        for i, batch in enumerate(report["direct"]):
            for arm in ("base", "plus"):
                result = batch[arm]
                self.assertEqual(result["limits"], limits)
                self.assertEqual([(g["n"], g["per_boot"], g["within_30pct"]) for g in result["groups"].values()],
                                 [(160, [160], 160), (14, [10, 10], 9), (3, [3], 3),
                                  (35, [33, 33], 33), (187, [175, 173], 172)])
                self.assertEqual(result["changed_30pct"],
                                 ["frontier_locality_clock/locality-narrow-forward-x11/frontier"])
            self.assertEqual(batch["drift"]["over_one_pct"], (3, 6)[i])
            self.assertEqual(batch["drift"]["largest"], dict(case="gce-v13-inversions-203/radix-ties",
                                                            before_ns=67_656_023, after_ns=63_121_464))
        self.assertEqual([report["repeat"][arm]["over_one_pct"] for arm in ("base", "plus")], [2, 4])
        cost = report["cost"]
        self.assertEqual(cost["cpu_ns"], dict(base=152_337_945_000, plus=155_299_687_000))
        self.assertEqual((cost["pairs"], cost["slower"]), (1308, 763))
        self.assertAlmostEqual(cost["total_ratio"], 1.019441919)

    def test_inclusive_error_band_and_boot_disagreement(self):
        rows = [dict(case=str(i), gce_samples_ns=[100], peer_samples_ns=samples)
                for i, samples in enumerate(([100], [100], [100, 101], [99, 100]))]
        with patch.object(study, "DEADLINES", 0), patch.object(study, "GROUPS", (("sample", 4, 2),)):
            scores, passed = study.accuracy(rows, [70, 130, 70, 130])
            self.assertEqual(scores["sample"]["per_boot"], [4, 2])
            self.assertEqual(passed, {"0": True, "1": True, "2": False, "3": False})
            del rows[-1]["peer_samples_ns"]
            with self.assertRaisesRegex(ValueError, "boot"):
                study.accuracy(rows, [70, 130, 70, 130])

    def test_archive_and_campaign_identity(self):
        data = study.revision.read(study.ARCHIVE)
        meta = data["meta"]
        clients = meta["clients"]
        changed = "0" * 64
        for key, value in (("cpu", [3.0]), ("clients", dict(clients, plus=changed)),
                           ("clients", dict(clients, base=clients["plus"])), ("driver", changed),
                           ("model", changed), ("registration", changed), ("max_capture", 1 << 16)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "campaign"):
                study.score(dict(data, meta=dict(meta, **{key: value})))
        custom = dict(data, meta=dict(meta, clients=dict(clients, plus=changed)))
        rows = data["rows"][0]["base"]
        with patch.object(study, "references", return_value=rows):
            self.assertIs(study.checked(custom, study.model.read_model(), changed, 3), rows)
        # A different legal timing is still a different archive.
        data["rows"][0]["base"][0]["wall_ns"] += 1
        with patch.object(study.revision, "read", return_value=data), self.assertRaisesRegex(ValueError, "measurements"):
            study.registered_score()

    def test_reject_malformed_or_reused_measurements(self):
        data = study.revision.read(study.ARCHIVE)
        first, last = data["rows"]
        rows = first["base"]
        row = rows[0]
        missing = row.copy()
        del missing["rep_locality"]
        overflow = dict(row["activity"], periodic_changes=row["activity"]["changes"] + 1)
        for wrong in (rows[:-1], rows[::-1], first["plus"], [missing, *rows[1:]],
                      [dict(row, activity=overflow), *rows[1:]], [dict(row, cpu_ns=True), *rows[1:]],
                      [dict(row, source="extra"), *rows[1:]], [dict(row, arm="native"), *rows[1:]]):
            edited = dict(data, rows=[dict(first, base=wrong), last])
            with patch.object(study, "references", return_value=rows), self.assertRaises(ValueError):
                study.checked(edited, study.model.read_model(), study.walk_measure.COMBINED, 3)
        for batches in ([first], [first, first], [dict(first, third=rows), last]):
            with patch.object(study, "references", return_value=rows), self.assertRaises(ValueError):
                study.checked(dict(data, rows=batches), study.model.read_model(), study.walk_measure.COMBINED, 3)
