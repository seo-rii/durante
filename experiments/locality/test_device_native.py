"""Synthetic direct-execution receipts. No compilers or solvers are launched."""
from collections import Counter, defaultdict
from io import BytesIO
from itertools import pairwise, permutations
from unittest import TestCase, mock

from experiments.locality import device_native as study


def synthetic(cpu):
    specs = study.device.registered()
    order = study.schedule(specs, cpu)
    rows = []
    for pos, index in enumerate(order):
        # Consecutive rounds tie. Each row still represents a separate launch.
        user = (1 + pos // 512) * 1000
        rows.append(dict(study.identity(pos, index, specs[index]), pid=100 + pos, peak_rss_kib=77,
                         minor_faults=10, major_faults=0, user_ns=user, system_ns=2000,
                         cpu_ns=user + 2000, wall_ns=50_000 + pos))
    return dict(meta=study.metadata(cpu, order, "test host", "kernel", 2), rows=rows)


class NativeDesign(TestCase):
    def test_timer_digest_applies_only_to_the_reviewed_sources(self):
        data = synthetic(0)
        self.assertEqual(data["meta"]["timer_sha256"], study.TIMER_WRAPPER)
        current = study.validate(data)
        for digest in (study.DIRECT_TIMER, study.WITH_TIMER_INPUT, study.PRIOR_WRAPPER, study.FIXED_CAPTURE):
            data["meta"]["timer_sha256"] = digest
            self.assertEqual(study.validate(data), current)
            with mock.patch.object(study, "TIMER_WRAPPER", "0" * 64), self.assertRaisesRegex(ValueError, "contract"):
                study.validate(data)
        data["meta"]["timer_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "contract"):
            study.validate(data)

    def test_every_position_and_ordered_predecessor_at_both_levels(self):
        specs = study.device.registered()
        forward = study.schedule(specs, 0)
        reverse = study.schedule(specs, 2)
        self.assertEqual(reverse, forward[::-1])
        for order in (forward, reverse):
            self.assertEqual(len(order), 4096)
            groups = defaultdict(list)
            for i in range(0, len(order), 256):
                self.assertCountEqual(order[i:i + 256], range(256))
                outer = []
                for j in range(i, i + 256, 16):
                    block = [specs[k] for k in order[j:j + 16]]
                    key, = {(s["problem"], s["seed"]) for s in block}
                    outer.append(key)
                    groups[key].append([(s["level"], s["variant"], s["method"]) for s in block])
                groups["outer"].append(outer)
            self.assertEqual(len(groups), 17)
            for rows in groups.values():
                for position in zip(*rows, strict=True):
                    self.assertEqual(len(set(position)), 16)
                self.assertEqual(Counter(pair for row in rows for pair in pairwise(row)),
                                 Counter(permutations(rows[0], 2)))

    def test_reject_wrong_cpu_duplicate_method_or_incomplete_design(self):
        specs = study.device.registered()
        for rows, cpu in ((specs, 1), (specs, False), (specs[:-1], 0), ([specs[1], *specs[1:]], 2)):
            with self.subTest(cpu=cpu), self.assertRaises(ValueError):
                study.schedule(rows, cpu)

    def test_coverage_order_and_tied_wait4_times_survive_both_schedules(self):
        specs = study.device.registered()
        for cpu in study.CPUS:
            rows = study.validate(synthetic(cpu))
            self.assertEqual([r["spec"] for r in rows], specs)
            self.assertEqual([r["case"] for r in rows], [s["case"] for s in specs])
            self.assertTrue(all(r["references"] == [(3 + i // 2) * 1000 for i in range(16)] for r in rows))

    def test_reject_metadata_drift_reordering_wrong_files_and_invalid_accounting(self):
        data = synthetic(2)
        for change in (dict(cpu=0), dict(reverse=1), dict(rounds=15), dict(aslr_disabled=True),
                       dict(randomize_va_space=0), dict(affinity=[2.0]), dict(sources={}), dict(timer_sha256=""),
                       dict(registration=""), dict(schedule_sha256=""), dict(child_env={})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.validate(dict(data, meta=data["meta"] | change))
        rows = data["rows"]
        for change in (dict(index=True), dict(round=2), dict(case="other"), dict(binary_sha256=""),
                       dict(input_sha256=""), dict(stdout_sha256=""), dict(stderr="error"), dict(exit_code=1),
                       dict(reaped=False), dict(timed_out=True), dict(user_ns=2000), dict(cpu_ns=3000.0),
                       dict(user_ns=999, system_ns=2001), dict(pid=0), dict(minor_faults=-1), dict(wall_ns=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.validate(dict(data, rows=[rows[0] | change, *rows[1:]]))
        for changed in ([rows[1], rows[0], *rows[2:]], rows[:-1], rows + rows[:1]):
            with self.assertRaises(ValueError):
                study.validate(dict(data, rows=changed))


class NativeCapture(TestCase):
    def test_verify_solver_and_generator_before_timing(self):
        binary, root, module = mock.Mock(), mock.MagicMock(), mock.Mock()
        binary.read_bytes.return_value = b"elf"
        root.__truediv__.return_value.stat.return_value.st_size = 4
        module.make.return_value = b"text"
        spec = dict(study.device.registered()[0], language="CPP20", method=0, input_bytes=4,
                    input_sha256=study.benchmark.sha(b"text"), binary_sha256=study.benchmark.sha(b"elf"))
        with mock.patch.object(study.device, "build", return_value={("CPP20", 0): binary}), \
                mock.patch.dict(study.device.STANDARD.languages, CPP20=module):
            study.files(root, [spec])
            root.__truediv__.return_value.write_bytes.assert_called_once_with(b"text")
            for change in (dict(binary_sha256="other"), dict(input_sha256="other"), dict(input_bytes=3)):
                with self.assertRaises(ValueError):
                    study.files(root, [spec | change])

    def test_native_only_with_fresh_file_and_unmodified_wait4_boundary(self):
        spec = study.device.registered()[0]
        source = mock.Mock()
        source.open.side_effect = lambda mode: BytesIO(b"same stdin")
        measured = dict(exit_code=0, reaped=True, timed_out=False, error=None, output_limit=False,
                        stderr=b"", stdout=f"{spec['output']}\n".encode(), pid=37,
                        metrics=dict(user_seconds=.001, system_seconds=.002, cpu_seconds=.003, wall_seconds=.1,
                                     peak_rss_kib=90, minor_faults=12, major_faults=0))

        def timed(argv, *, timeout, stdin, page_faults):
            self.assertEqual(argv, ["solver"])
            self.assertEqual(stdin.read(), b"same stdin")
            self.assertTrue(page_faults)
            return measured.copy()

        with mock.patch.object(study.benchmark.overhead, "run_timed", side_effect=timed):
            for i in range(2):
                row = study.measure(i, 0, spec, "solver", source)
                self.assertEqual((row["cpu_ns"], row["wall_ns"]), (3_000_000, 100_000_000))
            for change in (dict(exit_code=1), dict(stderr=b"oops"), dict(timed_out=True), dict(stdout=b"wrong")):
                with mock.patch.dict(measured, change), self.assertRaises(ValueError):
                    study.measure(0, 0, spec, "solver", source)
