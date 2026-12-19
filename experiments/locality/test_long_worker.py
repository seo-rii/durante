"""Replay the local worker crossover without executing any guest or server."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
import json
from unittest import TestCase, mock

from experiments.locality import long_worker as worker, revision


class CaptureSelection(TestCase):
    def test_all_registered_modes_reach_the_requested_driver(self):
        # Exercise the container entry point. Calling the individual replay
        # functions would miss a selector overwritten during capture setup.
        bodies = [worker.canonical(dict(work_measurement=True, i=i)) + b"\n" for i in range(2)]
        fake = mock.MagicMock()
        fake.__truediv__.return_value = fake
        fake.read_bytes.return_value = b"server"
        fake.read_text.side_effect = lambda: next(readings)
        drivers = ("replay_registered", "replay_crossover", "replay_native_clocks", "replay_languages",
                   "replay_alternating")
        modes = [
            (dict(registered=True), ("replay_registered", bodies), dict(nonzero=False)),
            (dict(alternating=True), ("replay_alternating", bodies, 0), {}),
            (dict(nonzero=True), ("replay_registered", bodies), dict(nonzero=True)),
            (dict(crossover=True), ("replay_crossover", bodies), dict(offset=worker.CROSSOVER_START)),
            (dict(solver_pairs=True), ("replay_crossover", bodies), dict(offset=0)),
            (dict(native_clocks=True), ("replay_native_clocks", bodies), {}),
            (dict(languages="forward"), ("replay_languages", bodies, False), {}),
            (dict(languages="reverse"), ("replay_languages", bodies, True), {}),
        ]
        with ExitStack() as stack:
            patch = stack.enter_context
            patch(mock.patch.object(worker, "HERE", fake))
            patch(mock.patch.object(worker, "Path", return_value=fake))
            patch(mock.patch.dict(worker.os.environ, AONOHAKO_DURANTE_RUNTIME_IMAGE="offline"))
            patch(mock.patch.object(worker.os, "sched_getaffinity", return_value={0}))
            patch(mock.patch.object(worker.socket, "create_connection"))
            server = patch(mock.patch.object(worker.subprocess, "Popen")).return_value.__enter__.return_value
            server.returncode = 0
            compressed = patch(mock.patch.object(worker.gzip, "open"))
            compressed.return_value.__enter__.return_value = bodies
            patch(redirect_stdout(io.StringIO()))
            handlers = {name: patch(mock.patch.object(worker, name)) for name in drivers}
            for kwargs, (selected, *args), options in modes:
                with self.subTest(kwargs=kwargs):
                    readings = iter(["model name: fake", "0", "2"])
                    for driver in handlers.values():
                        driver.reset_mock()
                    worker.capture(**kwargs)
                    handlers[selected].assert_called_once_with(*args, **options)
                    self.assertEqual(sum(driver.call_count for driver in handlers.values()), 1)
            readings = iter(["model name: fake", "0", "2"])
            for driver in handlers.values():
                driver.reset_mock()
            worker.capture(close=True)
            self.assertEqual(handlers["replay_registered"].call_count, 16)
            self.assertEqual(sum(driver.call_count for driver in handlers.values()), 16)
            self.assertEqual(sum(call.kwargs["automatic"] for call in handlers["replay_registered"].call_args_list), 8)

    def test_one_stream_supplies_both_method_orders_without_reusing_receipts(self):
        lines = b"a\nb\nc\nd\n"
        for cpu, order in ((0, b"abcdbadc"), (2, b"badcabcd")):
            observed = []
            with mock.patch.object(worker, "replay_registered", side_effect=observed.extend):
                worker.replay_alternating(io.BytesIO(lines), cpu)
            self.assertEqual(observed, [bytes([letter, 10]) for letter in order])
        with mock.patch.object(worker, "replay_registered", side_effect=list):
            with self.assertRaises(ValueError):
                worker.replay_alternating(io.BytesIO(lines + b"odd\n"), 0)
        with self.assertRaises(ValueError):
            worker.replay_alternating(io.BytesIO(lines), 1)


class LongWorker(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(worker.ARCHIVE)
        cls.panel = worker.cases()
        cls.cases = {r["case"]: r for r in cls.panel}
        cls.rows = cls.data["rows"]
        cls.results = worker.validate(cls.data)

    def test_one_multiplier_uses_closed_exact_timing_bounds(self):
        # With 20% tolerance, 2 and 3 meet only at 2.4.
        large = 1 << 60
        self.assertEqual(worker.scale_coverage([2 * large, 3 * large], [large, large], 20), 2)
        self.assertEqual(worker.scale_coverage([2 * large, 3 * large + 1], [large, large], 20), 1)
        self.assertEqual(worker.scale_coverage([3, 6, 12, 12], [1, 2, 4, 2], 0), 3)
        for arguments in (([1], [], 20), ([1], [0], 10), ([1], [1], 100)):
            with self.assertRaises(ValueError):
                worker.scale_coverage(*arguments)

    def test_registered_repeats(self):
        repeat = revision.read(worker.REPEAT)
        self.assertEqual(revision.model.fingerprint(self.data),
                         "216cf1d09c36a697a2e17e977a22106e3ae74f7da9593363da328d99edc0e6cb")
        self.assertEqual(revision.model.fingerprint(repeat),
                         "c361a7581805686fc5fca4436d13fa61f85df7ff7b196eea0841b0d04bc614d8")
        same = worker.compare(self.data, self.data)
        self.assertEqual(same["same_limits"], 96)
        self.assertEqual(same["same_metered_reports"], 48)
        self.assertEqual(same["same_estimates"], 48)
        self.assertEqual(same["native_ratio"], 1.)
        again = worker.compare(self.data, repeat)
        self.assertEqual(again["same_limits"], 34)
        self.assertEqual(again["by_language"], {"CPP20": 11, "RUST2024": 0})
        self.assertEqual(again["same_estimates"], 11)
        self.assertEqual(again["max_estimate_change_pct"], 0.1495)
        self.assertEqual(again["native_median_change_pct"], 1.01)
        with self.assertRaisesRegex(ValueError, "manifests"):
            worker.compare(self.data, dict(repeat, meta=dict(repeat["meta"], cpu=8)))
        rows = [dict(r, request_sha256="00" * 32) if i == 0 else r for i, r in enumerate(repeat["rows"])]
        with self.assertRaisesRegex(ValueError, "full-budget request"):
            worker.compare(self.data, dict(repeat, rows=rows))

    def test_separate_core_uses_identical_software_and_workloads(self):
        first, repeat = map(revision.read, worker.OTHER_CORE)
        self.assertEqual(revision.model.fingerprint(first),
                         "29107147a9b607c44c80e2a3f740638c47a3800fd6593854248b9ecb15551a38")
        self.assertEqual(revision.model.fingerprint(repeat),
                         "4c6dad68803503dd8734e2d04d3b5d3fef3dc6e6cfae77ed31da2e7a2fb76eff")
        self.assertEqual(first["meta"], dict(self.data["meta"], cpu=1))
        self.assertEqual(self.data["meta"]["cpu"], 0)

        def full_budget(data):
            return [r["request_sha256"] for r in data["rows"] if r["arm"] in ("native", "metered")]

        self.assertEqual(full_budget(first), full_budget(self.data))
        self.assertEqual(full_budget(repeat), full_budget(self.data))
        comparison = worker.compare(first, repeat)
        self.assertEqual(comparison["same_limits"], 18)
        self.assertEqual(comparison["same_estimates"], 11)
        self.assertEqual(comparison["max_estimate_change_pct"], 0.1626)
        self.assertEqual(comparison["native_median_change_pct"], 1.89)

    def test_copied_native_response_is_rejected_even_with_the_same_request(self):
        rows = self.rows.copy()
        first = next(row for row in rows if row["arm"] == "native")
        second = next(i for i, row in enumerate(rows)
                      if row is not first and row["request_sha256"] == first["request_sha256"])
        rows[second] = first
        with self.assertRaisesRegex(ValueError, "reused response"):
            worker.validate(dict(self.data, rows=rows))

    def test_registered_language_and_matrix_pairs(self):
        self.assertEqual(len(self.cases), 48)
        self.assertEqual([r["case"] for r in self.results], list(self.cases))
        self.assertEqual(len({r["stdin"] for r in self.panel}), 24)
        for cpp, rust in zip(self.panel[::2], self.panel[1::2], strict=True):
            self.assertEqual((cpp["language"], rust["language"]), ("CPP20", "RUST2024"))
            for key in ("problem", "stdin", "expected_stdout"):
                self.assertEqual(cpp[key], rust[key])

        def matrix(problem):
            return [(r["language"], r["stdin"].split()[1], r["expected_stdout"])
                    for r in self.panel if r["problem"] == problem]

        self.assertEqual(len(matrix("row")), 8)
        self.assertEqual(matrix("row"), matrix("column"))

    def test_only_metering_and_time_limit_change_the_request(self):
        for case in self.panel:
            body = json.loads(worker.request(case, "TWFpbg==", False, worker.LIMIT))
            self.assertNotIn("work_measurement", body)
            self.assertEqual(body["lang"], case["language"])
            self.assertEqual(body["stdin"], case["stdin"])
            self.assertEqual(body["expected_stdout"], case["expected_stdout"])
            self.assertEqual(worker.request(case, "TWFpbg==", True, worker.LIMIT),
                             worker.canonical(dict(body, work_measurement=True)))
            body["limits"]["time_ms"] = 13
            self.assertEqual(worker.request(case, "TWFpbg==", False, 13), worker.canonical(body))

    def test_balanced_positions_and_native_only_limits(self):
        n = len(self.panel)
        self.assertEqual(len(self.rows), n * 14)
        rounds = [self.rows[i:i + n] for i in range(0, len(self.rows), n)]
        for i, group in enumerate(rounds):
            self.assertEqual([r["case"] for r in group], list(self.cases))
            if i < 8:
                self.assertEqual(Counter(self.cases[r["case"]]["language"] for r in group if r["arm"] == "metered"),
                                 {"CPP20": 3, "RUST2024": 3})
                self.assertEqual({r["limit_ms"] for r in group}, {20_000})
            else:
                self.assertEqual(Counter(r["arm"] for r in group), {"tight": 24, "loose": 24})
        self.assertEqual(Counter(Counter(r["request_sha256"] for r in self.rows).values()),
                         {7: n, 1: n, 3: 2 * n})
        for result, trials in zip(self.results, zip(*rounds, strict=True), strict=True):
            native = [r["result"]["cpu_time_ns"] for r in trials[:8] if r["arm"] == "native"]
            metered, = [r["result"]["cpu_time_ns"] for r in trials[:8] if r["arm"] == "metered"]
            self.assertEqual(len(native), 7)
            self.assertEqual(result["samples"], native)
            self.assertEqual(result["metered_ns"], metered)
            middle = sorted(native)[3]
            limits = {"tight": max(1, 9 * middle // 10_000_000), "loose": (11 * middle + 9_999_999) // 10_000_000}
            self.assertEqual(set(result["limits"]), set(limits.values()))
            arms = [r["arm"] for r in trials[8:]]
            self.assertEqual(arms, arms[:2] * 3)
            self.assertEqual(set(arms), set(limits))
            for arm, limit in limits.items():
                votes = [r for r in trials[8:] if r["arm"] == arm]
                self.assertEqual([r["limit_ms"] for r in votes], [limit] * 3)
                self.assertEqual(result["limits"][limit], [r["result"]["status"] == worker.TLE for r in votes])

    def test_reject_wrong_registration_or_source(self):
        meta = self.data["meta"]
        changed = "0" * 64
        with self.assertRaisesRegex(ValueError, "inputs"):
            worker.validate(dict(self.data, meta=dict(meta, registration=changed)))
        for path in worker.LANGUAGES.values():
            altered = dict(meta, sha256={**meta["sha256"], path: changed})
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "source"):
                worker.validate(dict(self.data, meta=altered))
        hashes = meta["sha256"]
        for change in (dict(cpu=True), dict(cpu=-1), dict(kernel=""), dict(model=0), dict(runtime="latest")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "manifest"):
                worker.validate(dict(self.data, meta=dict(meta, **change)))
        for bad in ({k: v for k, v in hashes.items() if k != "server"}, dict(hashes, CPP20="x" * 64)):
            with self.assertRaisesRegex(ValueError, "manifest"):
                worker.validate(dict(self.data, meta=dict(meta, sha256=bad)))

    def test_reject_reordering_missing_rows_and_changed_hashes(self):
        rows = self.rows
        first = rows[0]
        duplicate = first["request_sha256"]
        altered = [dict(r, request_sha256=duplicate) if r["case"] == first["case"] and r["arm"] == "native" else r
                   for r in rows]
        with self.assertRaisesRegex(ValueError, "reused request"):
            worker.validate(dict(self.data, rows=altered))
        for label, bad in (("missing", rows[:-1]), ("extra", rows + rows[:1]),
                           ("order", [rows[1], rows[0], *rows[2:]])):
            with self.subTest(label=label), self.assertRaises(ValueError):
                worker.validate(dict(self.data, rows=bad))
        for change in (dict(limit_ms=float(first["limit_ms"])), dict(limit_ms=first["limit_ms"] - 1),
                       dict(arm="loose"), dict(sse_sha256="ffff"), dict(request_sha256="00"),
                       dict(sse_sha256="AB" * 32), dict(request_sha256="00 " * 32)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                worker.validate(dict(self.data, rows=[dict(first, **change), *rows[1:]]))
        native = next(r for r in rows if r["arm"] == "native")
        with self.assertRaisesRegex(ValueError, "request"):
            worker.validate(dict(self.data, rows=[dict(r, request_sha256="0" * 64) if r is native else r
                                                 for r in rows]))

    def test_native_accounting_and_output_are_required(self):
        row = next(r for r in self.rows if r["arm"] == "native")
        case, limit, result = self.cases[row["case"]], row["limit_ms"], row["result"]
        cpu = result["cpu_accounting"]
        failed = dict(status="Container Initialization Failed")
        with self.assertRaisesRegex(ValueError, case["case"] + "/native.*Container Initialization Failed"):
            worker.receipt(case, "native", limit, failed)
        for change in (dict(process_clock_baseline_ns=-1), dict(process_clock_peak_ns=1 << 64),
                       dict(wait_user_ns=cpu["wait_user_ns"] + 1), dict(rusage_baseline_ns=True),
                       dict(selected_source="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                worker.receipt(case, "native", limit, dict(result, cpu_accounting=dict(cpu, **change)))
        for change in (dict(cpu_time_ns=result["cpu_time_ns"] + 1), dict(cpu_time_ms=result["cpu_time_ms"] + 1),
                       dict(cpu_time_ms=float(result["cpu_time_ms"])), dict(stdout="wrong"),
                       dict(stdout_truncated=True), dict(verdict_source="cpu_time"),
                       dict(exit_code=1), dict(exit_code=False), dict(exit_code=0.0),
                       dict(work_measurement={}), dict(work_measurement_execution={}),
                       dict(cpu_time_normalization={})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                worker.receipt(case, "native", limit, dict(result, **change))

    def test_exact_limit_and_cpu_timeout_sources(self):
        case = self.panel[0]
        ns = 10_000_000
        cpu = dict(process_clock_peak_ns=ns, process_clock_baseline_ns=0, wait_target_ns=ns,
                   wait_system_ns=0, wait_user_ns=ns, rusage_baseline_ns=0, selected_source="process_clock")
        result = dict(cpu_accounting=cpu, cpu_time_ns=ns, cpu_time_ms=10, exit_code=0, stdout=case["expected_stdout"],
                      status=worker.AC, verdict_source="stdout")
        self.assertEqual(worker.receipt(case, "tight", 10, result), ns)
        with self.assertRaises(ValueError):
            worker.receipt(case, "tight", 9, result)
        for source, target in (("cpu_time", "process_clock"), ("cpu_time_final", "wait_rusage")):
            timeout = dict(result, status=worker.TLE, verdict_source=source)
            with self.assertRaises(ValueError):
                worker.receipt(case, "tight", 10, timeout)
            final = dict(cpu, wait_user_ns=ns + 1, wait_target_ns=ns + 1, selected_source="wait_rusage")
            denied = dict(cpu, process_clock_peak_ns=ns + 1)
            winner, wrong = (denied, final) if target == "process_clock" else (final, denied)
            over = dict(timeout, cpu_time_ns=ns + 1, cpu_time_ms=11, cpu_accounting=winner)
            self.assertEqual(worker.receipt(case, "loose", 10, over), ns + 1)
            with self.assertRaises(ValueError):
                worker.receipt(case, "loose", 10, dict(over, cpu_accounting=wrong))
            with self.assertRaises(ValueError):
                worker.receipt(case, "native", 10, over)
            with self.assertRaises(ValueError):
                worker.receipt(case, "tight", 10, dict(over, verdict_source="wall_time"))

    def test_reject_wrong_work_or_worker(self):
        i = next(i for i, r in enumerate(self.rows) if r["arm"] == "metered")
        for change in ("missing", "family", "client", "partial", "activity", "rep"):
            rows = list(self.rows)
            rows[i] = deepcopy(rows[i])
            result = rows[i]["result"]
            report = result["work_measurement"]
            if change == "missing":
                del result["work_measurement"]
            elif change == "family":
                report["family"] = "native" if report["family"] == "cpp" else "cpp"
            elif change == "client":
                report["installation"]["client_sha256"] = "0" * 64
            elif change == "partial":
                report["complete"] = False
            elif change == "activity":
                report["activity"]["changes"] = report["activity"]["branch_pairs"] + 1
            else:
                report["rep_bytes"] += 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                worker.validate(dict(self.data, rows=rows))
