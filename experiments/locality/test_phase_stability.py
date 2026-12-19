"""Check synthetic changes and replay the registered environment comparison."""
import base64
from copy import deepcopy
import io
import json
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import phase_stability as study
from experiments.locality.archive_panel import digest


def spec(name):
    return dict(case=name, language="CPP20", input_sha256=digest(b"stdin"),
                binary_sha256=digest(name.encode()), expected_sha256=digest(b"right"))


def deadline(name, *, wrong=False):
    row = spec(name)
    answer = row["expected_sha256"]
    if wrong:
        row["expected_sha256"] = digest(b"wrong")
    completed = dict(status="Wrong Answer" if wrong else "Accepted", verdict_source="stdout",
                     stdout_sha256=row["expected_sha256"])
    votes = [completed] * 6 if wrong else [completed] * 3 + [dict(status="Time Limit Exceeded")] * 3
    return dict(row, panel=name, oracle_sha256=answer, held_out=True, role="wrong" if wrong else "fast",
                limits=[dict(cell=name, boundary="low", limit_ms=1, trials=votes)])


def reading(row, sequence, changes):
    locality = dict.fromkeys(study.model.native.COUNTERS, 0)
    locality["version"] = 1
    activity = dict.fromkeys(study.model.native.ACTIVITY, 0)
    activity.update(version=2, blocks=100, branch_pairs=64, changes=changes, periodic_changes=0,
                    write_evictions=0, load_delay_x4=0, overlapped_divides=0, bounded_hops=0)
    rep = dict.fromkeys(study.model.native.REP_LOCALITY, 0)
    return dict(case=row["case"], arm="v15", cpu_ns=sequence + 1, wall_ns=sequence + 2, instructions=1_000_000,
                movs_bytes=0, stos_bytes=0, movs_entries=0, stos_entries=0, locality=locality,
                activity=activity, rep_locality=dict(rep, version=1))


class PhaseCapture(TestCase):
    def test_two_clients_on_identical_environment_sequences(self):
        data = study.revision.read(study.ARCHIVE)
        self.assertEqual(study.model.fingerprint(data),
                         "706d28c075e02d88bc47aa4d56a239ebf5a30f97c810bc7f72c73c6ba24b93a6")
        result = study.score(data)
        self.assertEqual(result["launches"], 6256)
        self.assertEqual(result["pairs"]["same_instructions_and_rep"], 2648)
        for arm, p95, maximum, flips in (("before", 6.18539, 36.5875, 3),
                                        ("current", 1.99098, 6.01654, 0)):
            span = result[arm]["all"]
            self.assertEqual((span["n"], span["same_estimate"]), (391, 0))
            self.assertEqual(span["pct_of_zero_added"]["p95"], p95)
            self.assertEqual(span["pct_of_zero_added"]["maximum"], maximum)
            limits = result[arm]["deadlines"]["distinct_cpu_limits"]
            self.assertEqual((limits["n"], limits["flips"]), (528, flips))
        self.assertEqual(result["current"]["deadlines"]["crossings"], [])
        current = result["current"]["deadlines"]["distinct_cpu_limits"]
        self.assertEqual(current["per_run"], [dict(n=528, native_timeouts=199, false_pass=0, false_timeout=0)] * 8)

    def test_packets_bind_true_oracle_even_for_a_wrong_solver(self):
        elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)
        row = dict(deadline("contest", wrong=True), binary_sha256=digest(elf))
        body = dict(lang="CPP20", entry_point="Main", expected_stdout="right", stdin="stdin",
                    binaries=[dict(name="Main", data_b64=base64.b64encode(elf).decode())])

        def load(packet, spec):
            raw = json.dumps(packet).encode()
            pin = study.model.fingerprint([digest(raw)])
            check = study.worker_inputs.check_requests
            with (mock.patch.object(study.worker_inputs.gzip, "open", side_effect=lambda *_: io.BytesIO(raw + b"\n")),
                  mock.patch.object(study.worker_inputs, "REQUESTS", pin),
                  mock.patch.object(study.worker_inputs, "check_requests",
                                    side_effect=lambda path: check(path, count=1, expected=pin))):
                return list(study.worker_inputs.packets(None, [spec]))

        self.assertEqual(load(body, row), [(row, elf, b"stdin")])
        for packet in (dict(body, expected_stdout="wrong"), dict(body, stdin="changed"), dict(body, lang="RUST2024")):
            with self.assertRaises(ValueError):
                load(packet, row)
        with self.assertRaises(ValueError):
            load(body, dict(row, binary_sha256="wrong"))

    def test_order_environment_and_cleanup_even_on_failure(self):
        args = SimpleNamespace(drrun="launcher", timeout=99)
        meta = dict(before="left", current="right", before_source=study.BEFORE, current_source="next")
        tools = {"before": "a", "current": "b"}
        row = deadline("contest", wrong=True)
        target = mock.MagicMock()
        files = {target: row["binary_sha256"], "a": "left", "b": "right"}
        overhead = study.benchmark.overhead
        saved, limit = overhead.CHILD_ENV, overhead.MAX_CAPTURE
        calls = []

        def measure(name, case, arm, drrun, clients, clock, *, timeout, keep_entries):
            self.assertEqual((name, arm, drrun, clock, timeout, keep_entries),
                             ("contest", "v15", "launcher", False, 99, True))
            self.assertEqual(case.stdout_sha256, digest(b"wrong"))
            self.assertEqual(overhead.MAX_CAPTURE, 8 << 20)
            calls.append((clients["v15"], overhead.CHILD_ENV.copy()))
            return reading(row, len(calls), 0)

        with (mock.patch.object(overhead, "hash_file", side_effect=lambda path: {"sha256": files[path]}),
              mock.patch.object(study.benchmark, "measure", side_effect=measure) as launch):
            cases = [(row, b"contest", b"stdin")]
            study.measure(args, target, tools, meta, cases)
            self.assertIs(overhead.CHILD_ENV, saved)
            self.assertEqual(overhead.MAX_CAPTURE, limit)
            self.assertEqual(len(calls), 16)
            for index, count in enumerate((0, 1, 2, 4, 8, 16, 32, 64)):
                group = "ab" if index % 2 == 0 else "ba"
                env = {**saved, **{f"DURANTE_CONTROL_{k:03}": "0" for k in range(count)}}
                self.assertEqual(calls[2 * index:2 * index + 2], [(c, env) for c in group])
            self.assertEqual(list(study.order(1))[:2], [(0, "current"), (0, "before")])
            launch.side_effect = ValueError("interrupted")
            with self.assertRaisesRegex(ValueError, "interrupted"):
                study.measure(args, target, tools, meta, cases)
            self.assertIs(overhead.CHILD_ENV, saved)
            self.assertEqual(overhead.MAX_CAPTURE, limit)
            self.assertEqual(target.unlink.call_count, 2)
            files["a"] = "right"
            with self.assertRaisesRegex(ValueError, "changed phase client"):
                study.measure(args, target, tools, meta, cases)


class PhaseReplay(TestCase):
    def setUp(self):
        self.rows = [deadline("contest", wrong=True), deadline("later"), spec("seed-a"), spec("seed-b")]
        self.enterContext(mock.patch.object(study, "references", return_value=self.rows))
        self.enterContext(mock.patch.multiple(study, PRIOR=1, DEADLINES=2))
        frozen = dict(engine=dict(client="base", core="engine", drrun="launcher"),
                      prices=dict(instructions=study.model.TICKS, changes=study.model.TICKS))
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="next", NEW_CLIENT="second",
                                              read_model=mock.Mock(return_value=frozen)))
        records = []
        for index, row in enumerate(self.rows):
            for count, client in study.order(index):
                raw = reading(row, len(records), count if client == "before" else 0)
                measured = study.revision.compact(row, raw)
                records.append(dict(client=client, added=count, measured=measured))
        self.data = dict(meta=study.identity(self.rows), cpu=3, kernel="test", model="test", timeout=90,
                         records=records, records_sha256=study.model.fingerprint(records))

    def test_verdict_flip_span_and_equal_work(self):
        score = study.score(self.data)
        self.assertEqual(score["launches"], 64)
        self.assertEqual(score["pairs"]["same_instructions_and_rep"], 32)
        self.assertEqual(score["pairs"]["different"]["changes"], 28)
        self.assertEqual(score["before"]["deadlines"]["distinct_cpu_limits"]["split"], 1)
        self.assertEqual(score["before"]["deadlines"]["requests"]["flips"], 1)
        self.assertEqual(score["current"]["deadlines"]["requests"]["flips"], 0)
        self.assertEqual(score["before"]["seeded"]["ns"]["median"], 64)
        self.assertEqual(score["before"]["all"]["ns"]["p95"], 64)
        self.assertEqual(score["before"]["all"]["pct_of_zero_added"]["maximum"], .0064)
        self.assertEqual(score["current"]["all"]["same_estimate"], 4)
        self.assertEqual(score["current"]["seeded"]["n"], 2)
        runs = study.validate(self.data)
        edited = runs["current"][3][1]
        edited["instructions"] += 1
        edited["movs_entries"] += 1
        edited["activity"]["addresses"] += 1
        paired = study.paired_work(runs)
        self.assertEqual(paired["same_instructions_and_rep"], 31)
        for key in ("addresses", "instructions", "movs_entries"):
            self.assertEqual(paired["different"][key], 1)

    def test_reject_swapped_rows_invalid_counters_and_reused_measurements(self):
        for change in ("missing", "phase", "reordered", "case", "copy", "counters", "sha"):
            data = deepcopy(self.data)
            records = data["records"]
            if change == "missing":
                records.pop()
            if change == "phase":
                records[0]["added"] = False
            if change == "reordered":
                records[:2] = reversed(records[:2])
            if change == "case":
                records[0]["measured"]["case"] = "another"
            if change == "copy":
                for i in range(0, len(records), 16):
                    records[i]["measured"] = records[i + 1]["measured"]
            if change == "counters":
                records[0]["measured"]["activity"]["changes"] = 101
            data["records_sha256"] = study.model.fingerprint(records) if change != "sha" else "other"
            with self.subTest(change), self.assertRaises(ValueError):
                study.validate(data)

    def test_distinct_pinned_clients_and_no_clock(self):
        for field, value in (("before", "other"), ("clock", True), ("aslr_disabled", False),
                             ("counts", [1]), ("environment_sha256", "different")):
            with mock.patch.dict(self.data["meta"], {field: value}), self.assertRaises(ValueError):
                study.validate(self.data)
        with mock.patch.object(study.model, "NEW_CLIENT", study.BEFORE_CLIENT), self.assertRaises(ValueError):
            study.identity(self.rows)
