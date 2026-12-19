"""Check the earlier worker registrations without running or pricing any solver."""
from collections import Counter
from io import BytesIO
import json
import tarfile
from unittest import TestCase, mock

from experiments.locality import worker_holdout as study, transfer
from experiments.locality.contest import AC, TLE, WA


class Registration(TestCase):
    def test_unused_pairs_and_separate_native_votes(self):
        rows = study.revision.read(study.ARCHIVE)["reference"]
        transfer.check_reference(study, rows)
        self.assertEqual(Counter(r["panel"] for r in rows),
                         {study.DC: 12, study.SUCCESSOR: 3, study.EDIT: 10, study.VERDICTS: 6,
                          study.CALLER: 6, study.EARLY: 6})
        prior = study.prior_pairs()
        pairs = {(r["binary_sha256"], r["input_sha256"]) for r in rows}
        self.assertEqual((len(prior), len(pairs)), (1731, 43))
        self.assertTrue(prior.isdisjoint(pairs))
        for i, total, fresh in ((0, 18, 7), (1, 13, 10)):
            ids = {p[i] for p in pairs}
            self.assertEqual((len(ids), len(ids - {p[i] for p in prior})), (total, fresh))

        votes, unanimous, split = Counter(), Counter(), Counter()
        requests = set()
        for row in rows:
            for field in ("stdin", "oracle", "output"):
                key = {"stdin": "input", "oracle": "oracle", "output": "expected"}[field]
                self.assertEqual(study.digest(row[field].encode()), row[key + "_sha256"])
            self.assertEqual(row["oracle"] != row["output"],
                             row["solver"] in ("computed-wrong", "immediate-wrong"))
            self.assertEqual(len(row["gce_samples_ns"]), 3)
            self.assertEqual(len(row["peer_samples_ns"]), 3)
            ample = row["ample"]["limit_ms"]
            limits = [c["limit_ms"] for c in row["limits"]]
            if row["panel"] == study.DC:
                self.assertEqual((limits, ample), ([64], 4000))
            elif row["panel"] == study.SUCCESSOR:
                self.assertEqual((limits, ample), ([96], 1000))
            else:
                self.assertEqual(len(limits), 3)
                self.assertLess(max(limits), ample)
                self.assertLessEqual(2 * max(row["gce_samples_ns"] + row["peer_samples_ns"]), ample * 1_000_000)
            requests.add(row["ample"]["request_sha256"])
            for c in row["limits"]:
                requests.add(c["request_sha256"])
                self.assertEqual([(t["boot"], t["rep"]) for t in c["trials"]],
                                 [(b, r) for b in ("primary", "repeat") for r in range(3)])
                outcomes = Counter(t["status"] for t in c["trials"])
                votes.update(outcomes)
                if len(outcomes) == 1:
                    unanimous[next(iter(outcomes))] += 1
                else:
                    split[outcomes[TLE], outcomes[AC], outcomes[WA]] += 1
        self.assertEqual(len(requests), 142)
        self.assertEqual(votes, {AC: 297, WA: 55, TLE: 242})
        self.assertEqual(unanimous, {AC: 49, WA: 9, TLE: 38})
        self.assertEqual(split, {(5, 0, 1): 1, (5, 1, 0): 1, (4, 2, 0): 1})

    def test_changed_material_is_rejected_before_use(self):
        with mock.patch.object(study.deadline, "read", return_value=b"{}"):
            with self.assertRaisesRegex(ValueError, "worker registration"):
                study.metadata(None, study.DC)
            with self.assertRaises(ValueError):
                next(study.graphs(None, study.DC, {"registration.json": {}}))
        with mock.patch.object(study.subprocess, "run") as compiler, self.assertRaisesRegex(ValueError, "holdout"):
            next(study.inputs([], None))
        compiler.assert_not_called()


class NativeJournal(TestCase):
    def journal(self, graph, *, endpoint="native", sha="body", clock=False, missing=False, duplicate=False):
        panel = study.DC if graph else study.CALLER
        place = dict(phase="primary", boot_sha256="boot", cpuset="1", siblings="1", plan_sha256="plan",
                     before="cpu1 0 0 0 0 0 0 0 0", after="cpu1 1 0 0 0 0 0 0 0")
        place["affinity" if graph else "cpus"] = [1]
        cell = ["sample", "solver", 4000, "full-clock"]
        programs = ["server", "drrun", "Main"] if clock else ["server", "Main"]
        events = [f"[001] sched_process_exec: filename=/{program} pid=8" for program in programs]
        if graph:
            place["controller_sha256"] = "controller"
            row = dict(index=0, cell=cell, arm="native", endpoint=endpoint, rep=1,
                       result=dict(status=AC), stdout="native", request_sha256=sha)
            traces = [[0, events]]
        else:
            native = dict(receipt=dict(status=AC), stdout="native")
            fallback = dict(receipt=dict(status=TLE), stdout="fallback")
            row = dict(index=0, cell=[1, "sample", "solver", 51],
                       requests=dict(native=native, adaptive=fallback, adaptive_fallback=fallback))
            traces = [[0, "adaptive", []], [0, "native", events], [0, "adaptive_fallback", []]]
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for name, entries in (("platform.json", [place]), ("trials.jsonl", [row]),
                                  ("exec-trace.txt", [] if missing else traces)):
                data = b"\n".join(json.dumps(item).encode() for item in entries)
                info = tarfile.TarInfo("output/" + name)
                info.size = len(data)
                tar.addfile(info, BytesIO(data))
        host = dict(raw_sha256=study.digest(buf.getvalue()), boot_sha256="boot", archive_sha256="payload", exit=0,
                    platform=dict(cpu_platform="AMD Milan", machine_type="n2d-standard-4", threads_per_core=1))
        reg = dict(archive_sha256="payload", payload={"plan.json": "plan", "controller": "controller"},
                   expected_rows={".": 1}, request_sha256={json.dumps(cell, separators=(",", ":")): "body"})
        docs = {"registration.json": reg, "evidence/infrastructure.json": {"primary": host}}
        with mock.patch.object(study.deadline, "read", return_value=buf.getvalue()):
            return list(study.journal(None, panel, docs, "primary", {"boot"} if duplicate else set()))

    def test_only_native_endpoint_supplies_ample_and_limited_receipts(self):
        for graph in (True, False):
            (_, _, response, request), = self.journal(graph)
            self.assertEqual((response["status"], request["stdout"]), (AC, "native"))
            for change in (dict(missing=True), dict(duplicate=True), dict(clock=True)):
                with self.subTest(graph=graph, change=change), self.assertRaises(ValueError):
                    self.journal(graph, **change)
        for change in (dict(endpoint="diagnostic"), dict(sha="changed")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "graph request"):
                self.journal(True, **change)
