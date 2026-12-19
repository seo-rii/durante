"""Check paired native receipts and integer limit matching without running guests."""
from collections import Counter
import json
from unittest import TestCase, mock

from experiments.locality import envelope_holdout as study, transfer
from experiments.locality.contest import AC, TLE
from experiments.locality.test_deadline_holdout import response


class Registration(TestCase):
    def test_disjoint_implementations_and_exact_limits(self):
        rows = study.revision.read(study.ARCHIVE)["reference"]
        transfer.check_reference(study, rows)
        self.assertEqual(Counter(r["panel"] for r in rows),
                         {study.MEMORY: 8, study.ENVELOPE: 16, study.EDIT: 4, study.COINS: 6, study.MIDPOINTS: 2})
        prior = study.prior_pairs()
        pairs = {(r["binary_sha256"], r["input_sha256"]) for r in rows}
        self.assertEqual((len(prior), len(pairs)), (1774, 36))
        self.assertTrue(prior.isdisjoint(pairs))
        self.assertEqual(len({b for b, _ in pairs}), 11)
        self.assertEqual(len({b for b, _ in pairs} - {b for b, _ in prior}), 4)
        self.assertEqual(len({k for _, k in pairs} - {k for _, k in prior}), 11)
        self.assertFalse(any(r["problem"] == "base17-coins" for r in rows))

        requests, trials = set(), set()
        counts, votes, unanimous = Counter(), Counter(), Counter()
        splits, changed_factor = [], []
        for r in rows:
            self.assertEqual(study.digest(r["stdin"].encode()), r["input_sha256"])
            self.assertEqual(study.digest(r["output"].encode()), r["expected_sha256"])
            self.assertEqual((r["oracle"], r["oracle_sha256"]), (r["output"], r["expected_sha256"]))
            self.assertEqual(r["ample"]["limit_ms"], 3000)
            requests.add(r["ample"]["request_sha256"])
            self.assertEqual(len(r["gce_samples_ns"]), 3)
            self.assertEqual(len(r["peer_samples_ns"]), 3)
            limits = [c["limit_ms"] for c in r["limits"]]
            self.assertEqual(limits, sorted(set(limits)))
            self.assertLess(max(limits), 3000)
            for c in r["limits"]:
                counts[r["panel"]] += 1
                requests.add(c["request_sha256"])
                trials.update(t["trial_sha256"] for t in c["trials"])
                self.assertEqual([(t["boot"], t["rep"]) for t in c["trials"]],
                                 [(boot, rep) for boot in ("primary", "repeat") for rep in range(3)])
                for t in c["trials"]:
                    self.assertEqual(t["status"] == TLE, t["cpu_ns"] > c["limit_ms"] * 1_000_000)
                outcomes = Counter(t["status"] for t in c["trials"])
                votes.update(outcomes)
                if len({t["factor"] for t in c["trials"]}) > 1:
                    changed_factor.append(r["panel"])
                if len(outcomes) == 1:
                    unanimous[next(iter(outcomes))] += 1
                else:
                    splits.append((r["problem"], c["limit_ms"], outcomes))
        self.assertEqual(counts, {study.MEMORY: 36, study.ENVELOPE: 56, study.EDIT: 16,
                                  study.COINS: 10, study.MIDPOINTS: 7})
        self.assertEqual((len(requests), len(trials)), (161, 750))
        self.assertEqual(changed_factor, [study.MIDPOINTS] * 2)
        self.assertEqual(splits, [("base11-coins", 37, {AC: 2, TLE: 4})])
        self.assertEqual(unanimous, {AC: 54, TLE: 70})
        self.assertEqual(votes, {AC: 326, TLE: 424})

    def test_registration_is_checked_before_capture(self):
        with (mock.patch.object(study.deadline, "read", return_value=b"{}"),
              self.assertRaisesRegex(ValueError, "registration")):
            study.metadata(None, study.MEMORY)
        with (mock.patch.object(study.subprocess, "run") as compile_solver,
              self.assertRaisesRegex(ValueError, "holdout")):
            next(study.inputs([], None))
        compile_solver.assert_not_called()


class Receipts(TestCase):
    @staticmethod
    def sample(boot, *, mismatch=False, altered=False, shadow=False, reorder=False, anchors=False):
        plan = dict(protocol=dict(problems={"p": dict(solvers=["reference", "candidate"])},
                                  sizes=[1], factors=["3/4", "1"]),
                    inputs={"p": {"1": {"expected_stdout": "ok"}}})
        lines, traces = [], []
        for i, slot in enumerate(study.schedule(plan["protocol"], boot)):
            # A median just above 2 ms rounds up to 3 ms at factor 1.
            ms = {"ample": 3000, "3/4": 2, "1": 3}[slot[-1]]
            over = ms == 2
            primary = response(2_000_001, TLE, "cpu_time_final") if over else response(2_000_001)
            primary["work_measurement_shadow"] = dict(authority="diagnostic_only", primary_cpu_time_ms=3,
                                                      primary_status=AC if mismatch else primary["status"],
                                                      shadow_status=AC if over else TLE)
            trial = dict(index=i, cell=slot, limit_ms=ms - int(altered and ms == 3), request_sha256=str(ms),
                         receipt=primary, stdout="" if over else "ok")
            lines.append(json.dumps(trial).encode())
            events = [f"[001] sched_process_exec: filename=/{p} pid={pid}"
                      for pid, names in ((10, ("server", "Main")), (11, ("server", "drrun", "libdynamorio.so")))
                      for p in names]
            traces.append([i, events[2:] + events[:2] if shadow else events])
        if reorder:
            lines.reverse()
        key = "reference" if anchors else "candidate"
        return study.samples(plan, boot, lines, traces, anchors=anchors)["p", 1, key]

    def test_reference_calls_before_and_after_use_only_the_native_ample_times(self):
        for boot in ("primary", "repeat"):
            cells = self.sample(boot, anchors=True)
            self.assertEqual(set(cells), {3000})
            rows = cells[3000]["trials"]
            self.assertEqual([t["index"] for t in rows], [0, 1, 2, 3, 4, 14, 15, 16])
            self.assertEqual([t["rep"] for t in rows], list(range(8)))
            self.assertEqual({t["cpu_ns"] for t in rows}, {2_000_001})
            with self.assertRaises(ValueError):
                self.sample(boot, anchors=True, shadow=True)

    def test_outer_native_receipt_and_derived_ms(self):
        cells = self.sample("primary")
        self.assertEqual({ms: [t["status"] for t in c["trials"]] for ms, c in cells.items()},
                         {2: [TLE] * 3, 3: [AC] * 3, 3000: [AC] * 3})
        for change in ("mismatch", "altered", "shadow", "reorder"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.sample("primary", **{change: True})

    def test_only_equal_requests_across_two_boots(self):
        left, right = self.sample("primary"), self.sample("repeat")
        del right[2]
        ample, limits = study.matched("case", left, right)
        self.assertEqual(ample["limit_ms"], 3000)
        self.assertEqual([c["limit_ms"] for c in limits], [3])
        with self.assertRaisesRegex(ValueError, "paired request"):
            study.matched("case", left, left)
        right[3]["request_sha256"] = "other"
        with self.assertRaisesRegex(ValueError, "paired request"):
            study.matched("case", left, right)
        del right[3]
        with self.assertRaisesRegex(ValueError, "paired deadlines"):
            study.matched("case", left, right)
