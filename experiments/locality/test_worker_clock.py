"""Exact arithmetic at the boundary between counter prices and worker time."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import ceil
import os
import subprocess
from unittest import TestCase, skipUnless

from . import worker_clock as clock


class WorkerClock(TestCase):
    def setUp(self):
        self.prices = dict(instructions=19, pressure_x128=5, excess_x4=7)
        self.frozen = dict(prices=self.prices, ticks_per_ns=10**9)
        self.work = dict(instructions=100, blocks=3, branch_pairs=2, pressure_x128=7, excess_x4=1)

    def test_integer_split_with_no_sampled_load_delay(self):
        self.assertEqual(clock.contributions(self.work, self.prices), (1900, 42, 28))
        work = dict(self.work, excess_x4=0, load_delay_x4=1_000_000)
        self.assertEqual(clock.contributions(work, self.prices), (1900, 35, 23))
        self.assertEqual(clock.contributions(dict(work, branch_pairs=3), self.prices), (1900, 35, 35))
        empty = dict(work, blocks=0, branch_pairs=0, pressure_x128=0)
        self.assertEqual(clock.contributions(empty, self.prices), (1900, 0, 0))

    def test_signed_correction_uses_one_final_ceiling(self):
        # An extra fractional tick of branch pressure would reduce the ceiling.
        test = clock.Clock(1_000_000, 0, 0, 1, -2)
        work = dict(self.work, branch_pairs=1, pressure_x128=0, excess_x4=1, blocks=2)
        self.assertEqual(test(10, work, self.frozen), 11)
        work.update(excess_x4=2)
        self.assertEqual(test(10, work, self.frozen), 10)

    def test_large_intermediates_remain_exact(self):
        n = 2**60 + 15
        work = {key: value * n for key, value in self.work.items()}
        expected = ceil(Fraction(1_154_404 * n, 10**6) + 508_804
                        + Fraction(n * (812_508 * 1900 + 130_631 * 42 - 454_819 * 28), 10**15))
        self.assertEqual(clock.WORKER(n, work, self.frozen), expected)


@skipUnless(os.environ.get("DURANTE_TEST_REFERENCE"), "set DURANTE_TEST_REFERENCE to Aonohako's reference binary")
class Reference(TestCase):
    def test_verified_reports_match_the_go_command(self):
        from . import default_model as model, revision

        # Use the original installation and contract objects. None of the
        # experimental counter exports can supply those fields.
        reports = []
        for name in ("worker-replay", "worker-repeat", "worker-third", "observed-http", "observed-repeat",
                     "observed-calibrated", "parallel-http"):
            archive = revision.read(model.HERE / f"{name}.json.gz")
            rows = archive["rows"] if isinstance(archive, dict) else archive
            reports.extend(model.unwrap(r.get("result", r)) for r in rows)
        self.assertEqual(len(reports), 1773)
        self.check_stream(reports, (None, 1, 8, 32, 1_000, 2**64 - 1))

    def test_switch_installations_on_the_full_prospective_grid(self):
        from . import trial_package, trial_prospective

        # Both workers use the ordinary v15 wire format. The decoder
        # must recheck the installation and the counters on every line.
        previous = trial_package.measurements()[2]
        current = list(trial_prospective.reports())
        self.assertEqual((len(previous), len(current)), (288, 288))
        mixed = [r for pair in zip(previous, current, strict=True) for r in pair]
        self.check_stream(mixed, (None, *trial_prospective.installed.FRESH.deadlines, 2**64 - 1))

    def test_installed_reports_at_registered_submission_limits(self):
        from . import trial_v15r1 as worker, trial_window_replay as replay

        # Reuse the original reports for the selected limits. None of
        # the new native launches in this study ran with instrumentation.
        _, specs = replay.registered()
        limits = {s["case"]: s["fixed"] for s in specs}
        seen, streams, fresh = Counter(), defaultdict(list), defaultdict(list)
        additional = {"changes": (worker.CHANGE_SET, 72), "keyslots": (worker.SLOT_SET, 40),
                      "updates": (worker.UPDATE_SET, 64), "operands": (worker.OPERAND_SET, 64),
                      "compute": (worker.COMPUTE_SET, 64), "reuse": (worker.REUSE_SET, 64)}
        groups = (*worker.installed.GROUPS, "unseen", "prospective", *additional)
        for group, _, capture, rows in worker.captures(groups):
            for receipt, item in zip(capture["rows"], rows, strict=True):
                report = receipt["result"]["work_measurement"]
                name = item["case"]
                if group in additional:
                    fresh[group].append(report)
                elif name in limits:
                    seen[name] += 1
                    for ms in limits[name]:
                        streams[ms].append(report)
        self.assertEqual(seen, dict.fromkeys(limits, 4))
        self.assertEqual(sum(map(len, streams.values())), 4 * 4_428)
        for ms, reports in sorted(streams.items()):
            with self.subTest(ms=ms):
                self.check_stream(reports, (ms,))
        for group, (batch, size) in additional.items():
            with self.subTest(group=group):
                self.assertEqual(len(fresh[group]), 4 * size)
                self.check_stream(fresh[group], (None, *batch.deadlines, 2**64 - 1))

    def check_stream(self, reports, limits):
        from . import default_model as model

        payload = b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in reports)
        frozen = model.read_model()
        for ms in limits:
            args = [os.environ["DURANTE_TEST_REFERENCE"], "simulate", "-jsonl"]
            if ms is not None:
                args += ["-limit-ms", str(ms)]
            stream = subprocess.check_output(args, input=payload, timeout=180)
            for report, raw in zip(reports, stream.splitlines(), strict=True):
                expected = model._predict(report, frozen, model.FROZEN_SHA256, ms)
                self.assertTrue(expected["installation_matched"])
                self.assertFalse(expected["trusted_verdict_eligible"])
                self.assertEqual(model.decode_report(raw), expected)
                # The documented JSONL comparison uses cmp, including field order.
                self.assertEqual(raw, json.dumps(expected, separators=(",", ":"), allow_nan=False).encode())
