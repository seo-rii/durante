"""Offline native deadline checks. These fixtures never run a solver or price a client."""
from io import BytesIO
import json
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import cutoff_holdout as study
from experiments.locality.contest import TLE, WA
from experiments.locality.test_deadline_holdout import response


class Registration(TestCase):
    def test_reject_unpinned_inputs_before_build(self):
        with mock.patch.object(study.deadline, "read", return_value=b"{}"), self.assertRaisesRegex(
                ValueError, "cutoff registration"):
            study.metadata("root")
        with mock.patch.object(study.order_holdout, "build") as build, self.assertRaisesRegex(ValueError, "holdout"):
            next(study.inputs([], None))
        build.assert_not_called()

    def test_independent_input_oracle_and_all_four_limits(self):
        generator = (b"def text(n, seed, alphabet): return alphabet[seed] * n\n"
                     b"def bit_distance(a, b): return max(len(a), len(b))\n"
                     b"raise RuntimeError('only pure functions may run')\n")
        item = dict(stdin="aa\nbbb\n", expected_stdout="3\n", limits_ms=[1, 2, 3, 4])
        plan = dict(protocol=dict(inputs=[[2, 3, 0, 1, "ab"]]), inputs={"2": item})
        with mock.patch.object(study.deadline, "read", return_value=generator), \
                mock.patch.object(study, "GENERATOR", study.digest(generator)), \
                mock.patch.object(study, "LIMITS", {"2": [1, 2, 3, 4]}):
            self.assertEqual(list(study.fixtures(None, plan)), [("2", item)])
            for bad in (dict(stdin="aa\nbba\n"), dict(expected_stdout="4\n"), dict(limits_ms=[1, 2, 3])):
                with self.subTest(bad=bad), mock.patch.dict(item, bad), self.assertRaisesRegex(ValueError, "oracle"):
                    list(study.fixtures(None, plan))

    def test_rebuilt_requests_use_judge_oracle_even_for_wrong_solver(self):
        binary = b"solver"
        row = dict(solver="computed-wrong", problem="edit-live", stdin="x\ny\n", oracle="1\n", output="2\n",
                   binary_sha256=study.digest(binary), source_sha256=study.digest(b"source"),
                   input_sha256=study.digest(b"x\ny\n"), oracle_sha256=study.digest(b"1\n"))
        limits = [study.deadline.cell("case", str(ms), ms, study.margin.request_sha(row, binary, ms))
                  for ms in study.LIMITS["2048"]]
        row["limits"] = limits
        args = SimpleNamespace(sources="root")
        with mock.patch.object(study.deadline, "read", return_value=b"source"), \
                mock.patch.object(study.order_holdout, "build", return_value=binary) as build:
            with mock.patch.object(study, "REFERENCE", study.model.fingerprint([row])):
                self.assertEqual(list(study.inputs([row], args, with_oracle=True)), [(row, binary, b"x\ny\n", b"1\n")])
                self.assertEqual(list(study.inputs([row], args)), [(row, binary, b"x\ny\n")])
            self.assertEqual(build.call_args.args[2], [*study.orders.FLAGS, "-DCOMPUTED_WRONG"])
            limits[-1]["limit_ms"] += 1
            with mock.patch.object(study, "REFERENCE", study.model.fingerprint([row])), \
                    self.assertRaisesRegex(ValueError, "HTTP request"):
                next(study.inputs([row], args))

    def test_registration_order_reverses_per_boot_and_rotates_per_repetition(self):
        plan = dict(protocol=dict(solvers=["x", "y"], repetitions=3), inputs={"s": dict(limits_ms=[4, 8])})
        slots = [["s", solver, ms] for solver in ("x", "y") for ms in (4, 8)]
        for boot, order in (("primary", slots), ("repeat", slots[::-1])):
            self.assertEqual(list(study.schedule(plan, boot)),
                             [[rep, *order[(i + rep) % 4]] for rep in range(3) for i in range(4)])


class NativeJournal(TestCase):
    def load(self, *, change="", boot="primary"):
        host = dict(registration_commit=study.FREEZE, exit=0, archive_sha256="payload", base_archive_sha256="base",
                    boot_sha256="boot", platform=dict(cpu_platform="AMD Milan", machine_type="n2d-standard-4",
                                                      threads_per_core=1))
        reg = dict(archive_sha256="payload", base_archive_sha256="base", payload={"plan.json": "plan"},
                   expected_rows={".": 1})
        plan = dict(protocol=dict(solvers=["x"], repetitions=1), inputs={"s": dict(limits_ms=[4])})
        place = dict(phase=boot, cpus=[1], cpuset="1", siblings="1", boot_sha256="boot", plan_sha256="plan",
                     before="cpu1 0 0 0 0 0 0 0 0", after="cpu1 1 1 1 1 1 1 1 0")
        arms = ["native", "baseline", "adaptive"]
        if boot == "repeat":
            arms.reverse()
        arms.append("adaptive_fallback")
        row = dict(index=0, cell=[0, "s", "x", 4], requests={arm: {"id": arm} for arm in arms},
                   routes=dict(adaptive="fallback", baseline="accepted"))
        traces = []
        for pid, arm in enumerate(arms, 1):
            clock = arm in study.CLOCKS or (arm == "native" and change == "clock")
            names = ["server", "dynamorio/bin64/drrun", "libdynamorio.so"] if clock else ["server", "Main"]
            events = [f"[001] sched_process_exec: filename=/opt/durante/{p} pid={1 if change == 'pid' else pid}"
                      for p in names]
            traces.append([0, arm, events])
        if change == "machine":
            host["platform"]["cpu_platform"] = "other"
        if change == "steal":
            place["after"] = place["after"][:-1] + "1"
        if change == "limit":
            row["cell"][3] += 1
        if change == "route":
            row["routes"]["adaptive"] = "accepted"
        if change == "missing":
            traces.pop()
        if change == "extra":
            traces.append(traces[-1])
        if change == "order":
            traces.reverse()
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for name, records in (("platform.json", [place]), ("trials.jsonl", [row]), ("exec-trace.txt", traces)):
                data = b"\n".join(json.dumps(item).encode() for item in records)
                entry = tarfile.TarInfo("output/" + name)
                entry.size = len(data)
                tar.addfile(entry, BytesIO(data))
        host["raw_sha256"] = study.digest(buf.getvalue())
        seen = {"boot"} if change == "boot" else set()
        with mock.patch.object(study.deadline, "read", return_value=buf.getvalue()):
            return list(study.journal(None, reg, plan, boot, host, seen))

    def test_each_schedule_uses_only_the_independent_execution(self):
        for boot in study.deadline.BOOTS:
            self.assertEqual(self.load(boot=boot), [(0, [0, "s", "x", 4], {"id": "native"})])
            for key in ("machine", "steal", "boot", "limit", "route", "missing", "extra", "order", "pid", "clock"):
                with self.subTest(boot=boot, change=key), self.assertRaises(ValueError):
                    self.load(boot=boot, change=key)

    def test_six_votes_keep_censored_runs_out_of_cpu_targets(self):
        def collect(change=None):
            row = dict(oracle="7\n", output="8\n", limits=[study.deadline.cell("case", "4", 4, None)])
            done = dict(receipt=response(4_000_000, WA), stdout=row["output"], request_sha256="wire")
            stop = dict(receipt=response(4_100_000, TLE, "cpu_time_final"), stdout="", request_sha256="wire")
            if change:
                change(done, stop)
            batch = [(i, [i, "s", "x", 4], record) for i, record in enumerate((done, stop, done))]
            with mock.patch.object(study, "journal", return_value=batch):
                study.attach(None, None, None, dict.fromkeys(study.deadline.BOOTS),
                             {("s", "x", 4): (row, row["limits"][0])})
            return row

        row = collect()
        self.assertTrue({"ample", "gce_samples_ns", "peer_samples_ns"}.isdisjoint(row))
        votes = row["limits"][0]["trials"]
        self.assertEqual([t["status"] for t in votes], [WA, TLE, WA] * 2)
        self.assertEqual([(t["boot"], t["rep"]) for t in votes],
                         [(b, i) for b in study.deadline.BOOTS for i in range(3)])
        for field in ("wait_user_ns", "wait_system_ns", "wait_target_ns", "rusage_baseline_ns", "selected_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                collect(lambda _, stop: stop["receipt"]["cpu_accounting"].update({field: 1}))
        for change in (lambda _, stop: stop.update(request_sha256="retry"),
                       lambda _, stop: stop["receipt"].update(verdict_source="cpu_time"),
                       lambda done, _: done.update(stdout="7\n"),
                       lambda done, _: done["receipt"].update(work_measurement={})):
            with self.assertRaises(ValueError):
                collect(change)
