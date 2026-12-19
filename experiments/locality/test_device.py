"""Pinned programs, request schedule and CPU receipts for the default-mode panels."""
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from . import device, device_replay as replay, long_worker as worker, revision
from collect import Invalid


class Device(TestCase):
    def test_full_registration_pairs_and_balance(self):
        for panel in (device.STANDARD, device.LONG, device.CLANG, device.WINDOW, device.MEMORY):
            records = device.registered(panel)
            self.assertEqual(device.registered(panel, reverse=True), records[::-1])
            self.assertEqual(len({r["case"] for r in records}), panel.count)
            self.assertEqual(len({r["binary_sha256"] for r in records}), len(panel.languages) * 2)
            self.assertEqual(len({r["input_sha256"] for r in records}), panel.count // 2)
            self.assertEqual(len({r[k] for k in ("native", "ordinary") for r in records}), panel.count * 2)
            for a, b in zip(records[::2], records[1::2], strict=True):
                self.assertEqual({k for k in a if a[k] != b[k]},
                                 {"case", "method", "algorithm", "binary_sha256", "native", "ordinary"})
                self.assertEqual(worker.digest(f"{a['output']}\n".encode()), a["expected_sha256"])
                self.assertTrue(0 < a["input_bytes"] <= 2_000_000)
            for task in panel.problems:
                first = [s for s in records[::2] if s["problem"] == task]
                for key in ("level", "variant", "seed"):
                    for value in {s[key] for s in first}:
                        order = Counter(s["method"] for s in first if s[key] == value)
                        self.assertEqual(order[0], order[1])

    def test_windows_reuse_the_original_binaries_and_length_in_bytes(self):
        first = {s["binary_sha256"] for s in device.registered() if s["problem"] == "median"}
        window = device.registered(device.WINDOW)
        self.assertEqual(first, {s["binary_sha256"] for s in window})
        self.assertEqual(len({s["input_bytes"] for s in window}), 1)
        self.assertFalse({s["input_sha256"] for s in device.registered()} & {s["input_sha256"] for s in window})

    def test_request_stream_rejects_middle_edits_or_bad_framing(self):
        chunks = [bytes([letter]) + b"\n" for letter in range(65, 69)]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "requests.gz"
            rows = [dict(ordinary=worker.digest(line[:-1])) for line in chunks]
            with mock.patch.object(device, "registered", return_value=rows):
                for lines, reverse in ((chunks, False), (chunks[::-1], True)):
                    path.write_bytes(gzip.compress(b"".join(lines)))
                    self.assertIs(device.check(path), reverse)
                for raw in (b"A\nB\nD\n", b"A\nC\nB\nD\n", b"A\nB\nC\nD", b""):
                    path.write_bytes(gzip.compress(raw))
                    with self.assertRaises(Invalid):
                        device.check(path)

    def test_limit_substitution_keeps_strings_and_nested_lookalikes(self):
        limits = {"time_ms": worker.LIMIT, "output_bytes": 1}
        text = worker.canonical(dict(limits=limits)).decode()
        for nested in ({}, {"limits": limits}, {"work_measurement": True}):
            request = dict(work_measurement=True, limits=limits, other=nested, stdin=text)
            for extra in ({}, {"z": {"work_measurement": True}}):
                at = worker.native_packets(worker.canonical(request | extra))
                for ms in (*worker.FIXED_LIMITS, worker.LIMIT):
                    self.assertEqual(at(ms), worker.canonical(
                        dict(limits=dict(limits, time_ms=ms), other=nested, stdin=text) | extra))
        for raw in ({"work_measurement": True}, {"limits": limits}, {"limits": limits, "work_measurement": 1}):
            with self.assertRaisesRegex(ValueError, "unexpected crossover packet"):
                worker.native_packets(worker.canonical(raw))

    def test_hash_only_the_immutable_requests_and_execute_every_trial(self):
        case = dict(language="CPP20", stdin="1 2\n", expected_stdout="42\n")
        line = worker.request(case, "binary", True, worker.LIMIT) + b"\n"
        original = worker.digest
        requests = []

        def digest(body):
            if body.startswith(b"{"):
                requests.append(body)
            return original(body)

        def reply(body):
            return original(body), dict(status=worker.AC, cpu_time_ns=10_000_000, stdout="42\n")

        with mock.patch.object(worker, "digest", side_effect=digest), \
                mock.patch.object(worker, "execute", side_effect=reply) as execute, \
                mock.patch("builtins.print") as print_mock:
            worker.replay_crossover([line, line], offset=0)
        self.assertEqual((execute.call_count, print_mock.call_count, len(requests)), (30, 2, 8))
        self.assertEqual(len(set(requests)), 4)
        for call in print_mock.call_args_list:
            group = json.loads(call.args[0])
            jobs = worker.crossover_requests(group["index"], line[:-1], [10_000_000] * 6)
            for trial, (_, _, body) in zip(group["trials"], jobs, strict=True):
                self.assertEqual(trial["receipt"]["request_sha256"], original(body))

    def test_archive_pin_rejects_a_changed_deadline_or_swapped_file(self):
        original = replay.read(replay.FORWARD)
        changed = deepcopy(original)
        changed["rows"][0]["trials"][-1]["limit_ms"] += 1
        with mock.patch.object(revision, "read", return_value=changed):
            with self.assertRaisesRegex(Invalid, "different registered"):
                replay.read(replay.FORWARD)
        with mock.patch.object(revision, "read", return_value=original):
            with self.assertRaisesRegex(Invalid, "different registered"):
                replay.read(replay.REVERSE)

    def test_registration_rejects_a_different_generator_even_for_replay(self):
        changed = revision.read(device.STANDARD.inputs)
        changed["rows"][4]["seed"] += 1
        with mock.patch.object(revision, "read", return_value=changed):
            with self.assertRaisesRegex(Invalid, "registration"):
                device.registered()
        with mock.patch.object(device, "sources", return_value={}):
            with self.assertRaisesRegex(Invalid, "sources"):
                device.registered()
