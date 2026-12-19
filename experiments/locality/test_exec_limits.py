"""Direct launchers preserve process identity, resource limits and capture bounds."""
import json
import os
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import benchmark, trial_meter
from experiments import overhead


class LauncherSelection(TestCase):
    def test_long_wall_timer_preserves_cpu_and_other_child_limits(self):
        code = ("import resource as r,json;print(json.dumps([r.getrlimit(k) for k in "
                "(r.RLIMIT_CPU,r.RLIMIT_AS,r.RLIMIT_FSIZE,r.RLIMIT_CORE)]))")
        cmd = [sys.executable, "-I", "-BS", "-c", code]
        with TemporaryDirectory() as tmp, trial_meter.timer_owner():
            for seconds in (5, 60):
                root = Path(tmp) / str(seconds)
                root.mkdir()
                timer = trial_meter.build_timer(root, seconds=seconds)
                fields = trial_meter.timer_fields(seconds)
                self.assertEqual(benchmark.sha(timer.read_bytes()), fields["timer"])
                result = overhead.run_sample(timer, root / "usage", cmd, seconds)
                self.assertEqual(result["exit_code"], 0)
                self.assertEqual(json.loads(result["stdout"]), [[v, v] for v in (6, 1 << 30, 1 << 20, 0)])
                case = benchmark.Case(Path("/bin/true"), b"", benchmark.sha(b""))
                row = benchmark.measure("control", case, "native", None, {}, False,
                                        timeout=seconds, timer=timer)
                self.assertEqual(row["cpu_ns"], (row["user_us"] + row["system_us"]) * 1000)
            self.assertNotIn("wall_timeout_ms", trial_meter.timer_fields(5))
            self.assertEqual(trial_meter.timer_fields(60)["wall_timeout_ms"], 60000)
            with self.assertRaises(ValueError):
                trial_meter.build_timer(Path(tmp), seconds=10)

    def test_long_wait_requires_the_registered_timer(self):
        with TemporaryDirectory() as tmp, patch.object(overhead, "run_sample") as start:
            timer = Path(tmp) / "timer"
            timer.write_bytes(b"unregistered")
            for seconds in (6, 60, 61):
                with self.assertRaisesRegex(ValueError, "child timer"):
                    benchmark.measure("unused", None, "native", None, {}, False, timer=timer, timeout=seconds)
            start.assert_not_called()

    def test_check_one_executable_once_and_fail_closed(self):
        self.addCleanup(benchmark.verified_prlimit.cache_clear)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "prlimit"
            with patch.object(benchmark, "PRLIMIT", path):
                benchmark.verified_prlimit.cache_clear()
                self.assertIsNone(benchmark.verified_prlimit())
                path.write_bytes(b"unknown")
                path.chmod(0o700)
                benchmark.verified_prlimit.cache_clear()
                self.assertIsNone(benchmark.verified_prlimit())
                with self.assertRaisesRegex(ValueError, "unexpected prlimit"):
                    benchmark._direct(["unused"], 5, prlimit=path)
                with patch.object(benchmark, "PRLIMIT_SHA256", benchmark.sha(path.read_bytes())), \
                     patch.object(Path, "read_bytes", return_value=b"unknown") as read:
                    benchmark.verified_prlimit.cache_clear()
                    self.assertEqual(benchmark.verified_prlimit(), path)
                    self.assertEqual(benchmark.verified_prlimit(), path)
                    read.assert_called_once_with()

    def test_invalid_launcher_and_timer_conflict(self):
        with patch.object(overhead, "_run_child") as start:
            with self.assertRaisesRegex(ValueError, "unexpected prlimit"):
                benchmark._direct(["unused"], 5, prlimit=Path("prlimit"))
            with self.assertRaisesRegex(ValueError, "timer"):
                benchmark.measure("unused", None, "native", None, {}, False, timer=Path("timer"),
                                  prlimit=benchmark.PRLIMIT)
            start.assert_not_called()

    def test_legacy_and_verified_direct_calls_use_different_setup_paths(self):
        path = benchmark.PRLIMIT
        with patch.object(benchmark, "verified_prlimit", return_value=path), \
             patch.object(overhead, "_run_child") as start:
            benchmark._direct(["program"], timeout=2.25)
            self.assertEqual(start.call_args.args[0], ["program"])
            self.assertTrue(callable(start.call_args.kwargs["before_exec"]))
            benchmark._direct(["program", "--arg"], timeout=2.25, prlimit=path)
            self.assertEqual(start.call_args.args[0],
                             [path, "--core=0", "--fsize=1048576", "--as=1073741824", "--cpu=4",
                              "--", "program", "--arg"])
            self.assertIsNone(start.call_args.kwargs["before_exec"])


@skipUnless(benchmark.verified_prlimit(), "registered local prlimit required")
class DirectExec(TestCase):
    def test_same_limits_input_session_pid_and_wait4(self):
        command = [sys.executable, "-I", "-S", "-c", """
import json, os, resource as r, sys
limits = [r.getrlimit(k) for k in (r.RLIMIT_CORE, r.RLIMIT_FSIZE, r.RLIMIT_AS, r.RLIMIT_CPU)]
print(json.dumps([os.getpid(), os.getpgrp(), os.getsid(0), limits, sys.stdin.buffer.read().hex()]))
"""]
        for launcher in (None, benchmark.PRLIMIT):
            with TemporaryFile() as stdin:
                stdin.write(b"\0abc\xff")
                stdin.seek(0)
                row = benchmark._direct(command, timeout=2.25, stdin=stdin, prlimit=launcher)
            self.assertIsNone(overhead.process_error(row))
            self.assertEqual(json.loads(row["stdout"]), [row["pid"], row["pid"], row["pid"],
                             [[0, 0], [1 << 20] * 2, [1 << 30] * 2, [4, 4]], "00616263ff"])
            self.assertGreater(row["metrics"]["cpu_seconds"], 0)
            with self.assertRaises(ChildProcessError):
                os.waitpid(row["pid"], os.WNOHANG)

    def test_both_stream_limits_and_failed_exec(self):
        with self.assertRaisesRegex(ValueError, "stdout capture"):
            benchmark._direct(["unused"], 5, stdout_limit=0, prlimit=benchmark.PRLIMIT)
        for stream, size, cap in (("stdout", 9, 8), ("stderr", overhead.MAX_CAPTURE + 1, overhead.MAX_CAPTURE)):
            command = [sys.executable, "-I", "-S", "-c", f"import sys; sys.{stream}.write('x'*{size})"]
            row = benchmark._direct(command, 5, stdout_limit=8, prlimit=benchmark.PRLIMIT)
            self.assertTrue(row["reaped"])
            self.assertIn("capture limit", overhead.process_error(row))
            self.assertEqual(row[stream], b"x" * cap)
        for argv in ([sys.executable, "-I", "-S", "-c", "raise SystemExit(17)"],
                     ["/definitely/nonexistent/durante-overhead-fixture"]):
            row = benchmark._direct(argv, 5, prlimit=benchmark.PRLIMIT)
            self.assertIn("unexpected exit", overhead.process_error(row))
            self.assertTrue(row["reaped"])
            if argv[0] == sys.executable:
                self.assertEqual(row["exit_code"], 17)

    def test_group_with_open_pipe_is_reaped_on_timeout(self):
        command = [sys.executable, "-I", "-S", "-c", """
import os, time
pid = os.fork()
if pid:
    print(pid, flush=True)
    os._exit(0)
time.sleep(4)
os._exit(17)
"""]
        with trial_meter.timer_owner():
            row = benchmark._direct(command, timeout=0.5, prlimit=benchmark.PRLIMIT)
            self.assertIn("wall timeout", overhead.process_error(row))
            self.assertTrue(row["reaped"])
            self.assertEqual(row["exit_code"], 0)
            _, status = os.waitpid(int(row["stdout"]), 0)
            self.assertEqual(os.waitstatus_to_exitcode(status), -signal.SIGKILL)

    def test_measure_forwards_launcher_and_checks_output(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "echo"
            path.write_text("#!/bin/sh\ncat\n")
            path.chmod(0o700)
            case = benchmark.Case(path, b"abc", benchmark.sha(b"abc"))
            with patch.object(overhead, "_run_child", wraps=overhead._run_child) as start:
                row = benchmark.measure("echo", case, "native", None, {}, False, prlimit=benchmark.PRLIMIT,
                                        stdout_limit=3, include_usage=True)
                self.assertEqual(start.call_args.args[0][0], benchmark.PRLIMIT)
                self.assertEqual(row["cpu_ns"], 1000 * (row["user_us"] + row["system_us"]))
            with self.assertRaisesRegex(ValueError, "wrong stdout"):
                benchmark.measure("echo", case._replace(stdin=b"bad"), "native", None, {}, False,
                                  prlimit=benchmark.PRLIMIT)
            with self.assertRaisesRegex(ValueError, "capture limit"):
                benchmark.measure("echo", case, "native", None, {}, False, prlimit=benchmark.PRLIMIT, stdout_limit=2)
