"""An input shared by two solvers remains one pair across both acquisition orders."""
from contextlib import redirect_stdout
import io
from unittest import TestCase, mock

from experiments.locality import languages_replay as study, long_worker as worker


class Languages(TestCase):
    def test_balanced_positions_and_verified_modes(self):
        calls = []

        def execute(body):
            calls.append(study.model.decode_report(body))
            return worker.digest(body), {"stdout": "ok"}

        lines = [worker.canonical(dict(index=i, work_measurement=True)) + b"\n" for i in range(4)]
        for reverse in (False, True):
            schedule = list(worker.language_order(reverse))
            self.assertEqual(len(schedule), 12)
            for which in (0, 1):
                for metered in (False, True):
                    positions = [i for i, p in enumerate(schedule) if p == (which, metered)]
                    self.assertEqual(len(positions), 2 if metered else 4)
                    self.assertEqual(2 * sum(positions), 11 * len(positions))
            calls.clear()
            stream = io.StringIO()
            with mock.patch.object(worker, "execute", side_effect=execute), redirect_stdout(stream):
                worker.replay_languages(lines, reverse)
            rows = [study.model.decode_report(line) for line in stream.getvalue().encode().splitlines()]
            self.assertEqual([(r["index"], r["metered"]) for r in rows],
                             [(i + j, m) for i in (0, 2) for j, m in schedule])
            self.assertEqual(rows[0]["index"], int(reverse))
            for call, row in zip(calls, rows, strict=True):
                expected = {"index": row["index"]}
                if row["metered"]:
                    expected["work_measurement"] = True
                self.assertEqual(call, expected)
                self.assertEqual(row["receipt"]["request_sha256"], worker.digest(worker.canonical(expected)))
                self.assertEqual(row["receipt"]["stdout_sha256"], worker.digest(b"ok"))
                self.assertNotIn("stdout", row["receipt"]["result"])
            with self.assertRaises(ValueError):
                worker.replay_languages(lines[:1], reverse)

    def test_pack_checks_requested_order_before_writing(self):
        with mock.patch.object(study.Path, "exists", return_value=False), \
             mock.patch.object(study.Path, "read_bytes", return_value=b"{}\n"), \
             mock.patch.object(study, "verify_packets", return_value=[]), \
             mock.patch.object(study, "calibration", return_value=()), \
             mock.patch.object(study, "score", return_value=(None, dict(reverse=False))), \
             mock.patch.object(study.revision, "write") as write, redirect_stdout(io.StringIO()):
            args = ["languages", "--pack", "receipts", "--requests", "pairs", "--archive", "out", "--order"]
            with mock.patch("sys.argv", [*args, "reverse"]), self.assertRaisesRegex(ValueError, "order"):
                study.main()
            write.assert_not_called()
            with mock.patch("sys.argv", [*args, "forward"]):
                study.main()
            write.assert_called_once()

    def test_ratio_uses_first_estimate_and_fixed_direction(self):
        # Deliberately start with Rust. A later observation would reverse the order.
        specs = [dict(source_case="z", language=lang) for lang in reversed(study.LANGUAGES)]
        rows = [dict(case="rust", estimates=[20, 4], references=[21, 22, 21, 23]),
                dict(case="cpp", estimates=[10, 40], references=[10, 12, 10, 11])]
        result = study.contrasts(specs, rows, "estimates")
        detail, = result["details"]
        self.assertEqual((detail["first"], detail["second"], detail["predicted"]), ("cpp", "rust", 2))
        self.assertEqual((result["correct_stable"], result["within_factor_1_3"]), (1, 1))

    def test_even_a_separate_factor_per_input_cannot_close_the_gap(self):
        # [0.8, 1.2] and [1.2, 1.8] touch at the endpoint. The
        # 1.51 ratio misses even with the best separate factor.
        rows = [dict(references=[ns], estimates=[100, ns]) for ns in (100, 150, 100, 151)]
        bounds = study.scale_bounds(rows)
        self.assertEqual(bounds["20"], dict(max_solvers_one_scale=3, max_pairs_input_scale=1))
        self.assertEqual(bounds["10"]["max_pairs_input_scale"], 0)
        self.assertEqual(bounds["30"]["max_solvers_one_scale"], 4)

    def test_both_schedules_use_all_78_pairs(self):
        study_result = study.registered_scores()
        self.assertEqual(study_result["authority"], "diagnostic_only")
        self.assertEqual(study_result["model_sha256"], study.model.FROZEN_SHA256)
        common = study_result["common_order"]
        for label, n, stable, correct, ratios in (
                ("ordinary", 78, 65, 65, 53), ("work", 78, 65, 44, 44),
                ("coins", 23, 21, 21, 1), ("lcs", 23, 21, 21, 20),
                ("money", 16, 12, 12, 16), ("rice", 16, 11, 11, 16)):
            self.assertEqual(common[label], dict(n=n, stable=stable, correct_stable=correct,
                                                 within_factor_1_3=ratios))
        runs = study_result["runs"]
        self.assertEqual(set(runs), {"CPU 1", "CPU 3"})
        for name, correct, crossed, local in (("CPU 1", 40, 32, 117), ("CPU 3", 36, 27, 121)):
            run = runs[name]
            self.assertEqual(run["launches"], 936)
            self.assertEqual((run["milan_original"]["n"], run["milan_original"]["within_30pct"]), (78, 76))
            self.assertEqual(run["local_by_pair"]["original"]["within_30pct"], correct)
            self.assertEqual(run["local_by_pair"]["recombined"]["within_30pct"], crossed)
            self.assertEqual(run["local"]["within_30pct"], correct + crossed)
            self.assertEqual(run["scale_bounds"]["20"]["max_solvers_one_scale"], local)
            counts = run["clock_transfer"]["coins"]
            self.assertEqual((counts["CPP20"]["n"], counts["RUST2024"]["n"]), (15, 8))
            self.assertLess(counts["CPP20"]["median_local_over_milan"], 1.1)
            self.assertGreater(counts["RUST2024"]["median_local_over_milan"], 1.7)
        self.assertEqual(study_result["repeatability"]["inputs"], 156)

    def test_reject_changed_registration_response_or_slot(self):
        data = study.revision.read(study.CAPTURES[0][0])
        prices, source = study.calibration()
        answers = data["answers"]
        specs = study.registration(source, answers)
        self.assertEqual(len(specs), 156)
        self.assertEqual(sum(s["original"] for s in specs), 78)
        for first, second in zip(specs[::2], specs[1::2], strict=True):
            self.assertNotEqual(first["original"], second["original"])
            self.assertNotEqual(first["language"], second["language"])
            self.assertNotEqual(first["binary_sha256"], second["binary_sha256"])
            for key in ("source_case", "input_sha256", "expected_sha256"):
                self.assertEqual(first[key], second[key])
        with self.assertRaises(ValueError):
            study.registration(source, ["0" * 64, *answers[1:]])
        rows = data["rows"]
        first = rows[0]
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=rows[:-1]), prices, source, set())
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=[rows[1], first, *rows[2:]]), prices, source, set())
        for changes in (dict(index=False), dict(metered=0), dict(elapsed_ns=0),
                        dict(receipt=dict(first["receipt"], stdout_sha256="0" * 64))):
            with self.subTest(changes=changes.keys()), self.assertRaises(ValueError):
                study.score(dict(data, rows=[dict(first, **changes), *rows[1:]]), prices, source, set())
        with self.assertRaisesRegex(ValueError, "reused crossover response"):
            study.score(data, prices, source, {first["receipt"]["sse_sha256"]})
