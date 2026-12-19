"""Offline checks for the native helper requests, schedule and third radix boot."""
from copy import deepcopy
from io import BytesIO
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import milan_transfer as study
from experiments.locality.archive_panel import digest
from experiments.locality.contest import AC, WA


class MilanTransfer(TestCase):
    def test_frozen_measurements(self):
        self.assertEqual(study.model.fingerprint(study.revision.read(study.ARCHIVE)),
                         "525b3e15cf541ca503844da743df87e2d174dd9de287208ce69a6b1ea85ef9ae")

    def test_archive_requires_the_original_bytes_and_unique_digests(self):
        def read(entries):
            raw = BytesIO()
            with tarfile.open(fileobj=raw, mode="w:xz", preset=0) as tar:
                for key, data in entries:
                    item = tarfile.TarInfo(key)
                    item.size = len(data)
                    tar.addfile(item, BytesIO(data))
            with mock.patch.object(study, "ARTIFACTS", digest(raw.getvalue())):
                with mock.patch.object(study.deadline, "read", return_value=raw.getvalue()):
                    return study.artifacts(None)

        files = [(digest(x), x) for x in (b"first", b"second")]
        self.assertEqual(read(files), dict(files))
        for bad in (files + files[:1], files + [(digest(b"old"), b"other")]):
            with self.assertRaises(ValueError):
                read(bad)

    def test_request_uses_the_oracle_even_for_wrong_answer(self):
        spec = dict(language="CPP20", stdin="1\n", expected_stdout="2\n", solver_stdout="3\n",
                    problem="inversions", limit_ms=2000)
        body = (b'{"binaries":[{"data_b64":"ZWxm","mode":"exec","name":"Main"}],"emit_logs":true,'
                b'"expected_stdout":"2\\n","lang":"CPP20","limits":'
                b'{"memory_mb":768,"time_ms":2000,"wall_time_ms":5000},'
                b'"problem_id":"inversions","stdin":"1\\n"}')
        self.assertEqual(study.request_sha(spec, b"elf"), digest(body))
        self.assertNotEqual(study.request_sha(dict(spec, expected_stdout="3\n"), b"elf"), digest(body))

    def test_seven_rotations_require_matching_cpu_and_verdict_receipts(self):
        names = [*study.FRESH, "python", "pypy", *study.RADIX]
        cases = {n: dict(correct=n != names[-1], body_sha256=n, solver_stdout="3\n" if n == names[-1] else "2\n",
                         limit_ms=2000) for n in names}
        schedule, trials = [], []
        for i in range(49):
            rep = i // 7
            name = names[(i + rep) % 7]
            schedule.append([name, rep])
            ns = 30_000_000 + rep * 1000
            account = dict(wait_target_ns=ns, wait_user_ns=ns, wait_system_ns=40, rusage_baseline_ns=40,
                           process_clock_peak_ns=ns - 1, selected_source="wait_rusage")
            result = dict(cpu_time_ns=ns, cpu_time_ms=(ns + 999999) // 1000000, cpu_accounting=account,
                          exit_code=0, verdict_source="stdout", status=AC)
            if name == names[-1]:
                result.update(status=WA, stdout="3\n")
            trials.append(dict(case=name, ordinal=i + 1, rep=rep, body_sha256=name, native=result))
        expected = [30_000_000 + 1000 * i for i in range(7)]
        self.assertEqual(study.samples(cases, schedule, trials), dict.fromkeys(names, expected))
        for field, bad in (("rep", 1), ("ordinal", 0), ("body_sha256", "other"), ("case", names[-1]),
                           ("cpu_time_ns", 1), ("status", WA), ("stdout", "wrong"), ("stdout_truncated", True),
                           ("work_measurement_shadow", {}), ("wait_user_ns", 1), ("selected_source", "process_clock")):
            changed = deepcopy(trials)
            row = changed[0]
            target = row if field in row else row["native"]
            if field in target.get("cpu_accounting", {}):
                target = target["cpu_accounting"]
            target[field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.samples(cases, schedule, changed)
        for plan, rows in ((schedule[::-1], trials[::-1]), (schedule, trials[:-1])):
            with self.assertRaises(ValueError):
                study.samples(cases, plan, rows)

    def test_repeated_radix_order_output_and_times_are_bound_separately(self):
        original = study.revision.read(study.radix_holdout.ARCHIVE)["reference"]
        times = [[80175000, 79313000, 87505000, 80578000, 79640000, 80384000, 80258000],
                 [81866000, 81737000, 81651000, 81433000, 82119000, 82410000, 81447000]]
        packets = {key: (dict(r, gce_samples_ns=t), b"", b"") for key, r, t in zip(study.RADIX, original, times)}
        with mock.patch.object(study, "registrations", return_value=packets):
            self.assertEqual(study.radix_samples(None), times)
        for field in ("solver", "binary_sha256", "stdin", "oracle", "output", "gce_samples_ns"):
            altered = deepcopy(packets)
            altered[study.RADIX[1]][0][field] = "changed"
            with mock.patch.object(study, "registrations", return_value=altered):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    study.radix_samples(None)

    def test_only_new_inputs_to_known_solvers_count(self):
        rows = [dict(case=k, binary_sha256=f"elf{i}", input_sha256=f"input{i}", gce_samples_ns=[20_000_000] * 7)
                for i, k in enumerate(study.FRESH)]
        packets = {r["case"]: (r, b"elf", r["input_sha256"].encode()) for r in rows}
        known = {(r["binary_sha256"], "previous") for r in rows}
        self.enterContext(mock.patch.object(study, "registrations", return_value=packets))
        self.enterContext(mock.patch.object(study, "REFERENCE", study.model.fingerprint(rows)))
        with mock.patch.object(study.order_holdout, "prior_pairs", return_value=known):
            self.assertEqual(study.references(None), rows)
            restored = list(study.inputs(rows, SimpleNamespace(sources=None)))
            self.assertEqual(restored, list(packets.values()))
        for previous in (known | {("other", "input0")}, known - {("elf0", "previous")}):
            with mock.patch.object(study.order_holdout, "prior_pairs", return_value=previous):
                with self.assertRaisesRegex(ValueError, "new inputs"):
                    study.references(None)
        limits = study.comparisons(rows, [17_000_000, 20_000_000, 23_000_000])["hypothetical_10pct_limits"]
        self.assertEqual(limits, dict(stable_inputs=3, false_pass=1, false_timeout=1, both_correct=1))

    def test_changed_pins_fail_before_reconstruction(self):
        with self.assertRaisesRegex(ValueError, "different Milan transfer inputs"):
            next(study.inputs([], None))
        with mock.patch.object(study.deadline, "read", return_value=b"changed"):
            with self.assertRaisesRegex(ValueError, "different Milan evidence"):
                study.recover(None)
