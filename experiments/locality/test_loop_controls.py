"""Shared archive, crossover and inclusive error checks for assembly controls."""

from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import loop_controls as controls
from experiments.locality.test_fixtures import activity_v2


class LoopControls(TestCase):
    def test_thresholds_include_both_endpoints(self):
        rows = [dict(native_ns=100, before_ns=early, current_ns=late)
                for early, late in ((80, 120), (79, 121), (70, 130), (69, 131))]
        # A median of six readings can be halfway between two nanoseconds.
        rows.append(dict(native_ns=102.5, before_ns=82, current_ns=123))
        data = dict(model="test", rows=[None] * (18 * len(rows)))
        result = controls.comparison(data, rows)
        for arm in ("before", "current"):
            self.assertEqual(result[arm]["within_20"], 2)
            self.assertEqual(result[arm]["within_30"], 4)

    def test_binary_identity_is_exclusive(self):
        for keys in ({}, dict(binary_sha256="a", binaries_sha256="b")):
            with self.subTest(keys=keys), self.assertRaisesRegex(ValueError, "binary identity"):
                controls.identity([], "source", **keys)

    def test_same_client_rejected_before_any_measurement(self):
        meta = dict(before="prior", current="new", before_source="old", current_source="head")
        with mock.patch.object(controls.stream, "measure") as measure:
            for field, value in (("before", "new"), ("current_source", "old")):
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "two distinct clients"):
                    controls.capture(SimpleNamespace(), None, {}, dict(meta, **{field: value}), [])
            measure.assert_not_called()

    def test_a_newer_baseline_also_requires_version_two(self):
        native = controls.model.native
        specs = [dict(case="a", instructions=1)]
        meta = controls.identity(specs, "test", binary_sha256="elf",
                                 prior=(controls.transfer.BEFORE_PAIRS, controls.transfer.BEFORE_PAIRS_CLIENT))
        rows = []
        for spec, arm in controls.stream.crossover(specs):
            row = dict(case=spec["case"], variant=arm, arm="native" if arm == "native" else "v15",
                       cpu_ns=1, wall_ns=1)
            if arm != "native":
                row.update(controls.expected(spec), activity=dict.fromkeys(native.ACTIVITY, 0) | activity_v2(),
                           locality=dict(dict.fromkeys(native.COUNTERS, 0), version=1),
                           rep_locality=dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1))
            rows.append(row)
        data = dict(meta=meta, model="test", cpu=0, kernel="test", rows=rows)
        self.assertEqual(len(list(controls.runs(data, meta, specs, controls.expected))), 1)
        prior = next(row for row in rows if row["variant"] == "before")
        prior["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), version=1)
        with self.assertRaisesRegex(ValueError, "activity version"):
            list(controls.runs(data, meta, specs, controls.expected))

    def test_repeated_control_is_rejected_before_scoring(self):
        data = dict(meta={}, model="test", cpu=0, kernel="test", rows=[])
        with self.assertRaisesRegex(ValueError, "repeated control"):
            list(controls.runs(data, {}, [dict(case="test")] * 2, controls.expected))
