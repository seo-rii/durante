"""Replay real one-shot worker replies. These tests never start the server."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from experiments.locality import contest, default_model as model, revision, worker_inputs, worker_replay as replay


class OrdinaryWorker(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capture = revision.read(replay.ARCHIVE)
        cls.rows = cls.capture["rows"]
        direct, seeds = replay.fixed()
        cls.specs = direct + seeds
        cls.frozen = model.read_model()

    def test_registration_and_outcomes(self):
        captures = (self.capture, *map(revision.read, replay.REPEATS))
        self.assertEqual([model.fingerprint(data) for data in captures],
                         ["e2190cfe480a00bcbbec356eb65580dad416f41797b424b6f4dc60ffb0b653bf",
                          "a11e14286fa0dc261046ff6abb384c748667a9d1793b2d3ba6bc290cacd575c1",
                          "8e20e9a61e362835b9a3d4bd8f4b212ddbb0343e543d35f82b37d0c7ff1b751e"])
        score = replay.score(*captures)
        self.assertEqual(score["by_language"], {"CPP20": 331, "RUST2024": 60})
        self.assertEqual(score["by_status"], {contest.AC: 369, contest.WA: 22})
        limits = score["deadlines"]
        self.assertEqual((limits["n"], limits["runs"]), (231, 2))
        self.assertEqual((limits["same_estimate"], limits["max_pct"]), (0, 4.62079))
        workers = limits["worker_repeats"]
        self.assertEqual((workers["n"], workers["runs"]), (231, 3))
        self.assertEqual((workers["same_estimate"], workers["max_pct"]), (47, 7.73343))
        cpu = limits["distinct_cpu_limits"]
        self.assertEqual((cpu["n"], cpu["flips"]), (528, 0))
        self.assertEqual([(r["false_pass"], r["false_timeout"]) for r in cpu["per_run"]], [(0, 0), (0, 0)])
        repeated = limits["worker_repeats"]["distinct_cpu_limits"]
        self.assertEqual(repeated["flips"], 0)
        self.assertEqual(repeated["per_run"], [cpu["per_run"][1]] * 3)
        changed, = limits["changed_requests"]
        # Only the split vote changes between the direct and worker runs.
        self.assertEqual(changed, dict(cell="gce-v13-paths-margin/24223/ordered_set/31", limit_ms=31,
                                       direct_ns=30_460_815, worker_ns=31_405_797,
                                       native={contest.TLE: 2, contest.AC: 4}))
        self.assertEqual(limits["crossings"], [])
        self.assertEqual(workers["crossings"], [])
        profile = limits["worker_limits"]
        for key, value in cpu["per_run"][1].items():
            self.assertEqual(profile[key], value)
            for table in ("distance_to_limit_pct", "by_development_band"):
                self.assertEqual(sum(group[key] for group in profile[table].values()), value)
        self.assertEqual([(key, group["n"], group["false_pass"], group["false_timeout"])
                          for key, group in profile["distance_to_limit_pct"].items()],
                         [("5", 7, 0, 0), ("10", 29, 0, 0), ("20", 51, 0, 0),
                          ("30", 73, 0, 0), ("over_30", 368, 0, 0)])
        self.assertEqual(profile["scale_bounds"], dict(min_errors=0, min_false_timeouts_without_misses=0,
                                                       min_misses_without_false_timeouts=0))
        self.assertEqual(len(profile["mistakes"]), profile["false_pass"] + profile["false_timeout"])
        self.assertEqual(profile["mistakes"], [])
        votes = limits["worker_verdicts"]
        self.assertEqual((votes["cells"], votes["split_cells"], votes["unanimous"]["correct"]), (566, 12, 554))
        self.assertEqual((votes["trials"]["n"], votes["trials"]["correct"]), (3396, 3356))
        times = score["seeded"]["worker"]
        self.assertEqual((times["n"], times["within_20pct"], times["within_30pct"]), (160, 157, 160))
        self.assertEqual([r["scores"]["within_30pct"] for r in score["seeded"]["repeats"]], [160, 160])
        self.assertEqual([r["hypothetical_10pct_limits"]["both_correct"] for r in score["seeded"]["repeats"]],
                         [147, 147])

    def test_real_responses_through_jsonl_without_numpy(self):
        # Charge each distinct pair once. Annotating a real limit does
        # not give the estimator access to the historical verdicts.
        bodies = [dict(row["result"], limit_ms=spec["limits"][0]["limit_ms"] if "limits" in spec else 10)
                  for spec, row in zip(self.specs, self.rows, strict=True)]
        stream = "".join(json.dumps(body) + "\n" for body in bodies)
        command = [sys.executable, "-S", "-B", model.__file__, "--report", "-", "--jsonl"]
        run = subprocess.run(command, input=stream, text=True, capture_output=True, check=True)
        for response, expected, line in zip(bodies, self.specs, run.stdout.splitlines(), strict=True):
            result = json.loads(line)
            plain = model.predict(response["work_measurement"], self.frozen)
            self.assertEqual(result["model_sha256"], model.FROZEN_SHA256)
            self.assertEqual(result["reference_cpu_platform"], "GCE AMD Milan")
            self.assertEqual(result["estimated_cpu_ns"], plain["estimated_cpu_ns"], expected["case"])
            over = plain["estimated_cpu_ns"] > response["limit_ms"] * 1_000_000
            self.assertEqual(result["simulated_verdict"], contest.TLE if over else response["status"])
            projection = result["worker_projection"]
            ns = plain["worker_projection"]["estimated_cpu_ns"]
            self.assertEqual(projection["estimated_cpu_ns"], ns)
            worker_over = ns > response["limit_ms"] * 1_000_000
            self.assertEqual(projection["simulated_verdict"], contest.TLE if worker_over else response["status"])
            self.assertIs(result["trusted_verdict_eligible"], False)

    def test_changed_setup_requests_and_order(self):
        meta = self.capture["meta"]
        for change in (dict(aslr_disabled=True), dict(cpu=False), dict(sha256={"server": "4" * 64})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay.check_header(dict(self.capture, meta=dict(meta, **change)))
        for rows in (self.rows[1:], self.rows[::-1], self.rows[1:] + self.rows[1:2]):
            with self.assertRaises(ValueError):
                replay.check_header(dict(self.capture, rows=rows))
        with TemporaryDirectory() as directory:
            packets = Path(directory) / "requests.gz"
            packets.write_bytes(gzip.compress(b"{}\n" * 391))
            with self.assertRaises(ValueError):
                worker_inputs.check_requests(packets)

    def test_direct_seed_comparison_requires_the_same_client_and_layout(self):
        path = replay.corpus_transfer.ARCHIVE
        read = revision.read
        data = read(path)
        for key, value in (("source", "0" * 40), ("aslr_disabled", False), ("clock", False)):
            wrong = dict(data, meta={**data["meta"], key: value})
            with self.subTest(key=key), mock.patch.object(
                    revision, "read", side_effect=lambda p: wrong if p == path else read(p)):
                with self.assertRaisesRegex(ValueError, "different transfer capture"):
                    replay.fixed()

    def test_exact_copies_do_not_count_as_runs(self):
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            replay.score(self.capture, deepcopy(self.capture))

    def test_one_reused_reply_in_a_different_run_is_rejected(self):
        repeat = revision.read(replay.REPEATS[0])
        for index in (0, 230, 231, 390):
            with self.subTest(index=index), mock.patch.dict(
                    repeat["rows"][index], self.rows[index]), self.assertRaisesRegex(ValueError, "reused worker receipt"):
                replay.checked_runs(self.specs, (self.capture, repeat), self.frozen)

    def test_receipts_and_output_are_required(self):
        def changed_counter(row):
            row["result"]["work_measurement"].pop("rep_locality")

        def other_client(row):
            row["result"]["work_measurement"]["installation"]["client_sha256"] = model.HOST_CLIENT

        for change in (lambda row: row.update(sse_sha256="bad"),
                       lambda row: row.update(stdout_sha256="0" * 64),
                       lambda row: row["result"].update(stdout_truncated=True),
                       lambda row: row["result"].update(status=contest.TLE),
                       lambda row: row["result"].update(cpu_time_ms=0),
                       lambda row: row["result"].update(work_measurement_execution={}),
                       changed_counter, other_client):
            with self.subTest(change=change), self.assertRaises(ValueError):
                row = deepcopy(self.rows[0])
                change(row)
                replay.checked_work(self.specs[0], row, self.frozen)
        for status in (contest.AC, contest.WA):
            i = next(i for i, row in enumerate(self.rows) if row["result"]["status"] != status)
            changed = dict(self.rows[i], result=dict(self.rows[i]["result"], status=status))
            with self.assertRaises(ValueError):
                replay.checked_work(self.specs[i], changed, self.frozen)
        with self.assertRaises(ValueError):
            replay.checked_work(dict(self.specs[0], language="RUST2024"), self.rows[0], self.frozen)
