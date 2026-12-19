"""Verify input identity, raw CPU votes and near-margin splits without scoring guests."""
from collections import Counter
from io import BytesIO
import json
import tarfile
from unittest import TestCase, mock

from experiments.locality import margin_holdout as study
from experiments.locality.contest import AC, TLE, WA


class Registration(TestCase):
    def check_registration(self, rows):
        self.assertEqual(study.model.fingerprint(rows), study.REFERENCE)
        self.assertEqual(Counter(r["panel"] for r in rows), {study.MARGIN: 12, study.SIZE: 12, study.COIN: 8})
        pairs = {(r["binary_sha256"], r["input_sha256"]) for r in rows}
        self.assertEqual((len(pairs), len({b for b, _ in pairs}), len({i for _, i in pairs})), (32, 10, 8))
        previous = study.prior_pairs()
        self.assertEqual(len(previous), 1691)
        self.assertTrue(previous.isdisjoint(pairs))
        votes, unanimous, split = Counter(), Counter(), Counter()
        for row in rows:
            self.assertEqual(row["ample"]["limit_ms"], 1000 if row["panel"] == study.SIZE else 3000)
            self.assertEqual(len(row["gce_samples_ns"]), 3)
            self.assertEqual(len(row["peer_samples_ns"]), 3)
            limits = [c["limit_ms"] for c in row["limits"]]
            self.assertEqual(limits, sorted(set(limits)))
            self.assertNotIn(row["ample"]["limit_ms"], limits)
            for c in row["limits"]:
                self.assertEqual([(t["boot"], t["rep"]) for t in c["trials"]],
                                 [(b, r) for b in ("primary", "repeat") for r in range(3)])
                outcomes = Counter(t["status"] for t in c["trials"])
                votes.update(outcomes)
                if len(outcomes) == 1:
                    unanimous[next(iter(outcomes))] += 1
                else:
                    self.assertEqual(row["panel"], study.MARGIN)
                    split[outcomes[TLE]] += 1
        self.assertEqual(unanimous, {AC: 53, TLE: 46, WA: 3})
        self.assertEqual(split, {1: 1, 2: 4, 3: 2})
        self.assertEqual(votes, {AC: 345, TLE: 291, WA: 18})

    def test_archived_native_votes(self):
        self.check_registration(study.revision.read(study.ARCHIVE)["reference"])

    def test_changed_material_is_rejected_before_build(self):
        with mock.patch.object(study.deadline, "read", return_value=b"{}"), self.assertRaises(ValueError):
            study.metadata(None, study.COIN)
        with mock.patch.object(study.subprocess, "run") as compiler, self.assertRaises(ValueError):
            next(study.inputs([], None))
        compiler.assert_not_called()


class NativeJournal(TestCase):
    def test_reverse_before_rotating_the_second_boot(self):
        plan = dict(inputs={"a": dict(limits_ms=[9, 10, 11])}, protocol=dict(solvers=["s"]))
        self.assertEqual([r[-1] for r in study.schedule(plan, "primary")], [9, 10, 11, 10, 11, 9, 11, 9, 10])
        self.assertEqual([r[-1] for r in study.schedule(plan, "repeat")], [11, 10, 9, 10, 9, 11, 9, 11, 10])

    def journal(self, *, programs=("server", "Main"), omit=False, shifted=False):
        plan = dict(inputs={"a": dict(limits_ms=[25])}, protocol=dict(solvers=["solver"]))
        place = dict(phase="primary", boot_sha256="boot", cpus=[1], cpuset="1", siblings="1",
                     before="cpu1 0 0 0 0 0 0 0 0", after="cpu1 1 0 0 0 0 0 0 0", plan_sha256="plan")
        records, traces = [], []
        for rep in range(3):
            request = dict(receipt=dict(status=AC), stdout="native")
            fallback = dict(receipt=dict(status=TLE), stdout="")
            records.append(dict(index=rep, cell=[rep, "a", "solver", 25],
                                requests=dict(clock=fallback, native=request, fallback=fallback)))
            traces.append([rep, "clock", []])
            if not omit or rep:
                events = [f"[001] sched_process_exec: filename=/{p} pid=8" for p in programs]
                traces.append([rep + int(shifted), "native", events])
            traces.append([rep, "fallback", []])
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for name, entries in (("platform.json", [place]), ("trials.jsonl", records), ("exec-trace.txt", traces)):
                blob = b"\n".join(json.dumps(item).encode() for item in entries)
                info = tarfile.TarInfo("output/" + name)
                info.size = len(blob)
                tar.addfile(info, BytesIO(blob))
        host = dict(raw_sha256=study.digest(buf.getvalue()), boot_sha256="boot", archive_sha256="payload", exit=0,
                    platform=dict(cpu_platform="AMD Milan", machine_type="n2d-standard-4", threads_per_core=1))
        docs = {"plan.json": plan, "evidence/infrastructure.json": {"primary": host},
                "registration.json": dict(archive_sha256="payload", payload={"plan.json": "plan"}, expected_rows={".": 3})}
        with mock.patch.object(study.deadline, "read", return_value=buf.getvalue()):
            return list(study.journal(None, study.MARGIN, docs, "primary", set()))

    def test_only_native_request_and_trace_supply_a_vote(self):
        self.assertEqual([r["stdout"] for _, _, _, r in self.journal()], ["native"] * 3)
        for change in (dict(omit=True), dict(shifted=True), dict(programs=("server", "drrun", "Main"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.journal(**change)
