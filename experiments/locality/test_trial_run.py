"""One trusted guest, one live measurement and one frozen estimate."""
import argparse
from contextlib import contextmanager, nullcontext
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import call, patch

from . import trial_run as cli


def measurement():
    native = cli.model.native
    activity = dict.fromkeys(native.ACTIVITY, 0)
    activity.update(version=2, blocks=1, periodic_changes=0, write_evictions=0,
                    load_delay_x4=0, overlapped_divides=0, bounded_hops=0)
    return dict(case="local", arm="v15", cpu_ns=2000, wall_ns=3000, user_us=1, system_us=1, peak_kib=100,
                instructions=1024, movs_bytes=0, stos_bytes=0, stos_entries=0, movs_entries=0,
                locality=dict(dict.fromkeys(native.COUNTERS, 0), version=1), activity=activity,
                rep_locality=dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1))


class Estimate(TestCase):
    def test_loading_a_single_guest_needs_no_fixture_programs(self):
        code = """
import sys
from experiments.locality import trial_run
case = trial_run.benchmark.Case('guest', b'input', 'digest')
assert case.instructions is None
assert not set(sys.modules).intersection({'jit_replay', 'online_work_clock', 'rep_breakdown',
                                         'numpy', 'experiments.locality.trial_projection'})
"""
        subprocess.run([sys.executable, "-B", "-S", "-c", code], cwd=cli.benchmark.ROOT, check=True)

    def test_host_timings_are_only_costs(self):
        row, model = measurement(), cli.model.read_model()
        result = cli.simulate(row, model, None)
        self.assertEqual(result["estimated_cpu_ns"], cli.model.estimate_ns(cli.model.features(row), model))
        self.assertEqual(result["candidate"], cli.trial.WRITEBACK)
        self.assertNotIn("limit_ms", result)
        self.assertNotIn("simulated_over_limit", result)
        self.assertNotIn("simulated_over_limit", result["worker_projection"])
        row.update(cpu_ns=900_000_000, wall_ns=1_000_000_000)
        self.assertEqual(cli.simulate(row, model, None), result)

    def test_equality_passes_one_nanosecond_over_fails(self):
        for ns, over in ((999_999, False), (1_000_000, False), (1_000_001, True)):
            with patch.object(cli.model, "estimate_ns", return_value=ns):
                result = cli.simulate(measurement(), cli.model.read_model(), 1)
            self.assertEqual(result["estimated_cpu_ms_ceil"], 1 + over)
            self.assertEqual(result["limit_ms"], 1)
            self.assertIs(result["simulated_over_limit"], over)

    def test_worker_projection_preserves_raw_estimate_and_inclusive_limit(self):
        # 1,024 instructions with zero pressure cross the projected limit here.
        for ns, over in ((1_291_719, False), (1_291_720, True)):
            with patch.object(cli.model, "estimate_ns", return_value=ns):
                result = cli.simulate(measurement(), cli.model.read_model(), 2)
            self.assertEqual(result["estimated_cpu_ns"], ns)
            self.assertFalse(result["simulated_over_limit"])
            projected = result["worker_projection"]
            self.assertEqual(projected["estimated_cpu_ns"], 2_000_000 + over)
            self.assertEqual(projected["estimated_cpu_ms_ceil"], 2 + over)
            self.assertIs(projected["simulated_over_limit"], over)

    def test_limit_is_a_positive_u64_decimal(self):
        for value in ("", "-1", "+1", "0", "１", "1.0", "1_2", str(1 << 64)):
            with self.subTest(value=value), self.assertRaises((ValueError, argparse.ArgumentTypeError)):
                cli.positive_ms(value)
        self.assertEqual(cli.positive_ms(str(2**64 - 1)), 2**64 - 1)

    def test_incompatible_measurement_never_gets_a_price(self):
        frozen = cli.model.read_model()
        row = measurement()
        del row["rep_locality"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            cli.simulate(row, frozen, None)
        row = measurement()
        row["activity"]["version"] = 1
        with self.assertRaisesRegex(ValueError, "incomplete"):
            cli.simulate(row, frozen, None)
        row = measurement()
        row["locality"]["serial_far"] = 1
        with self.assertRaisesRegex(ValueError, "far"):
            cli.simulate(row, frozen, None)


class Capture(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.core = root / "lib64/release/libdynamorio.so"
        args = self.args = SimpleNamespace(elf=root / "guest", client=root / "client", timer=root / "timer",
                                           drrun=root / "bin64/drrun", stdin=str(root / "in"),
                                           expected=root / "out", limit_ms=5)
        args.case = [(args.stdin, args.expected)]
        for tool in (args.drrun, self.core, args.client, args.timer):
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_bytes(tool.name.encode())
        header = bytearray(64)
        struct.pack_into("<7s9xHHI", header, 0, b"\x7fELF\x02\x01\x01", 3, 62, 1)
        args.elf.write_bytes(header)
        args.elf.chmod(0o700)
        Path(args.stdin).write_bytes(b"\x00abc\xff")
        args.expected.write_bytes(b"\x00XYZ\n")
        frozen = cli.model.read_model()
        frozen["engine"].update(core=cli.digest(self.core), drrun=cli.digest(args.drrun))
        self.enterContext(patch.object(cli.model, "read_model", return_value=frozen))
        self.enterContext(patch.object(cli.trial, "WRITEBACK", cli.digest(args.client)))
        self.enterContext(patch.object(cli.trial, "TIMER_BINARY", cli.digest(args.timer)))
        self.enterContext(patch.object(cli.trial, "timer_owner", return_value=nullcontext()))
        self.enterContext(patch.object(cli.os, "sched_getaffinity", return_value={4, 5}))
        self.pin = self.enterContext(patch.object(cli.os, "sched_setaffinity"))
        self.enterContext(patch.object(Path, "read_text", return_value="0"))
        self.measure = self.enterContext(patch.object(cli.benchmark, "measure", return_value=measurement()))

    def additional_elf(self, name):
        path = self.args.elf.with_name(name)
        path.write_bytes(self.args.elf.read_bytes() + name.encode())
        path.chmod(0o700)
        return path

    def test_single_live_run_with_binary_input(self):
        args = self.args
        with patch.object(cli.benchmark, "verified_prlimit", side_effect=AssertionError("unexpected helper")):
            result, = list(cli.run(args))
        case = cli.benchmark.Case(args.elf, b"\x00abc\xff", cli.benchmark.sha(b"\x00XYZ\n"))
        self.measure.assert_called_once_with("local", case, "v15", args.drrun, {"v15": args.client}, True,
                                             timer=args.timer, prlimit=None, include_usage=True, stdout_limit=5)
        self.assertEqual(self.pin.call_args_list, [call(0, {4}), call(0, {4, 5})])
        self.assertEqual(result["authority"], "diagnostic_only")
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertFalse(result["installation_matched"])
        self.assertEqual(result["sha256"]["stdin"], cli.benchmark.sha(case.stdin))
        self.assertEqual(result["sha256"]["stdout"], case.stdout_sha256)
        self.assertEqual(result["candidate"], cli.digest(args.client))
        self.assertEqual(result["metered"]["cpu_ns"], 2000)
        self.assertEqual(result["metered"]["launcher"], "child_timer")
        self.assertEqual(result["sha256"]["timer"], cli.digest(args.timer))
        self.assertIsNone(result["sha256"]["prlimit"])
        self.assertEqual(result["counters"]["instructions"], 1024)
        self.assertNotIn("cpu_ns", result["counters"])

    def test_long_and_empty_answers_only_allow_the_expected_size(self):
        other = self.args.expected.with_name("empty")
        other.write_bytes(b"")
        self.args.expected.write_bytes(bytes(2 << 20))
        self.args.case.append((self.args.stdin, other))
        self.assertEqual(len(list(cli.run(self.args))), 2)
        self.assertEqual([c.kwargs["stdout_limit"] for c in self.measure.call_args_list], [2 << 20, 1])

    def test_clients_report_their_own_identity_with_the_same_conversion(self):
        original, = cli.run(self.args)
        for name in ("INDEXED", "SHORT", "DISPATCH"):
            with self.subTest(client=name):
                self.args.client.write_bytes(name.encode())
                digest = cli.digest(self.args.client)
                with patch.object(cli.trial, name, digest):
                    result, = cli.run(self.args)
                self.assertNotEqual(original["candidate"], digest)
                self.assertEqual(result, dict(original, candidate=digest))
                with self.assertRaisesRegex(ValueError, "unexpected diagnostic client"):
                    cli.simulate(measurement(), cli.model.read_model(), None, candidate=digest)

    def test_reject_changed_tools_before_running(self):
        for tool in (self.args.drrun, self.core, self.args.client, self.args.timer):
            with self.subTest(tool=tool):
                original = tool.read_bytes()
                tool.write_bytes(original + b"!")
                with self.assertRaisesRegex(ValueError, "unexpected"):
                    list(cli.run(self.args))
                tool.write_bytes(original)
        self.measure.assert_not_called()

    def test_backport_keeps_prices_and_reports_the_measured_core(self):
        self.check_backport("BACKPORT_DISPATCH")

    def test_row_history_uses_the_same_backport_and_prices(self):
        self.assertNotEqual(cli.BACKPORT_WARM_ROWS, cli.BACKPORT_DISPATCH)
        self.check_backport("BACKPORT_WARM_ROWS")

    def test_signed_links_use_the_registered_core_and_manifest(self):
        self.assertNotIn(cli.BACKPORT_LOOP_ROWS, (cli.BACKPORT_DISPATCH, cli.BACKPORT_WARM_ROWS))
        self.check_backport("BACKPORT_LOOP_ROWS")

    def test_byte_cursor_client_uses_only_its_verified_backport(self):
        from . import trial_stride_pairs

        candidate = trial_stride_pairs.CLIENTS["plus"]
        cli.check_client(candidate)
        self.assertEqual(candidate, cli.BACKPORT_STRIDE)
        self.assertTrue(cli.uses_backport(candidate))
        with self.assertRaisesRegex(ValueError, "unexpected diagnostic client"):
            cli.check_client(candidate[:-1] + ("0" if candidate[-1] != "0" else "1"))
        self.check_backport("BACKPORT_STRIDE")

    def test_remapping_uses_the_same_engine_and_excludes_the_intermediate_build(self):
        from . import trial_remap_pairs as study

        self.assertEqual(study.CLIENTS, dict(base=cli.BACKPORT_STRIDE, plus=cli.BACKPORT_REMAP))
        cli.check_client(study.CLIENTS["plus"])
        self.assertTrue(cli.uses_backport(study.CLIENTS["plus"]))
        with self.assertRaisesRegex(ValueError, "unexpected diagnostic client"):
            cli.check_client(study.pilots.SPILL)
        self.check_backport("BACKPORT_REMAP")

    def test_checked_remapping_cannot_run_with_another_core_or_unverified_manifest(self):
        from . import trial_access_pilots as pilots

        self.assertEqual(pilots.PILOTS["guard"][2], dict(base=cli.BACKPORT_REMAP, plus=cli.BACKPORT_GUARD))
        cli.check_client(pilots.GUARD)
        with self.assertRaisesRegex(ValueError, "unexpected diagnostic client"):
            cli.check_client("0" + pilots.GUARD[1:])
        self.check_backport("BACKPORT_GUARD")

    def check_backport(self, identity):
        args = self.args
        before, = cli.run(args)
        original_core = self.core.read_bytes()
        self.core.write_bytes(b"backported release")
        marker = args.drrun.parent.parent / ".durante-runtime.json"
        marker.write_bytes(b"registered build")
        core = cli.digest(self.core)
        args.client.write_bytes(identity.encode())
        candidate = cli.digest(args.client)
        with (patch.object(cli, "BACKPORT_CORE", core),
              patch.object(cli, "BACKPORT_MANIFEST", cli.digest(marker)),
              patch.object(cli, identity, candidate)):
            args.case *= 2
            results = list(cli.run(args))
            self.assertNotEqual(cli.model.read_model()["engine"]["core"], core)
            before["sha256"]["core"] = core
            self.assertEqual(results, [dict(before, candidate=candidate)] * 2)

            self.measure.reset_mock()
            for path in (self.core, args.drrun, marker):
                with self.subTest(changed=path):
                    previous = path.read_bytes()
                    path.write_bytes(previous + b"!")
                    with self.assertRaisesRegex(ValueError, "unexpected DynamoRIO"):
                        list(cli.run(args))
                    path.write_bytes(previous)
            # A valid client for the other SDK must also fail.
            self.core.write_bytes(original_core)
            with self.assertRaisesRegex(ValueError, "unexpected DynamoRIO"):
                list(cli.run(args))
            self.core.write_bytes(b"backported release")
            args.client.write_bytes(b"client")
            with self.assertRaisesRegex(ValueError, "unexpected DynamoRIO"):
                list(cli.run(args))
            args.client.write_bytes(identity.encode())
            marker.unlink()
            with self.assertRaisesRegex(ValueError, "unexpected DynamoRIO"):
                list(cli.run(args))
            self.measure.assert_not_called()

    def test_reject_wrong_architecture_and_oversize_output(self):
        self.args.expected.write_bytes(bytes(cli.MAX_ANSWER + 1))
        with self.assertRaisesRegex(ValueError, "output"):
            list(cli.run(self.args))
        original = self.args.elf.read_bytes()
        for offset in (0, 4, 5, 16, 18):
            header = bytearray(original)
            header[offset] = 0
            with self.subTest(offset=offset):
                self.args.elf.write_bytes(header)
                with self.assertRaisesRegex(ValueError, "ELF"):
                    list(cli.run(self.args))
        self.measure.assert_not_called()

    def test_failed_measurement_restores_affinity_without_retry(self):
        self.args.timer = None
        self.measure.side_effect = ValueError("wrong stdout")
        with patch.object(cli.trial, "build_timer") as build, self.assertRaisesRegex(ValueError, "wrong stdout"):
            list(cli.run(self.args))
        build.assert_not_called()
        self.measure.assert_called_once()
        self.assertEqual(self.pin.call_args_list, [call(0, {4}), call(0, {4, 5})])

    def test_default_starts_every_guest_without_compiling_a_timer(self):
        args = self.args
        other = args.elf.parent / "other"
        other.write_bytes(b"second")
        args.case += [(str(other), args.expected), (args.stdin, args.expected)]
        args.timer = None
        with patch.object(cli.trial, "build_timer") as build, \
             patch.object(cli.benchmark, "verified_prlimit", return_value=None) as helper:
            results = list(cli.run(args))
        build.assert_not_called()
        helper.assert_called_once_with()
        self.assertEqual(self.measure.call_count, 3)
        for item, command in zip(results, self.measure.call_args_list, strict=True):
            self.assertIsNone(command.kwargs["timer"])
            self.assertIsNone(command.kwargs["prlimit"])
            self.assertTrue(command.kwargs["include_usage"])
            self.assertIsNone(item["sha256"]["timer"])
            self.assertIsNone(item["sha256"]["prlimit"])
            self.assertEqual(item["metered"]["launcher"], "direct")
        self.assertEqual([item["sha256"]["stdin"] for item in results],
                         [cli.benchmark.sha(data) for data in [b"\x00abc\xff", b"second", b"\x00abc\xff"]])
        self.assertEqual(self.pin.call_args_list, [call(0, {4}), call(0, {4, 5})])

    def test_verified_helper_only_changes_launch_metadata(self):
        args = self.args
        args.timer = None
        args.case *= 2
        with patch.object(cli.benchmark, "verified_prlimit", return_value=None):
            expected = list(cli.run(args))
        self.measure.reset_mock()
        path = Path("/usr/bin/prlimit")
        with patch.object(cli.benchmark, "verified_prlimit", return_value=path) as helper:
            actual = list(cli.run(args))
        helper.assert_called_once_with()
        self.assertEqual([c.kwargs["prlimit"] for c in self.measure.call_args_list], [path, path])
        for row in expected:
            row["sha256"]["prlimit"] = cli.benchmark.PRLIMIT_SHA256
        self.assertEqual(actual, expected)

    def test_also_elf_reuses_the_verified_tools_and_runs_every_case_in_order(self):
        args = self.args
        guests = [args.elf, self.additional_elf("second"), self.additional_elf("third")]
        other = args.elf.with_name("other.in")
        other.write_bytes(b"second input")
        empty = args.expected.with_name("empty")
        empty.write_bytes(b"")
        argv = ["trial_run", "--drrun", str(args.drrun), "--client", str(args.client),
                "--elf", str(guests[0]), "--also-elf", str(guests[1]), "--also-elf", str(guests[2]),
                "--case", args.stdin, str(args.expected), "--case", str(other), str(empty)]
        with (patch.object(cli.sys, "argv", argv), patch.object(cli.sys, "stdout", StringIO()) as output,
              patch.object(cli, "verified_core", wraps=cli.verified_core) as core,
              patch.object(cli.benchmark, "verified_prlimit", return_value=None) as helper):
            cli.main()
        cli.model.read_model.assert_called_once_with()
        core.assert_called_once()
        helper.assert_called_once_with()
        expected = [cli.benchmark.Case(elf, source.read_bytes(), cli.digest(answer))
                    for elf in guests for source, answer in [(Path(args.stdin), args.expected), (other, empty)]]
        self.assertEqual([c.args[1] for c in self.measure.call_args_list], expected)
        self.assertEqual([c.kwargs["stdout_limit"] for c in self.measure.call_args_list], [5, 1] * 3)
        hashes = [json.loads(line)["sha256"] for line in output.getvalue().splitlines()]
        self.assertEqual([(item["elf"], item["stdin"], item["stdout"]) for item in hashes],
                         [(cli.digest(case.binary), cli.benchmark.sha(case.stdin), case.stdout_sha256)
                          for case in expected])

    def test_invalid_last_elf_stops_before_any_guest_or_pool(self):
        args = self.args
        args.also_elf = [self.additional_elf("second"), self.additional_elf("third")]
        args.also_elf[-1].write_bytes(b"not an ELF")
        with patch.object(cli, "parallel") as pool:
            for args.jobs in (1, 2):
                with self.assertRaisesRegex(ValueError, "ELF"):
                    list(cli.run(args))
            pool.assert_not_called()
        self.measure.assert_not_called()

    def test_multiple_executables_reject_a_pipe_without_reading_it(self):
        args = self.args
        args.also_elf = [self.additional_elf("second")]
        args.case.append(("-", args.expected))
        for args.jobs in (1, 2):
            with patch.object(cli.sys, "stdin") as stdin, self.assertRaisesRegex(ValueError, "standard input"):
                list(cli.run(args))
            stdin.buffer.read.assert_not_called()
        self.measure.assert_not_called()

    def test_second_elf_is_pinned_before_the_first_guest_and_checked_after_its_own_run(self):
        args = self.args
        second = self.additional_elf("second")
        args.also_elf = [second]
        for guest, calls in ((args.elf, 1), (second, 2)):
            with self.subTest(changed_during=guest):
                self.measure.reset_mock()

                def change_second(_, case, *rest, **options):
                    if case.binary == guest:
                        second.write_bytes(second.read_bytes() + b"!")
                    return measurement()

                self.measure.side_effect = change_second
                results = cli.run(args)
                self.assertEqual(next(results)["sha256"]["elf"], cli.digest(args.elf))
                with self.assertRaisesRegex(ValueError, "executable changed"):
                    next(results)
                self.assertEqual(self.measure.call_count, calls)

    def test_stop_at_first_bad_result(self):
        self.args.case *= 3
        self.measure.side_effect = [measurement(), ValueError("wrong stdout"), measurement()]
        results = cli.run(self.args)
        self.assertEqual(next(results)["metered"]["cpu_ns"], 2000)
        with self.assertRaisesRegex(ValueError, "wrong stdout"):
            next(results)
        self.assertEqual(self.measure.call_count, 2)
        self.pin.assert_called_with(0, {4, 5})

    def test_no_second_consumption_of_standard_input(self):
        self.args.case = [("-", self.args.expected)] * 2
        with self.assertRaisesRegex(ValueError, "standard input"):
            list(cli.run(self.args))
        self.measure.assert_not_called()

    def test_target_changed_between_cases(self):
        self.args.case *= 2
        stream = cli.run(self.args)
        next(stream)
        self.args.elf.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "executable changed"):
            next(stream)
        self.measure.assert_called_once()

    def test_one_input_per_elf_can_run_concurrently_in_one_pool(self):
        args = self.args
        second = self.additional_elf("second")
        args.also_elf = [second]
        serial = list(cli.run(args))
        self.pin.reset_mock()
        parent = os.getpid()
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        def wait_for_second(_, case, *rest, **options):
            self.assertNotEqual(os.getpid(), parent)
            if case.binary == args.elf:
                self.assertTrue(select.select([reader], [], [], 5)[0])
                self.assertEqual(os.read(reader, 1), b"!")
            else:
                self.assertEqual(case.binary, second)
                os.write(writer, b"!")
            return measurement()

        args.jobs = 2
        self.measure.side_effect = wait_for_second
        with patch.object(cli, "parallel", wraps=cli.parallel) as pool:
            parallel = list(cli.run(args))
        pool.assert_called_once()
        self.pin.assert_not_called()
        self.assertEqual([row["cpu"] for row in parallel], [4, 5])
        self.assertEqual([dict(row, cpu=4) for row in parallel], serial)

    def test_multiple_jobs_preserve_input_order_and_use_the_next_free_cpu(self):
        args = self.args
        paths = [args.elf.with_name(f"input{i}") for i in range(4)]
        for i, path in enumerate(paths):
            path.write_bytes(bytes([i]))
        args.case = [(path, args.expected) for path in paths]
        serial = list(cli.run(args))
        self.pin.reset_mock()
        parent = os.getpid()
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        def finish_other_cpu_first(_, case, *rest, **options):
            i, = case.stdin
            self.assertNotEqual(os.getpid(), parent)
            self.pin.assert_called_with(0, {4 if i == 0 else 5})
            self.assertEqual(options["timer"], args.timer)
            if i == 0:
                self.assertTrue(select.select([reader], [], [], 5)[0])
                self.assertEqual(os.read(reader, 1), b"!")
            elif i == 3:
                # CPU 5 should run both remaining files, in order, while
                # CPU 4 is still working on the first. A static rotation
                # leaves the third file waiting for CPU 4.
                os.write(writer, b"!")
            return measurement()

        args.jobs = 32
        self.measure.side_effect = finish_other_cpu_first
        parallel = list(cli.run(args))
        self.pin.assert_not_called()
        self.assertEqual([row["cpu"] for row in parallel], [4, 5, 5, 5])
        self.assertEqual([dict(row, cpu=4) for row in parallel], serial)

    def test_parallel_failure_leaves_only_the_ordered_prefix_and_cleans_workers(self):
        args = self.args
        args.jobs, args.timer = 2, None
        bad = args.elf.with_name("bad")
        bad.write_bytes(b"bad")
        args.case = [args.case[0], (bad, args.expected), *args.case, ("-", args.expected)]
        parent = os.getpid()
        cleanup = args.elf.with_name("cleanup")
        started = args.elf.with_name("started")

        @contextmanager
        def own_children():
            self.assertNotEqual(os.getpid(), parent)
            with started.open("ab") as stream:
                stream.write(b"+")
            try:
                yield
            finally:
                with cleanup.open("ab") as stream:
                    stream.write(b"+")

        def measure(_, case, *rest, **options):
            self.assertIsNone(options["timer"])
            if case.stdin == b"bad":
                raise ValueError("wrong stdout")
            return measurement()

        self.measure.side_effect = measure
        with patch.object(cli.trial, "timer_owner", own_children), patch.object(cli.sys, "stdin") as stdin:
            stream = cli.run(args)
            self.assertEqual(next(stream)["metered"]["launcher"], "direct")
            with self.assertRaisesRegex(ValueError, "wrong stdout"):
                next(stream)
            stdin.buffer.read.assert_not_called()
        # Work submitted before the error was observed must finish cleanup.
        self.assertIn(started.read_bytes(), (b"++", b"+++"))
        self.assertEqual(cleanup.read_bytes(), started.read_bytes())
        self.pin.assert_not_called()

    def test_parallel_error_arrives_before_the_first_success_and_a_pipe(self):
        from concurrent.futures import wait

        args = self.args
        paths = [args.elf.with_name(f"input{i}") for i in range(3)]
        for i, path in enumerate(paths):
            path.write_bytes(bytes([i]))
        args.case = [(path, args.expected) for path in paths] + [("-", args.expected)]
        args.jobs = 2
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        def measure(_, case, *rest, **options):
            if case.stdin == b"\x00":
                self.assertTrue(select.select([reader], [], [], 5)[0])
                self.assertEqual(os.read(reader, 1), b"!")
            elif case.stdin == b"\x02":
                raise ValueError("third failed")
            return measurement()

        def release_after_failure(active, **options):
            done, pending = wait(active, **options)
            if any(f.exception() for f in done):
                # The parent has the error before the first case can finish.
                os.write(writer, b"!")
            return done, pending

        self.measure.side_effect = measure
        with patch("concurrent.futures.wait", release_after_failure), patch.object(cli.sys, "stdin") as stdin:
            stream = cli.run(args)
            for path in paths[:2]:
                self.assertEqual(next(stream)["sha256"]["stdin"], cli.digest(path))
            with self.assertRaisesRegex(ValueError, "third failed"):
                next(stream)
            stdin.buffer.read.assert_not_called()

    def test_parallel_stdin_is_read_once_by_the_parent(self):
        args = self.args
        args.jobs = 2
        args.case = [args.case[0], ("-", args.expected), *args.case]
        data = b"\x00stdin\xff"
        with patch.object(cli.sys, "stdin", TextIOWrapper(BytesIO(data))) as stdin:
            stream = cli.run(args)
            first = next(stream)
            self.assertEqual(stdin.buffer.tell(), 0)
            second, third = stream
            self.assertEqual(stdin.buffer.tell(), len(data))
        self.assertEqual(second["sha256"]["stdin"], cli.benchmark.sha(data))
        self.assertEqual(first, third)

    def test_invalid_answer_does_not_read_pipe_or_start_guest(self):
        args = self.args
        args.case = [("-", args.expected), *args.case]
        args.expected.write_bytes(bytes(cli.MAX_ANSWER + 1))
        for args.jobs in (1, 2):
            with patch.object(cli.sys, "stdin") as stdin, self.assertRaisesRegex(ValueError, "output"):
                list(cli.run(args))
            stdin.buffer.read.assert_not_called()
        self.measure.assert_not_called()

    def test_parallel_rechecks_binary_when_reusing_a_cpu(self):
        args = self.args
        args.jobs = 2
        # Up to two rounds can already be queued when the first
        # result arrives. Leave another full round for the new ELF.
        args.case *= 3 * args.jobs
        stream = cli.run(args)
        next(stream)
        next(stream)
        args.elf.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "executable changed"):
            list(stream)

    def test_parallel_request_with_one_case_or_one_cpu_stays_serial(self):
        args = self.args
        args.jobs = 8
        with patch.object(cli, "parallel") as pool:
            self.assertEqual(len(list(cli.run(args))), 1)
            args.case *= 3
            with patch.object(cli.os, "sched_getaffinity", return_value={7}):
                self.assertEqual([item["cpu"] for item in cli.run(args)], [7] * 3)
            pool.assert_not_called()

    def test_bad_job_count_rejected(self):
        self.args.case *= 2
        for value in (0, -1, True, 1.5):
            self.args.jobs = value
            with self.assertRaisesRegex(ValueError, "job count"):
                list(cli.run(self.args))
        self.measure.assert_not_called()
