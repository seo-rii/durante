"""Check registered verdicts and exercise boundary cases with synthetic counters."""
from copy import deepcopy
import json
from unittest import TestCase, mock

from experiments.locality import cutoff_replay as replay, default_model as model, launch_bounds
from experiments.locality.contest import AC, TLE, WA
from experiments.locality.test_deadline_holdout import response
from experiments.locality.test_default_model import forwarded
from experiments.locality.test_working_set import synthetic_run


def references():
    rows = []
    for size, limits in replay.panel.LIMITS.items():
        for index in range(7):
            case = f"{size}/{index}"
            completed = WA if index == 1 else AC
            row = dict(case=case, input_sha256=model.fingerprint(size), binary_sha256=model.fingerprint(index),
                       language="CPP20", expected_sha256=model.fingerprint(completed),
                       oracle_sha256=model.fingerprint(AC), limits=[])
            for ms in limits:
                c = replay.deadline.cell(case, str(ms), ms, model.fingerprint([case, ms]))
                votes = [TLE if ms < limits[1] else completed] * 6
                if size == "2048" and ms == 15:
                    if index == 1:
                        votes[:3] = [TLE] * 3  # Each boot is unanimous but they disagree.
                    if index == 2:
                        votes[-1] = TLE  # A single dissenting vote also splits a limit.
                for i, status in enumerate(votes):
                    c["trials"].append(dict(boot=replay.deadline.BOOTS[i // 3], rep=i % 3, status=status,
                                            native_sha256=model.fingerprint([case, ms, i])))
                row["limits"].append(c)
            rows.append(row)
    return rows


class Registration(TestCase):
    def test_cutoffs_and_ordered_worker_requests_are_pinned_separately(self):
        identity = replay.transfer.identity(replay.panel)
        self.assertEqual(identity["reference_sha256"],
                         "642dffa8b3e5850947510a038d0f2ef0f4977138592471a219b1e5fa5fd1314a")
        self.assertEqual(replay.REQUESTS, "91efe8f86de95c8c8b17d5cca28a419904aa8083200e3602c6999ac3694644ad")
        self.assertEqual(identity["source"], model.NEW_SOURCE)
        self.assertEqual(identity["engine"]["client"], model.NEW_CLIENT)
        self.assertEqual(identity["client_options"], ["-rep_bytes"])


    def test_first_worker_and_repeats_have_distinct_receipts_on_both_grids(self):
        for source, digests in ((replay.panel, (
                "3939aa772e8e0a5b25fbd7504881bdadee84037976c7f106bcd2adc20e1f34d6",
                "25e8abf2724abf391eb893041319d779eb06cd3b348d8f1298f900479b32dedd",
                "b3d8288d913b2033da0d76df05d64179297bd19e54b79e634995ac4c78d72936",
                "c2d221bec70a866a53cd329eb374b5fcedb5305adb24d4dc5fc53fd58a75c1e4")),
                                (replay.recombined_limits, (
                "d907fd3267c84fefbfc01921678684bcde507c1fc91c7f5e14337b4fa2a03590",
                "18bba0cb45fd30f53d14ec936bf1f9f6d33e592d5486cbff49ae8b8e47d58ba1",
                "cad2d884d1138689e5897406c27aa81c3715cc7d004e05d7af8d6af06c68e896",
                "c32983d23dbcd6eded0ebcadbd6904aa1b15d9b46dd60e8ceda593080bc3472a"))):
            for path, expected in zip(replay.archives(source), digests, strict=True):
                self.assertEqual(model.fingerprint(replay.revision.read(path)), expected)
        results = replay.registered_scores()
        for key, n, ac, wa, tle, drift in (("cutoff_worker", 56, 22, 14, 20, 8316),
                                          ("recombined_worker", 40, 10, 0, 30, 3518)):
            result = results[key]
            self.assertEqual(result["authority"], "diagnostic_only")
            for route in ("direct", "worker"):
                verdicts = result[route]["verdicts"]
                self.assertEqual((verdicts["cells"], verdicts["split_cells"]), (n, 0))
                self.assertEqual(verdicts["trials"]["correct"], 6 * n)
                confusion = verdicts["unanimous"]["actual_to_predicted"]
                self.assertEqual(tuple(confusion[v][v] for v in (AC, WA, TLE)), (ac, wa, tle))
                self.assertEqual(result[route]["limits"]["n"], n)
            self.assertEqual(result["direct_to_worker"]["crossings"], [])
            repeats = result["worker_repeats"]
            self.assertEqual((repeats["runs"], repeats["max_ns"]), (3, drift))
            self.assertEqual(repeats["distinct_cpu_limits"]["flips"], 0)

        worker = replay.worker_replay
        initial = worker.score(replay.revision.read(worker.ARCHIVE), *map(replay.revision.read, worker.REPEATS))
        combined = replay.combined_worker(initial["deadlines"], results)
        self.assertEqual((combined["pairs"], combined["requests"], combined["split_requests"]), (255, 662, 12))
        self.assertEqual((combined["split_limits"], combined["flips"]), (12, 0))
        self.assertEqual(combined["by_development_band"], {
            "one_side": dict(n=301, native_timeouts=84, false_pass=0, false_timeout=0),
            "straddles": dict(n=323, native_timeouts=165, false_pass=0, false_timeout=0)})
        self.assertEqual(combined["per_run"], [dict(n=624, native_timeouts=249,
                                                   false_pass=0, false_timeout=0)] * 3)
        matrix = combined["actual_to_predicted"]
        self.assertEqual([matrix[v][v] for v in (AC, WA, TLE)], [340, 61, 249])
        self.assertEqual(sum(sum(r.values()) for r in matrix.values()), 650)

    def test_deadline_sensitivity_uses_all_repeats_and_integer_nanoseconds(self):
        finish = dict(case="first", limit_ms=10, native_timeout=False, estimates_ns=[9_900_000, 10_000_000])
        timeout = dict(case="second", limit_ms=10, native_timeout=True, estimates_ns=[10_000_001, 12_000_000])
        result = replay.deadline_sensitivity([finish, timeout])
        self.assertEqual((result["min_shift_ns"], result["max_shift_ns"]), (0, 0))
        self.assertEqual(result["at_risk_pct"]["0"], dict(finish=0, timeout=0))
        self.assertEqual(result["at_risk_pct"]["1"], dict(finish=1, timeout=1))

        # An additive error of exactly 100 us reaches equality at either
        # endpoint. Only the timeout can be turned into a wrong decision.
        finish["estimates_ns"] = [9_900_000] * 2
        timeout["estimates_ns"] = [10_100_000] * 2
        result = replay.deadline_sensitivity([timeout, finish])
        self.assertEqual((result["min_shift_ns"], result["max_shift_ns"]), (-99_999, 100_000))
        self.assertEqual(result["at_risk_us"]["100"], dict(finish=0, timeout=1))
        self.assertEqual(result["at_risk_pct"]["1"], dict(finish=0, timeout=1))
        self.assertEqual(result["at_risk_pct"]["2"], dict(finish=1, timeout=1))
        self.assertIsNone(replay.deadline_sensitivity([finish])["min_shift_ns"])
        self.assertIsNone(replay.deadline_sensitivity([timeout])["max_shift_ns"])

        # TLE at equality and a finish one ns above the limit are both
        # incorrect. No common shift can match these native votes.
        finish["estimates_ns"][0] = 10_000_001
        timeout["estimates_ns"][1] = 10_000_000
        result = replay.deadline_sensitivity([finish, timeout])
        self.assertEqual(result["at_risk_pct"]["0"], dict(finish=1, timeout=1))
        self.assertEqual((result["min_shift_ns"], result["max_shift_ns"]), (1, -1))
        self.assertFalse(result["feasible"])

    def test_shared_monotone_correction_preserves_all_unanimous_worker_votes(self):
        worker = replay.worker_replay
        captures = map(replay.revision.read, (worker.ARCHIVE, *worker.REPEATS))
        initial = worker.score(*captures)["deadlines"]
        extra = replay.registered_scores()
        combined = replay.combined_worker(initial, extra)
        decisions = replay.decision_constraints(initial, extra)
        self.assertEqual(combined["per_run"], [
            dict(n=624, native_timeouts=249, false_pass=0, false_timeout=0)] * 3)
        self.assertEqual(combined["split_limits"], 12)
        sensitivity = combined["deadline_sensitivity"]
        self.assertTrue(sensitivity["feasible"])
        self.assertEqual((sensitivity["min_shift_ns"], sensitivity["max_shift_ns"]), (-117_588, 396_588))
        for kind, key, finish, timeout in (("pct", "0", 0, 0), ("pct", "1", 0, 1), ("pct", "2", 1, 1),
                                           ("pct", "5", 5, 4), ("pct", "10", 18, 20), ("us", "100", 0, 0),
                                           ("us", "500", 1, 2), ("us", "1000", 6, 5)):
            self.assertEqual(sensitivity["at_risk_" + kind][key], dict(finish=finish, timeout=timeout))
        self.assertEqual((len(decisions), sum(tle for _, _, tle in decisions)), (1872, 747))
        with mock.patch.object(model, "fit", side_effect=AssertionError):
            result = launch_bounds.verify(decisions=decisions)["worker"]["monotone"]
        self.assertEqual((result["n"], result["distinct_estimates"], result["decisions"]), (187, 185, 1872))
        for pct, baseline, best, preserving in (("10", 114, 151, 149), ("20", 154, 175, 174), ("30", 173, 180, 180)):
            bound = result[pct]
            self.assertEqual((bound["frozen"], bound["maximum"], bound["constrained_maximum"]),
                             (baseline, best, preserving))
            conflict = bound["witness"]
            self.assertLessEqual(conflict["first_estimate_ns"], conflict["second_estimate_ns"])
            self.assertGreater(conflict["required_min_ns"], conflict["required_max_ns"])

    def test_recombined_grid_cannot_be_used_as_fresh_edit_inputs(self):
        direct, worker, *_ = map(replay.revision.read, replay.archives(replay.recombined_limits))
        self.assertEqual(replay.RECOMBINED_REQUESTS,
                         "2d1d130ab9d3e83f9899384db93a372ad134541b50b61d170b4ac0ee8f3d4e1b")
        with self.assertRaisesRegex(ValueError, "different native reference|transfer"):
            replay.score(direct, worker)
        original = replay.revision.read(replay.archives(replay.panel)[1])
        with self.assertRaisesRegex(ValueError, "requests or order"):
            replay.score(direct, original, source=replay.recombined_limits)


class CutoffReplay(TestCase):
    def setUp(self):
        self.frozen = model.read_model()
        self.refs = references()
        self.wire = [model.fingerprint(["worker", r["case"]]) for r in self.refs]
        self.meta = dict(cpu=2, model="cpu", kernel="kernel", runtime="local", aslr_disabled=False,
                         sha256={"server": "a" * 64})
        self.enterContext(mock.patch.object(replay.panel, "REFERENCE", model.fingerprint(self.refs)))
        self.enterContext(mock.patch.object(replay, "REQUESTS", model.fingerprint(self.wire)))
        self.enterContext(mock.patch.object(replay.revision, "read", return_value=dict(meta=self.meta)))
        self.direct = dict(cpu=1, host="cpu", meta=replay.transfer.identity(replay.panel), reference=self.refs,
                           measured=[self.observation(r) for r in self.refs])

    def observation(self, row, extra_ns=0):
        # With all other counters zero, invert the integer instruction price
        # to land exactly on the second deadline or one nanosecond beyond.
        ns = row["limits"][1]["limit_ms"] * 1_000_000 + extra_ns
        prices = self.frozen["prices"]
        count = (ns * model.TICKS - prices["launch"]) // prices["instructions"]
        return dict(synthetic_run(row), instructions=count)

    def worker(self, run, *, over=False):
        rows = []
        for i, spec in enumerate(self.refs):
            work = self.observation(spec, int(over and i < 2))
            report = forwarded(self.frozen["engine"])
            report["installation"].update(source_commit=model.NEW_SOURCE, client_sha256=model.NEW_CLIENT)
            report.update({k: work[k] for k in ("instructions", "activity", "locality", "rep_locality")})
            report.update(rep_bytes=0, rep_entries=0,
                          rep_breakdown=dict(dict.fromkeys(model.REP_BREAKDOWN_FIELDS, 0), version=1))
            status = AC if spec["expected_sha256"] == spec["oracle_sha256"] else WA
            # The worker's own CPU time would exceed every cutoff.
            result = dict(response(200_000_000 + run, status), wall_time_ms=250, work_measurement=report)
            rows.append(dict(request_sha256=self.wire[i], sse_sha256=model.fingerprint([i, run]),
                             stdout_sha256=spec["expected_sha256"], result=result))
        return dict(meta=deepcopy(self.meta), rows=rows)

    def test_six_votes_ties_and_first_worker_estimate(self):
        first, second, third = self.worker(1, over=True), self.worker(2), self.worker(3)
        result = replay.score(self.direct, first, second, third)
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertEqual(result["model_sha256"], model.FROZEN_SHA256)
        self.assertEqual(result["reference_sha256"], model.fingerprint(self.refs))
        self.assertEqual(result["requests_sha256"], model.fingerprint(self.wire))
        direct, worker = result["direct"], result["worker"]
        self.assertEqual(direct["limits"]["mistakes"], [])
        self.assertEqual(worker["limits"]["mistakes"], [
            dict(cells=["2048/0/15"], native_timeout=False, limit_ms=15,
                 predicted_ns=15_000_001, difference_ns=1)])
        for group, correct in ((direct, 332), (worker, 326)):
            verdicts = group["verdicts"]
            self.assertEqual((verdicts["cells"], verdicts["split_cells"]), (56, 2))
            self.assertEqual((verdicts["trials"]["n"], verdicts["trials"]["correct"]), (336, correct))
            self.assertEqual((group["limits"]["n"], group["limits"]["split"]), (54, 2))
            self.assertEqual({b: g["split_cells"] for b, g in group["by_boot"].items()}, {"primary": 0, "repeat": 1})
        self.assertEqual(direct["by_boot"]["primary"]["trials"]["missed_timeouts"], 3)
        self.assertEqual(worker["by_boot"]["repeat"]["trials"]["actual_to_predicted"][WA][TLE], 3)
        for key, estimates in (("direct_to_worker", [15_000_000, 15_000_001]),
                               ("worker_repeats", [15_000_001, 15_000_000, 15_000_000])):
            comparison = result[key]
            self.assertEqual((comparison["n"], comparison["same_estimate"], comparison["max_ns"]), (14, 12, 1))
            self.assertEqual(comparison["distinct_cpu_limits"]["flips"], 1)
            self.assertEqual(comparison["crossings"], [
                dict(case="2048/0", limit_ms=15, native_timeout=False, estimates_ns=estimates)])

        # Preserve what the worker predicted, including its false timeout,
        # even though two later estimates finish exactly at the deadline.
        empty = dict(worker_repeats=dict(runs=3, distinct_cpu_limits=dict(n=0), unanimous_predictions=[]))
        constraints = replay.decision_constraints(empty, dict(cutoff_worker=result, recombined_worker=empty))
        self.assertEqual(len(constraints), 54 * 3)
        self.assertIn((15_000_001, 15, True), constraints)
        self.assertIn((15_000_000, 15, False), constraints)
        self.assertNotIn((15_000_001, 15, False), constraints)

    def test_repeated_worker_times_are_not_completion_targets(self):
        first, again = self.worker(1), self.worker(2)
        single = replay.score(self.direct, first)
        repeated = replay.score(self.direct, first, again)
        self.assertEqual(single["worker_repeats"]["runs"], 1)
        self.assertEqual(single["worker"], repeated["worker"])
        self.assertEqual(single["worker"], single["direct"])
        self.assertEqual(repeated["worker_repeats"]["same_work"], 14)
        self.assertEqual(repeated["worker_repeats"]["same_estimate"], 14)

    def test_one_copied_response_is_not_an_independent_execution(self):
        first, again = self.worker(1), self.worker(2)
        rows = first["rows"]
        # Two solvers can complete with identical answers and work. Keep
        # the registered request order when substituting the response.
        self.assertEqual(rows[0]["stdout_sha256"], rows[2]["stdout_sha256"])
        self.assertNotEqual(rows[0]["request_sha256"], rows[2]["request_sha256"])
        self.assertEqual(replay.score(self.direct, first, again)["worker_repeats"]["same_work"], 14)
        replaced = deepcopy(first)
        replaced["rows"][2] = dict(rows[0], request_sha256=rows[2]["request_sha256"])
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            replay.score(self.direct, replaced)
        again["rows"][0] = rows[0]
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            replay.score(self.direct, first, again)

    def test_registration_pins_every_vote_and_requires_unique_receipts(self):
        def read(rows):
            return replay.read_registration(mock.Mock(read_bytes=lambda: json.dumps(rows).encode()))

        self.assertEqual(read(self.refs), self.refs)
        changed = deepcopy(self.refs)
        changed[-1]["limits"][-1]["trials"][-1]["status"] = TLE
        with self.assertRaisesRegex(ValueError, "different native reference"):
            read(changed)
        for field, target in (("request_sha256", self.refs[-1]["limits"]),
                              ("native_sha256", self.refs[0]["limits"][0]["trials"])):
            with self.subTest(field=field), mock.patch.dict(target[0], {field: target[-1][field]}), \
                    mock.patch.object(replay.panel, "REFERENCE", model.fingerprint(self.refs)), \
                    self.assertRaisesRegex(ValueError, "incomplete deadline"):
                read(self.refs)

    def test_reject_reused_receipts_and_changed_worker_or_direct_identity(self):
        first, again = self.worker(1), self.worker(2)
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            replay.score(self.direct, first, deepcopy(first))
        with mock.patch.dict(self.direct["meta"], source="0" * 40), self.assertRaisesRegex(ValueError, "transfer"):
            replay.score(self.direct, first)
        with self.assertRaisesRegex(ValueError, "measurement identity"):
            replay.score(dict(self.direct, measured=self.direct["measured"][::-1]), first)
        with mock.patch.dict(again["meta"], cpu=3), self.assertRaisesRegex(ValueError, "host across repeats"):
            replay.score(self.direct, first, again)
        with self.assertRaisesRegex(ValueError, "requests or order"):
            replay.score(self.direct, dict(first, rows=first["rows"][::-1]))
        row = again["rows"][1]
        result = row["result"]
        report = result["work_measurement"]
        for target, bad in ((row, dict(stdout_sha256=self.refs[1]["oracle_sha256"])),
                            (result, dict(status=AC)), (result, dict(cpu_time_ms=1)),
                            (report, dict(family="native")), (report, dict(rep_locality=None)),
                            (report["installation"], dict(client_sha256=model.HOST_CLIENT))):
            with self.subTest(change=bad), mock.patch.dict(target, bad), self.assertRaises(ValueError):
                replay.score(self.direct, first, again)
