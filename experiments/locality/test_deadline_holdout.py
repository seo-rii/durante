"""Offline checks for uninstrumented CPU deadlines. No guest execution."""
from collections import Counter
import gzip
import json
from unittest import TestCase, mock

from experiments.locality import deadline_holdout as study
from experiments.locality.contest import AC, WA, TLE


def response(ns, status=AC, reason="stdout", peak=1_000_000):
    account = dict(selected_source="wait_rusage", process_clock_peak_ns=peak, wait_target_ns=ns,
                   wait_user_ns=ns, wait_system_ns=2000, rusage_baseline_ns=2000)
    result = dict(status=status, verdict_source=reason, cpu_time_ms=(ns + 999_999) // 1_000_000,
                  cpu_time_ns=ns, cpu_accounting=account)
    if status != TLE:
        result["exit_code"] = 0
    return result


class NativeDeadline(TestCase):
    def test_oracle_and_solver_stdout_are_distinct(self):
        row = dict(oracle="7\n", output="6\n")
        at_limit = response(25_000_000, WA)
        self.assertEqual(study.receipt(at_limit, "6\n", row, 25, False)["status"], WA)
        for bad in (dict(status=AC), dict(stdout_truncated=True), dict(exit_code=1),
                    dict(work_measurement_shadow={}), dict(cpu_time_ms=24),
                    dict(cpu_accounting=dict(at_limit["cpu_accounting"], wait_user_ns=1))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                study.receipt({**at_limit, **bad}, "6\n", row, 25, False)
        with self.assertRaises(ValueError):
            study.receipt(at_limit, "7\n", row, 25, False)
        with self.assertRaises(ValueError):
            study.receipt(response(25_001_000, WA), "6\n", row, 25, False)

    def test_poll_and_final_overruns_are_never_ample_completions(self):
        row = dict(oracle="7\n", output="7\n")
        for reason, peak in (("cpu_time_final", 25_000_000), ("cpu_time", 25_001_000)):
            result = response(25_002_000, TLE, reason, peak)
            self.assertEqual(study.receipt(result, "", row, 25, False)["status"], TLE)
            with self.assertRaises(ValueError):
                study.receipt(result, "", row, 25, True)
        for bad in (response(25_000_000, TLE, "cpu_time_final"), response(25_001_000, TLE, "wall_time"),
                    response(25_001_000, TLE, "cpu_time"), response(25_002_000, TLE, "cpu_time_final", 25_001_000)):
            with self.assertRaises(ValueError):
                study.receipt(bad, "", row, 25, False)


class Registration(TestCase):
    def test_one_native_exec_on_a_fresh_pinned_milan_boot(self):
        place = dict(phase="primary", boot_sha256="boot", plan_sha256="plan", affinity=[1], cpuset="1",
                     siblings="1", steal_ticks_before=1, steal_ticks_after=1, trials=1)
        host = dict(guest_exit=0, groups={"clock": 1}, archive_sha256="payload", cpu_platform="AMD Milan",
                    machine_type="n2d-standard-4", threads_per_core=1, boot_sha256="boot")
        docs = {"registration.json": dict(archive_sha256="payload", payload={"plan.json": "plan"},
                                          expected_rows={"clock": 1}),
                "evidence/infrastructure.json": {"primary": host}}
        trial = dict(sequence=0, kind="native", case_id="case", boundary="contest", time_ms=203)

        def load(programs, seen):
            trace = "# trial 0\n" + "".join(f"[001] sched_process_exec: filename=/{p} pid=55\n" for p in programs)
            files = {"platform.json": json.dumps(place).encode(), "trials.jsonl": json.dumps(trial).encode(),
                     "exec-trace.txt": trace.encode()}
            host["files"] = {"clock/" + k: study.digest(v) for k, v in files.items()}

            def read(root, path):
                name = path.rsplit("/", 1)[1]
                return gzip.compress(files[name[:-3]]) if name.endswith(".gz") else files[name]

            with mock.patch.object(study, "read", read):
                return list(study.journal(None, study.INVERSION, docs, "primary", seen))

        boots = set()
        self.assertEqual(load(["server", "Main"], boots)[0][:3], ("case", "contest", 203))
        with self.assertRaisesRegex(ValueError, "host"):
            load(["server", "Main"], boots)
        with self.assertRaisesRegex(ValueError, "native execution"):
            load(["server", "drrun", "Main"], set())

    def test_coin_neighbors_and_ample_are_kept_separate(self):
        name = "coins-large"
        fixture = dict(stdin="1", input_sha256=study.digest(b"1"),
                       expected_stdout="2", stdout_sha256=study.digest(b"2"))
        requests = {json.dumps([name, "bundles", ms, "correct" if ms == 120 else "off-limit"]): str(ms)
                    for ms in (120, 1000, 119, 80)}
        requests[json.dumps(["other", "bundles", 15, "correct"])] = "control"
        docs = {"registration.json": dict(request_sha256=requests, payload={"bin/bundles": "binary"}),
                "protocol.json": dict(sizes=[name], submissions=["bundles"]), "cases.json": {name: fixture}}
        (_, _, limits), = study.coin_cases(study.SIZE, docs)
        self.assertEqual([(c["boundary"], c["limit_ms"]) for c in limits],
                         [("ample", 1000), ("120", 120), ("119", 119), ("80", 80)])
        del requests[json.dumps([name, "bundles", 1000, "off-limit"])]
        with self.assertRaisesRegex(ValueError, "missing ample"):
            next(study.coin_cases(study.SIZE, docs))

    def attach(self, *, drop=False, high=25, changed=False):
        row = dict(binary_sha256="elf", input_sha256="stdin", oracle="7", output="7")
        cells = {label: study.cell("name", label, 30000 if label == "ample" else None, "request")
                 for label in ("ample", "low", "high")}

        def journal(sources, panel, docs, boot, seen):
            t = 20_001_000 if boot == "primary" else 21_000_000
            for label, ms, count in (("ample", 30000, 5), ("low", 16, 3), ("high", high, 3)):
                for i in range(count):
                    if drop and boot == "repeat" and label == "high" and i == 2:
                        continue
                    result = response(t, TLE, "cpu_time_final") if label == "low" else response(t)
                    trial = dict(binary_sha256="elf", stdin_sha256="stdin", request_sha256="x" if changed else "request",
                                 rep=i + 1, receipt=result, stdout="" if label == "low" else "7")
                    yield "name", label, ms, trial, i, "digest"

        with mock.patch.object(study, "journal", journal):
            study.attach(None, study.NEW, {}, {"name": (row, cells)}, set())
        return row, cells

    def test_only_primary_ample_runs_set_the_prospective_limits(self):
        row, cells = self.attach()
        self.assertEqual(row["gce_samples_ns"], [20_001_000] * 5)
        self.assertEqual(row["peer_samples_ns"], [21_000_000] * 5)
        self.assertEqual(len(cells["low"]["trials"]), 6)
        for changes in (dict(drop=True), dict(high=24), dict(changed=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.attach(**changes)

    def test_changed_sources_and_duplicates_fail_before_build(self):
        with mock.patch.object(study, "read", return_value=b"{}"), self.assertRaises(ValueError):
            study.references("unused")
        with mock.patch.object(study.subprocess, "run") as build, self.assertRaises(ValueError):
            next(study.inputs([], None))
        build.assert_not_called()
        row = dict(binary_sha256="new", input_sha256="input", limits=[dict(limit_ms=15)], ample=dict(limit_ms=1000))
        prior = study.revision.read(study.contest.ARCHIVE)["rows"][0]
        for rows in ([row, row], [dict(row, ample=dict(limit_ms=15))],
                     [dict(row, binary_sha256=prior["binary_sha256"], input_sha256=prior["input_sha256"])]):
            with self.assertRaisesRegex(ValueError, "repeated solver"):
                study.disjoint(rows)


class Comparisons(TestCase):
    def test_one_prediction_per_pair_across_deadlines_and_both_boots(self):
        def cell(ms, *votes):
            return dict(cell=str(ms), limit_ms=ms, trials=[dict(status=v) for v in votes for _ in range(3)])

        row = dict(expected_sha256="wrong", oracle_sha256="oracle",
                   limits=[cell(9, WA, WA), cell(10, TLE, TLE), cell(11, WA, TLE), cell(12, WA, WA)])
        decisions = study.decisions([row], [10_000_000])
        self.assertEqual(decisions[2], dict(cell="11", limit_ms=11, predicted_ns=10_000_000,
                                            native=Counter({WA: 3, TLE: 3}), predicted=WA))
        self.assertIsInstance(decisions[2]["native"], Counter)
        result = study.comparisons([row], [10_000_000])
        self.assertEqual(result["split_cells"], 1)
        self.assertEqual(result["trials"]["n"], 24)
        distinct = result["unanimous"]
        self.assertEqual((distinct["n"], distinct["correct"]), (3, 1))
        self.assertEqual((distinct["missed_timeouts"], distinct["false_timeouts"]), (1, 1))
        self.assertEqual(distinct["actual_to_predicted"][TLE][WA], 1)
