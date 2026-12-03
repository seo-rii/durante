import copy
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import score


def pair(rep, nohuge_cpu=200, huge_cpu=120):
    rows = []
    for mode, cpu, minor in (("nohuge", nohuge_cpu, 65536), ("huge", huge_cpu, 536)):
        before = {"user_us": 1, "system_us": 1, "major_faults": 0, "minor_faults": 2}
        after = {**before, "user_us": 2, "minor_faults": 2 + minor}
        rows.append({"rep": rep, "mode": mode, "exit": 0, "cpu": 1, "bytes": 268435456,
                     "address_mod_2m": 0, "touched_pages": 65536, "checksum": 4227072,
                     "anon_huge_kb": 0 if mode == "nohuge" else 262144,
                     "before": before, "after": after, "before_cpu_ns": 2000, "after_cpu_ns": 2000 + cpu,
                     "cpu_ns": cpu, "minor_faults": minor, "major_faults": 0})
    return rows


class ResidentPages(unittest.TestCase):
    def test_median_of_ratios_and_observed_backing(self):
        rows = [r for n in range(1, 8) for r in pair(n, 120 + n)]
        for r in rows[1:6:2]:
            r["anon_huge_kb"] = 65536
        rows[1]["anon_huge_kb"] = -1
        price, info = score.calibration_price(rows)
        self.assertEqual(info["qualified_pairs"], 4)
        self.assertIn("smaps", info["pairs"][0]["reasons"][0])
        self.assertEqual(price, Fraction(11, 2 * 65000))
        rows[7]["anon_huge_kb"] = 0
        self.assertIsNone(score.calibration_price(rows)[0])

    def test_retains_signed_cost_and_requires_positive_avoided_faults(self):
        rows = [r for n in range(1, 8) for r in pair(n, 100, 120)]
        rows[0]["minor_faults"] = 536
        rows[0]["after"]["minor_faults"] = rows[0]["before"]["minor_faults"] + 536
        price, report = score.calibration_price(rows)
        self.assertIsNone(price)
        self.assertEqual(report["qualified_pairs"], 6)
        self.assertEqual(report["median_ns_per_avoided_fault"], [-1, 3250])
        self.assertEqual(report["unavailable_reason"], "nonpositive median price")

    def test_changed_interval_and_run_order_fail(self):
        rows = [r for n in range(1, 8) for r in pair(n)]
        for edit in ("cpu_ns", "minor_faults"):
            altered = copy.deepcopy(rows)
            altered[0][edit] += 1
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                score.calibration_price(altered)
        with self.assertRaisesRegex(ValueError, "schedule"):
            score.calibration_price([rows[1], rows[0], *rows[2:]])
        for invalid in (-2, True, 262145):
            rows[1]["anon_huge_kb"] = invalid
            with self.assertRaisesRegex(ValueError, "invalid observed huge-page"):
                score.calibration_price(rows)

    def test_gce_audit_binds_negative_observation_without_applying_it(self):
        registration = json.loads((score.HERE / "registration.json").read_bytes())
        price, report = score.calibration_price([r for n in range(1, 8) for r in pair(n, 100, 120)])
        self.assertIsNone(price)
        report["raw_sha256"] = "1" * 64
        platform = dict(registration["gce"], name="reference", instance_id="12", disk_id="34",
                        source=score.CALIBRATION_FREEZE, registration_sha256=score.REGISTRATION_SHA256,
                        disk_auto_delete=True, image_id=registration["gce"]["boot_image_id"])
        remove = dict(name="reference", instance="12", disk="34", instance_http=404, boot_disk_http=404)
        boot = dict(instance_id="12", boot_id="boot", cpu1_thread_siblings="1")
        identity = dict(cpu1=registration["gce"]["model"], cpu1_thread_siblings="1")
        audit = dict(registered_commit=score.CALIBRATION_FREEZE, registration_sha256=score.REGISTRATION_SHA256,
                     instance_id="12", boot_id="boot", raw_sha256=report["raw_sha256"], raw_rows=14, required_pairs=4,
                     qualified_pairs=7, price_ns_per_avoided_fault=[-1, 3250], cleanup_http={"disks": 404, "instances": 404})
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for filename, obj in (("platform", platform), ("cleanup", remove), ("boot-key", boot), ("audit", audit)):
                (folder / (filename + ".json")).write_text(json.dumps(obj))
            score.verify_gce(folder, registration, identity, report)
            for wrong in ({"price_ns_per_avoided_fault": None}, {"raw_sha256": "2" * 64}):
                (folder / "audit.json").write_text(json.dumps({**audit, **wrong}))
                with self.assertRaisesRegex(ValueError, "audit differs"):
                    score.verify_gce(folder, registration, identity, report)

    def test_resident_and_system_caps_and_inclusive_rank_two(self):
        row = {"cpu_ns": 1000, "system_ns": 100, "minor_faults": 200, "peak_rss_kib": 9}
        self.assertEqual(score.charged(row, Fraction(2), 10), Fraction(3955, 2))
        self.assertEqual(score.charged(row, Fraction(2), 1000), 1800)
        row["minor_faults"] = 1
        self.assertEqual(score.charged(row, Fraction(2), 10), 1990)
        for ns, expected in ((699, False), (700, True), (1300, True), (1301, False)):
            result = score.compare([Fraction(0), Fraction(ns)] + [Fraction(9999)] * 3, 1000)
            self.assertEqual(result["within_30"], expected)


if __name__ == "__main__":
    unittest.main()
