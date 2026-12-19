"""One frozen pair of clients across every worker study, including resumed runs."""
from collections import Counter
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import trial_counters, trial_dispatch as study
from collect import Invalid


class Dispatch(TestCase):
    def test_same_clients_and_timer_everywhere(self):
        panels = dict(study.studies())
        self.assertEqual(len(panels), 58)
        self.assertEqual(sum(len(list(panel.labels())) for panel in panels.values()), 1820)
        self.assertEqual(study.CLIENTS, dict(base=study.trial_meter.SHORT, plus=study.trial_meter.DISPATCH))
        self.assertTrue(all(s.isolated_timer and s.clients == study.CLIENTS for s in panels.values()))
        self.assertEqual({s.timer_seconds for s in panels.values()}, {60})
        self.assertTrue(panels.keys().isdisjoint(study.limits.UNSEEN.studies))
        self.assertEqual(len(study.BATCHES), 25)
        with self.assertRaisesRegex(Invalid, "unregistered Dispatch CPU"):
            study.read(False)

    def test_wall_budget_requires_matching_timer_and_source(self):
        original = study.dispatches.STUDY
        run = study.revision.read(original.archive)[0]
        plan, frozen = original.plan(), study.model.read_model()
        long_run = study.replace(original, timer_seconds=60)
        with self.assertRaisesRegex(Invalid, "different launch method"):
            long_run.checked(run, 0, plan, frozen)
        run["meta"].update(study.trial_meter.timer_fields(60))
        long_run.checked(run, 0, plan, frozen)
        for key, bad in (("timer", "x"), ("timer_source", "y"), ("wall_timeout_ms", 5000),
                         ("wall_timeout_ms", 60000.0)):
            meta = dict(run["meta"], **{key: bad})
            with self.assertRaisesRegex(Invalid, "different launch method"):
                long_run.checked(dict(run, meta=meta), 0, plan, frozen)
        with self.assertRaisesRegex(Invalid, "different launch method"):
            original.checked(run, 0, plan, frozen)

    def test_resume_checks_reports_before_assembling_the_archive(self):
        study_panel = study.dispatches.STUDY
        original = study.revision.read(study_panel.archive)[0]
        root = Path(self.enterContext(TemporaryDirectory()))
        path = root / "dispatches.json.gz"
        out = root / "out.json.gz"
        os = study.trial_indexed.os
        self.enterContext(patch.object(os, "sched_getaffinity", return_value={0, 2}))
        pin = self.enterContext(patch.object(os, "sched_setaffinity"))
        self.enterContext(patch.object(study.trial, "timer_owner", return_value=nullcontext()))
        capture = self.enterContext(patch.object(type(study_panel), "capture", side_effect=AssertionError))

        def resume():
            with redirect_stdout(StringIO()):
                study.trial_indexed.capture(0, None, {}, out, clients=study.CLIENTS,
                                            panels=[("dispatches", study_panel)], directory=root)

        wrong = dict(original, meta=dict(original["meta"], cpu=2))
        for bad in (wrong, dict(original, rows=original["rows"][:-1])):
            study.revision.write(path, bad)
            with self.assertRaises(ValueError):
                resume()
            self.assertFalse(out.exists())
            self.assertEqual(study.revision.read(path), bad)
            pin.assert_called_with(0, {0, 2})
            path.unlink()

        study.revision.write(path, original)
        resume()
        capture.assert_not_called()
        self.assertEqual(study.revision.read(out), {"dispatches": original})
        with self.assertRaisesRegex(Invalid, "new archive"):
            resume()
        self.assertEqual(study.revision.read(path), original)

    def test_counter_stream_covers_every_launch_with_a_report(self):
        batches = dict(trial_counters.batches("dispatch"))
        self.assertEqual(len(batches), (58 + 1 + 3) * 2)
        self.assertEqual(sum(map(len, batches.values())), 15_904)
        for label, rows in batches.items():
            counts = Counter((r["case"], r["arm"]) for r in rows)
            self.assertEqual(set(counts.values()), {2}, label)
            self.assertEqual({arm for case, arm in counts}, {"base", "plus"}, label)

    def test_worker_totals(self):
        report = study.score()
        self.assertEqual(report["authority"], "diagnostic_only")
        self.assertEqual(report["clients"], study.CLIENTS)
        self.assertEqual(report["launches"], 43_680)
        self.assertEqual(report["total"]["cases"], 1708)
        self.assertEqual(report["control"]["launches"], 2304)
        for arm in study.CLIENTS:
            self.assertEqual(report["cost"][arm]["measured"], 3640)
            self.assertEqual(report["stability"][arm]["n"], 1820)
        self.assertEqual(report["batches"].keys(), study.BATCHES.keys())
        total = report["total"]
        self.assertEqual(total["completed"], 1708)
        for arm, times, ratios, orders in (("base", 565, 529, 457), ("plus", 581, 534, 459)):
            self.assertEqual(total["absolute"][arm]["within"]["130"], times)
            self.assertEqual(total["method_ratios"][arm]["within"]["130"], ratios)
            self.assertEqual(total["agreed_125"][arm]["both"], orders)

        # The same fixed price table must now separate the two implementations.
        switch, table = (report["opcodes"][f"gcc-{kind}/3145728/repeating"]
                         for kind in ("switch", "table"))
        for a, b in zip(switch, table, strict=True):
            self.assertEqual(a["cpu"], b["cpu"])
            self.assertLess(2 * a["target_x2"], b["target_x2"])
            self.assertGreater(a["base"], b["base"])
            self.assertLess(2 * a["plus"], b["plus"])
