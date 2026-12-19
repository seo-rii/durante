"""Exercise the native holdout checks without a checkout of Aonohako."""
import base64
import json
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import component_holdout as study


class Evidence(TestCase):
    def test_compiler_terminal_is_bound_to_its_elf(self):
        elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)
        artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(elf).decode())
        files = {"Main": study.digest(elf)}

        def response(status="OK", count=1):
            data = json.dumps(dict(status=status, artifacts=[artifact]))
            body = "event: progress\ndata: {}\n\n" + f"event: result\ndata: {data}\n\n" * count
            return dict(response_body=body, response_sha256=study.digest(body.encode()))

        self.assertEqual(study.executable(response(), files), ([artifact], elf))
        for journal, expected in ((response("Error"), files), (response(count=2), files),
                                  (dict(response(), response_sha256="wrong"), files), (response(), {"Main": "wrong"})):
            with self.assertRaises(ValueError):
                study.executable(journal, expected)

    def test_completed_ordinary_cpu_and_request_binding(self):
        expected = dict(case="lite", ordinal=1, rep=1, worker_nonce="worker", boot_id="boot",
                        artifacts={"Main": "elf"}, request_sha256="input", stdout_sha256="answer", stdout_bytes=3)
        times = dict(selected_source="wait_rusage", wait_user_ns=81, wait_system_ns=19, rusage_baseline_ns=40)
        audit = dict(times, wait_target_ns=60)
        trial = dict(expected, **times, accounting=audit, cpu_ns=60, mode="ordinary", valid=True,
                     status="Accepted", exit_code=0, verdict_source="stdout", stdout_truncated=None,
                     stderr_truncated=None, stderr_bytes=0, stderr_sha256=study.digest(b""))
        self.assertEqual(study.receipt(trial, expected), 60)
        for key, value in dict(case="full", rep=True, ordinal=2, worker_nonce="peer", boot_id="other",
                               artifacts={"Main": "other"}, request_sha256="other", stdout_sha256="other",
                               mode="observed", status="Time Limit Exceeded", exit_code=False, valid=False,
                               stdout_truncated=True, stderr_bytes=1, cpu_ns=100, selected_source="process_clock",
                               wait_user_ns=82).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.receipt(dict(trial, **{key: value}), expected)
        # Two matching CPU fields can both include the helper's baseline by mistake.
        for cpu, changed in ((100, dict(audit, wait_target_ns=100)), (60, dict(audit, wait_system_ns=20)),
                             (60, dict(audit, selected_source="process_clock"))):
            with self.assertRaises(ValueError):
                study.receipt(dict(trial, cpu_ns=cpu, accounting=changed), expected)

    def test_reuse_excludes_only_the_same_program_input_pair(self):
        row = dict(binary_sha256="elf", input_sha256="stdin")
        packets = [(row, b"elf", b"stdin")]
        prior = {("elf", "different"), ("different", "stdin")}
        with mock.patch.object(study, "recover", return_value=packets), \
                mock.patch.object(study, "prior_pairs", return_value=prior):
            self.assertEqual(study.references(None), [row])
            with self.assertRaises(ValueError):
                list(study.inputs([dict(row, input_sha256="different")], SimpleNamespace(sources=None)))
            prior.add(("elf", "stdin"))
            with self.assertRaises(ValueError):
                study.references(None)


class Comparisons(TestCase):
    def test_same_input_pairs_ties_and_touching_ranges(self):
        def sample(language, stdin, *values):
            return dict(problem="dijkstra_heap", input_sha256=stdin, language=language, gce_samples_ns=values)

        rows = [sample("RUST2024", "a", 3, 4, 5), sample("CPP20", "b", 4, 5, 6),
                sample("CPP20", "a", 1, 2, 3), sample("RUST2024", "b", 1, 2, 3)]
        self.assertEqual(study.comparisons(rows, [4, 2, 2, 2]),
                         dict(pairs=2, correct=1, predicted_ties=1, stable=1, stable_correct=0))
        self.assertEqual(study.comparisons(rows, [1, 5, 2, 2]),
                         dict(pairs=2, correct=1, predicted_ties=0, stable=1, stable_correct=1))
        for cases in (rows[:-1], rows + [rows[0]]):
            with self.assertRaises(ValueError):
                study.comparisons(cases, [1] * len(cases))
        with self.assertRaises(ValueError):
            study.comparisons(rows, [1])
