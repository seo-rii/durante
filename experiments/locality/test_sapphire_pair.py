"""Offline validation of the long direct capture and its two native clocks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import sapphire_pair as study


class PairedRuns(TestCase):
    def test_case_order_and_first_client_reverse_together(self):
        self.assertEqual(list(study.schedule(3)), [
            (0, 0, "base"), (0, 0, "plus"), (0, 1, "plus"), (0, 1, "base"), (0, 2, "base"), (0, 2, "plus"),
            (1, 2, "plus"), (1, 2, "base"), (1, 1, "base"), (1, 1, "plus"), (1, 0, "plus"), (1, 0, "base"),
        ])

    def test_registered_orders_and_absolute_regression_on_both_passes(self):
        with patch.object(study.benchmark, "measure") as run:
            report = study.registered_score()
            run.assert_not_called()
        self.assertEqual((report["authority"], report["training"]), ("diagnostic_only", "Milan"))
        self.assertEqual((report["launches"], len(report["passes"])), (160, 2))
        for batch in report["passes"]:
            self.assertEqual(set(batch), {"base", "plus"})
            for arm in batch.values():
                panel = arm["all"]
                self.assertEqual((panel["cases"], panel["groups"], panel["pairs"]), (40, 6, 114))
                for key, n in (("order", 100), ("order_10pct", 79)):
                    counts = panel[key]
                    self.assertEqual((counts["stable"], counts["correct"], counts["unresolved"]), (n, n, 114 - n))
                speed = panel["speed"]
                self.assertAlmostEqual(speed["durante_milan"]["p95"], 1.037, places=3)
                self.assertAlmostEqual(speed["durante_peer"]["p95"], 1.059, places=3)
                self.assertAlmostEqual(speed["milan_peer"]["p95"], 1.050, places=3)
            for arm, p95 in (("base", 1.132), ("plus", 2.322)):
                error = batch[arm]["all"]["absolute"]["durante_milan"]
                self.assertAlmostEqual(error["p95"], p95, places=3)
            paths = batch["plus"]["by_problem"]["paths"]
            self.assertEqual(paths["cases"], 7)
            self.assertGreater(paths["absolute"]["outside_native_range"]["median"], 1.8)

    def test_repeated_scans_preserve_order_and_recover_long_path_times(self):
        for candidate in ("footprint", "overlap", "depth", "cursors", "resident", "recurrence", "traversal", "layout",
                          "address", "branches", "writeback"):
            report = study.registered_score(candidate)
            self.assertEqual(report["meta"]["clients"]["plus"], study.CAPTURES[candidate][0])
            self.assertEqual(report["launches"], 160)
            for batch in report["passes"]:
                arm = batch["plus"]
                self.assertEqual(arm["all"]["order"]["correct"], 100)
                self.assertEqual(arm["all"]["order"]["unresolved"], 14)
                for name, time, ratio in (("durante_milan", 1.132, 1.037), ("durante_peer", 1.604, 1.059)):
                    self.assertAlmostEqual(arm["all"]["absolute"][name]["p95"], time, delta=0.001)
                    self.assertAlmostEqual(arm["all"]["speed"][name]["p95"], ratio, delta=0.001)
                paths = arm["by_problem"]["paths"]
                self.assertEqual(paths["cases"], 7)
                self.assertEqual(paths["absolute"]["outside_native_range"]["median"], 1.0)
            for other in study.CAPTURES:
                if other != candidate:
                    with self.assertRaisesRegex(ValueError, "different capture"):
                        study.score(study.revision.read(study.CAPTURES[other][1]), candidate)
        with self.assertRaisesRegex(ValueError, "unknown long comparison"):
            study.registered_score("other")

    def test_reject_unregistered_clocks_or_modified_archive(self):
        data = study.revision.read(study.ARCHIVE)
        for change in (dict(cpu=True), dict(registration="other"), dict(clients={}), dict(driver="other"),
                       dict(model="other"), dict(max_capture=1)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "different capture"):
                study.score(dict(data, meta=data["meta"] | change))
        # Even a structurally valid change to wall time invalidates the registration.
        data["rows"][-1]["reading"]["wall_ns"] += 1
        with patch.object(study.revision, "read", return_value=data), self.assertRaisesRegex(ValueError, "long"):
            study.registered_score()

    def test_reject_truncation_reordering_reuse_and_changed_estimates(self):
        data = study.revision.read(study.ARCHIVE)
        rows = data["rows"]
        a, b = rows[:2]
        for changed in (rows[:-1], [*rows, b], [b, a, *rows[2:]], [a, dict(a, client=b["client"]), *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=changed))
        for change in (dict(step=False), dict(index=0.0), dict(client="plus"), dict(estimate_ns=a["estimate_ns"] + 1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.score(dict(data, rows=[a | change, *rows[1:]]))

    def test_readings_require_v15_integer_v2_and_aligned_cpu_time(self):
        data = study.revision.read(study.ARCHIVE)
        first = data["rows"][0]
        row = first["reading"]
        activity = row["activity"]
        for change in (dict(case="other"), dict(arm="v14"), dict(cpu_ns=0), dict(cpu_ns=row["cpu_ns"] + 1),
                       dict(wall_ns=True), dict(activity=None), dict(activity=dict(activity, version=2.0)),
                       dict(activity=dict(activity, version=1)), dict(unregistered=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.score(dict(data, rows=[dict(first, reading=row | change), *data["rows"][1:]]))


class Preparation(TestCase):
    def test_validate_generator_before_loading_it(self):
        with patch.object(study, "git", return_value=b'raise AssertionError("unregistered generator")'), \
                self.assertRaisesRegex(ValueError, "digest mismatch"):
            list(study.workloads([]))

    def test_check_each_input_even_when_the_executable_is_shared(self):
        sha = study.benchmark.sha
        specs = [dict(binary_sha256=sha(b"elf"), input_sha256=sha(raw)) for raw in (b"a", b"b")]
        with TemporaryDirectory() as tmp:
            source = Path(tmp)
            binary = source / sha(b"elf")
            binary.write_bytes(b"elf")
            binary.chmod(0o700)
            for raw in (b"a", b"b"):
                (source / sha(raw)).write_bytes(raw)
            self.assertEqual(study.checked_cases(source, specs), {sha(b"elf"): binary})
            (source / sha(b"b")).write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "standard input"):
                study.checked_cases(source, specs)
            binary.write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "executable"):
                study.checked_cases(source, specs)
