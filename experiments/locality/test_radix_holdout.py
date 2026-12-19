"""Verify Aonohako radix registrations and deadline accounting offline."""
from unittest import TestCase

from experiments.locality import radix_holdout as study, revision, transfer
from experiments.locality.contest import AC, TLE, WA


class Registration(TestCase):
    def test_frozen_measurements(self):
        self.assertEqual(study.model.fingerprint(revision.read(study.ARCHIVE)),
                         "2cc0b65ea73d53981d1d4f0f021c3d51d2bf53caae0666a7512d7d80731a7efb")

    def test_same_input_two_new_binaries_and_separate_output_roles(self):
        rows = revision.read(study.ARCHIVE)["reference"]
        transfer.check_reference(study, rows)
        prior = study.order_holdout.prior_pairs()
        self.assertEqual([r["solver"] for r in rows], ["radix", "radix-ties"])
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 2)
        self.assertEqual(len({(r["input_sha256"], r["source_sha256"]) for r in rows}), 1)
        self.assertIn(rows[0]["input_sha256"], {s for _, s in prior})
        self.assertTrue({r["binary_sha256"] for r in rows}.isdisjoint(b for b, _ in prior))
        requests = set()
        for row, status in zip(rows, (AC, WA), strict=True):
            self.assertEqual(row["output"] == row["oracle"], status == AC)
            for field, sha in (("stdin", "input"), ("output", "expected"), ("oracle", "oracle")):
                self.assertEqual(study.digest(row[field].encode()), row[sha + "_sha256"])
            self.assertEqual(row["ample"]["limit_ms"], 30000)
            self.assertNotIn("trials", row["ample"])
            self.assertEqual([len(row[k]) for k in ("gce_samples_ns", "peer_samples_ns")], [3, 3])
            cell, = row["limits"]
            self.assertEqual(cell["limit_ms"], 203)
            self.assertEqual([(t["boot"], t["rep"], t["status"], t["stdout_sha256"]) for t in cell["trials"]],
                             [(b, i, status, row["expected_sha256"]) for b in ("primary", "repeat") for i in range(3)])
            requests.update((cell["request_sha256"], row["ample"]["request_sha256"]))
        self.assertEqual(len(requests), 4)
        with self.assertRaisesRegex(ValueError, "different radix holdout"):
            next(study.inputs([rows[0], dict(rows[1], oracle=rows[1]["output"])], None))


class Comparisons(TestCase):
    def test_repeat_time_and_split_deadline_votes(self):
        # The two estimates match primary timing to one ns. Only the
        # first is within 30% on the other boot. Its deadline is unanimous.
        rows = []
        for solver, output, second, votes in (("radix", b"2", 160, (AC, AC)),
                                               ("radix-ties", b"3", 60, (WA, TLE))):
            cell = study.deadline.cell(solver, "contest", 203, "contest")
            cell["trials"] = [dict(boot=boot, rep=i, status=status)
                              for boot, status in zip(("primary", "repeat"), votes, strict=True) for i in range(3)]
            rows.append(dict(expected_sha256=study.digest(output), oracle_sha256=study.digest(b"2"),
                             gce_samples_ns=[203_000_000] * 3, peer_samples_ns=[second * 1_000_000] * 3,
                             limits=[cell]))
        result = study.comparisons(rows, [203_000_000, 203_000_001])
        self.assertEqual((result["repeat"]["n"], result["repeat"]["within_30pct"]), (2, 1))
        self.assertEqual(result["repeat"]["at_least_100ms"], dict(n=1, within_30pct=1))
        self.assertEqual((result["cells"], result["split_cells"]), (2, 1))
        self.assertEqual((result["unanimous"]["n"], result["unanimous"]["correct"]), (1, 1))
        votes = result["trials"]
        self.assertEqual((votes["n"], votes["correct"], votes["false_timeouts"]), (12, 9, 3))
        self.assertEqual(votes["actual_to_predicted"][WA][TLE], 3)
        # Swap just the predictions to check both completed output roles
        # and the strict one-nanosecond deadline boundary.
        votes = study.comparisons(rows, [203_000_001, 203_000_000])["trials"]
        self.assertEqual((votes["correct"], votes["false_timeouts"], votes["missed_timeouts"]), (3, 6, 3))
        self.assertEqual(votes["actual_to_predicted"][TLE][WA], 3)


class NativeTrials(TestCase):
    def collect(self, change=None, missing=False):
        row = dict(solver="ties", oracle="2\n", output="3\n",
                   oracle_sha256=study.digest(b"2\n"), expected_sha256=study.digest(b"3\n"),
                   ample=study.deadline.cell("ties", "ample", 30000, "ample"),
                   limits=[study.deadline.cell("ties", "contest", 203, "contest")])
        boots = []
        for i, boot in enumerate(("primary", "repeat")):
            records = []
            for ms, mode, request in ((30000, "off-limit", "ample"), (203, "correct", "contest")):
                for rep in range(3):
                    ns = (80 if ms == 30000 else 100) * 1_000_000 + i * 10_000 + rep * 1000
                    account = dict(selected_source="wait_rusage", process_clock_peak_ns=ns - 1000,
                                   wait_target_ns=ns, wait_user_ns=ns, wait_system_ns=1000, rusage_baseline_ns=1000)
                    response = dict(cpu_accounting=account, cpu_time_ns=ns, cpu_time_ms=(ns + 999999) // 1000000,
                                    exit_code=0, status=WA, verdict_source="stdout")
                    trial = dict(index=len(records), rep=rep, request_sha256=request, result=response,
                                 stdout="3\n", cell=["inversions", "ties", ms, mode])
                    records.append((trial, "sha"))
            boots.append((boot, records))
        if change:
            boots[1][1][0][0].update(change)
        if missing:
            boots[1][1].pop()
        study.attach([row], dict(case="inversions"), boots)
        return row

    def test_ample_cpu_is_separate_from_limited_votes(self):
        row = self.collect()
        self.assertEqual(row["gce_samples_ns"], [80000000, 80001000, 80002000])
        self.assertEqual(row["peer_samples_ns"], [80010000, 80011000, 80012000])
        for estimate, predicted in ((203000000, WA), (203000001, TLE)):
            cell, = study.deadline.decisions([row], [estimate])
            self.assertEqual((cell["predicted"], cell["native"]), (predicted, {WA: 6}))

    def test_reject_wrong_limit_request_stdout_or_repetition(self):
        for change in (dict(cell=["inversions", "ties", 203, "off-limit"]),
                       dict(request_sha256="contest"), dict(stdout="2\n"), dict(rep=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.collect(change)
        with self.assertRaises(ValueError):
            self.collect(missing=True)
