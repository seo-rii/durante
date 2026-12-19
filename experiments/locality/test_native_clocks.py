"""Verify the order, timing boundaries and evidence in the four-arm native comparison."""
from collections import Counter
from copy import deepcopy
from itertools import permutations
from unittest import TestCase, mock

from experiments.locality import native_clocks as study, long_worker as worker


class Boundaries(TestCase):
    def test_four_positions_and_twelve_ordered_transitions(self):
        for i in range(4):
            runs = list(study.schedule(i))
            self.assertEqual(len(runs), 16)
            changes = Counter()
            for turn in range(4):
                order = [arm for trial, arm in runs if trial == turn]
                self.assertCountEqual(order, study.ARMS)
                changes.update(zip(order, order[1:]))
                self.assertCountEqual([arm for _, arm in runs[turn::4]], study.ARMS)
            self.assertEqual(changes, Counter(permutations(study.ARMS, 2)))

    def test_only_the_timed_wrapper_charges_setarch_startup(self):
        commands = study.commands("timer", "usage", "Main", "setarch")
        regular = ["timer", "usage", "5000", "Main"]
        self.assertEqual(commands["direct"], regular)
        self.assertEqual(commands["fixed"], ["setarch", "-R", *regular])
        self.assertEqual(commands["setarch"], [*regular[:-1], "setarch", "-R", "Main"])

    def test_timer_failure_keeps_only_numeric_diagnostics(self):
        from pathlib import Path
        from subprocess import CompletedProcess
        from tempfile import TemporaryDirectory

        failed = CompletedProcess(["private path"], 1, b"guest output", b"guest error")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage"
            valid = b'{"timed_out":true,"exit_code":-9,"error":0,"wall_ns":5000000001,"extra":"guest"}'
            for raw, expected in ((None, "unavailable"), (b'{"private', "unavailable"),
                                  (b'{"error":"private"}', "unavailable"), (valid, "exit_code=-9")):
                if raw is not None:
                    path.write_bytes(raw)
                with self.subTest(raw=raw), self.assertRaises(ValueError) as error:
                    study.direct_receipt(failed, path, 56, 3, "fixed")
                message = str(error.exception)
                self.assertIn("index=56 turn=3 arm=fixed status=1", message)
                self.assertIn(expected, message)
                self.assertNotIn("guest", message)
                self.assertNotIn("private", message)
                if raw == valid:
                    self.assertIn("timed_out=True", message)
                    self.assertIn("wall_ns=5000000001", message)
            with self.assertRaisesRegex(ValueError, "unexpected direct stderr"):
                study.direct_receipt(CompletedProcess([], 0, b"ok", b"noise"), path, 56, 3, "direct")

    def test_clock_bridge_never_accepts_a_request_from_stdin(self):
        body = worker.canonical(dict(work_measurement=True, limits=dict(time_ms=worker.LIMIT), stdin="hello"))
        expected = worker.canonical(dict(limits=dict(time_ms=worker.LIMIT), stdin="hello"))
        with mock.patch.object(worker, "CROSSOVER_START", 1), \
                mock.patch.object(worker, "execute", side_effect=lambda data: ("sse", {})) as call, \
                mock.patch("builtins.print"), mock.patch("builtins.input", side_effect=["1 0", "1 1", "1 2", "1 3"]):
            worker.replay_native_clocks([b"", body + b"\n"])
            self.assertEqual(call.call_args_list, [mock.call(expected)] * 4)
        with mock.patch.object(worker, "CROSSOVER_START", 0), mock.patch("builtins.input", return_value="0 1"), \
                mock.patch.object(worker, "execute") as call, self.assertRaisesRegex(ValueError, "order"):
            worker.replay_native_clocks([body + b"\n"])
        call.assert_not_called()

    def test_wait4_uses_both_cpu_components_and_requires_a_clean_exit(self):
        usage = dict(schema=1, pid=5, reaped=True, timed_out=False, exit_code=0, error=0, wall_ns=123_000,
                     user_us=21, system_us=101, peak_rss_kib=3000)
        row = dict(stdout_sha256="a" * 64, usage=usage)
        self.assertEqual(study.direct_ns(row), 122_000)
        for key, bad in (("schema", True), ("system_us", -1), ("user_us", False), ("reaped", False),
                         ("timed_out", True), ("error", 1), ("exit_code", 1), ("pid", 0)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                study.direct_ns(dict(row, usage=usage | {key: bad}))

    def test_registered_clocks_use_the_original_order_and_boundaries(self):
        data = study.revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data),
                         "fca56399662ab0587fbf7d7e783a65c079fdc9dd3750a61fe3140aa65fa70c0e")
        result = study.score(data)
        self.assertEqual(result["launches"], 2992)
        self.assertEqual((result["wait4 with setarch"]["n"], result["wait4 direct exec"]["n"]), (143, 44))
        for key, n, direct_hits, slower, matched_hits in (("all", 187, 109, 180, 78), ("below_10ms", 146, 68, 144, 62),
                                             ("at_least_10ms", 41, 41, 36, 16)):
            row = result[key]
            self.assertEqual((row["n"], row["worker_over_direct"]["within_30pct"]), (n, direct_hits))
            self.assertEqual(row["worker_over_direct"]["slower"], slower)
            self.assertEqual(row["matched_over_milan"]["within_30pct"], matched_hits)
        for key, delta in (("worker_over_direct", 1.158), ("fixed_over_direct", 0.0195),
                           ("setarch_over_fixed", 0.7305)):
            self.assertEqual(result["all"][key]["median_delta_ms"], delta)

    def test_reject_missing_or_duplicate_receipts_before_pooling(self):
        original = study.revision.read(study.ARCHIVE)["rows"][0]
        first = next(t["receipt"] for t in original["trials"] if t["arm"] == "worker")
        spec = dict(case=original["case"], expected_sha256=first["stdout_sha256"])
        for kind in ("repeated", "omitted", "wrong turn", "output", "accounting"):
            row = deepcopy(original)
            seen = set()
            if kind == "repeated":
                seen.add(first["sse_sha256"])
            elif kind == "omitted":
                row["trials"].pop()
            elif kind == "wrong turn":
                row["trials"][0]["turn"] = False
            elif kind == "output":
                row["trials"][0]["receipt"]["stdout_sha256"] = "a" * 64
            else:
                result = next(t["receipt"]["result"] for t in row["trials"] if t["arm"] == "worker")
                result["cpu_time_ns"] += 1
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                study.readings(worker.CROSSOVER_START, spec, row, seen)

    def test_per_input_ratios_have_equal_weight_and_include_ties(self):
        inputs = [dict(direct=n, worker=w, milan=n, repeat=n, fixed=n, setarch=n, matched=n)
                  for n, w in ((10, 13), (1000, 2000), (100, 70))]
        result = study.compare(inputs)["worker_over_direct"]
        self.assertEqual((result["median_ratio"], result["within_30pct"], result["slower"]), (1.3, 2, 2))
