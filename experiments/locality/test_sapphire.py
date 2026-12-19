"""Synthetic receipt, matching and common prediction checks for two CPUs."""
import json
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import sapphire
from experiments.locality.archive_panel import digest


def sample(name, milan, sapphire_ns):
    return dict(panel="long", problem="p", language="CPP20", case=name, request_sha256=name + "-request",
                binary_sha256="elf", source_sha256="source", input_sha256=name + "-input",
                gce_samples_ns=[milan] * 7, sapphire_samples_ns=[sapphire_ns] * 7)


class Sapphire(TestCase):
    def test_common_integer_estimate_includes_ties_but_excludes_fractional_intersections(self):
        row = sample("a", 100, 150)
        for ns in (119, 120, 121):
            result = sapphire.paired([row], [ns])
            self.assertEqual(result["incompatible_20pct"], 0)
            self.assertEqual(result["both_within_20pct"], int(ns == 120))
        # The 30% bands touch at 9.1 ns. Scaling by ten makes the tie representable.
        rows = [sample("b", 13, 7), sample("c", 130, 70), sample("d", 100, 200)]
        result = sapphire.paired(rows, [9, 91, 150])
        self.assertEqual(result["incompatible_20pct"], 3)
        self.assertEqual(result["incompatible_30pct"], 2)
        self.assertEqual(result["both_within_30pct"], 1)

    def test_separation_requires_a_legal_integer_limit_and_every_run(self):
        split = sample("a", 3_000_000, 5_000_000)
        split["gce_samples_ns"][0] = 5_000_000
        rows = [split, sample("b", 3_000_000, 3_000_001), sample("c", 3_000_002, 3_000_001),
                sample("d", 6_000_000, 4_000_000), sample("e", 4_000_000, 8_000_000)]
        self.assertEqual(sapphire.paired(rows, [1] * 5)["separable_limits"],
                         dict(n=3, milan_faster=2, sapphire_faster=1))

    def test_full_prediction_order_survives_panel_selection_and_both_hosts_share_it(self):
        a, b = sample("a", 100, 150), sample("b", 200, 250)
        data = dict(rows=[a, b])
        rows = [dict(panel="fresh"), b, dict(panel="atlas"), a]
        estimates = [999, 220, 999, 120]

        def inputs(panel, predictions):
            return [(r["case"], r["gce_samples_ns"][0], ns)
                    for r, ns in zip(panel, predictions, strict=True)]

        with patch.object(sapphire, "REFERENCE", sapphire.model.fingerprint(data)), \
                patch.object(sapphire.peer, "compare", side_effect=inputs):
            result = sapphire.score(data, rows, estimates)
            self.assertEqual(result["milan"], [("b", 200, 220), ("a", 100, 120)])
            self.assertEqual(result["sapphire"], [("b", 250, 220), ("a", 150, 120)])
            self.assertEqual(result["milan_as_sapphire"], [("b", 250, 200), ("a", 150, 100)])
            self.assertEqual(result["paired"]["both_within_20pct"], 2)
            for change in (dict(input_sha256="other"), dict(binary_sha256="other"), dict(request_sha256="other"),
                           dict(gce_samples_ns=[99] * 7), dict(case="b"), dict(panel="fresh")):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    sapphire.score(data, [*rows[:-1], a | change], estimates)
            with self.assertRaises(ValueError):
                sapphire.score(data, rows, estimates[:-1])
            with self.assertRaises(ValueError):
                sapphire.score(dict(rows=[a, dict(b, sapphire_samples_ns=[0] * 7)]), rows, estimates)

    def test_verify_chunked_output_and_waited_child_accounting(self):
        cpu = dict(selected_source="wait_rusage", process_clock_baseline_ns=0, process_clock_peak_ns=1,
                   wait_user_ns=1_000_000, wait_system_ns=3, rusage_baseline_ns=2, wait_target_ns=1_000_001)
        result = dict(status="Accepted", verdict_source="stdout", exit_code=0, cpu_accounting=cpu,
                      cpu_time_ns=1_000_001, cpu_time_ms=2)
        spec = dict(expected_sha256=digest(b"42\n"))

        def check(reply, ordinal=1):
            body = "".join("event: log\ndata: " + json.dumps(dict(stream="stdout", chunk=text)) + "\n\n"
                           for text in ("4", "2\n"))
            body += "event: result\ndata: " + json.dumps(reply) + "\n\n"
            trial = dict(spec, ordinal=1, case="a", sse_sha256=digest(body.encode()), sse_bytes=len(body),
                         stdout_bytes=3, stdout_sha256=spec["expected_sha256"], cpu_ns=1_000_001,
                         accounting=cpu, **cpu)
            sapphire.receipt(trial, dict(ordinal=ordinal, response_body=body), spec)

        check(result)
        for change in (dict(cpu_time_ms=1), dict(work_measurement={}), dict(stdout="43\n"),
                       dict(cpu_time_sampling={}), dict(cpu_accounting=dict(cpu, wait_user_ns=999_999))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(result | change)
        with self.assertRaises(ValueError):
            check(result, ordinal=2)
