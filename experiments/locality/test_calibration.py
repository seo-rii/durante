"""Reconstruct the original training fit and check the second-stage walk calibration."""
import json
from unittest import TestCase, mock

from experiments.locality import boundary_panel, default_model as model, dependency_controls, validation


class Calibration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine, cls.train = model.training()
        cls.anchors = model.calibration_walks(cls.engine)
        cls.extra = model.area_walks()

    def test_extra_walks_use_registered_native_times_and_repeated_work(self):
        registered = dependency_controls.registrations()
        capture = dependency_controls.read()
        self.assertEqual(capture["meta"]["client"], self.engine["client"])
        for row in self.extra:
            spec = registered[row["problem"]]
            self.assertEqual(row["case"], "dependency_" + spec["workload_id"])
            for key in ("binary_sha256", "input_sha256", "gce_samples_ns"):
                self.assertEqual(row[key], spec[key])
            runs = [r for r in capture["rows"] if r["case"] == row["case"] and r["arm"] == "v15"]
            self.assertEqual([r["repeat"] for r in runs], [0, 1, 2])
            self.assertEqual(list(map(model.features, runs)), [model.features(row)] * 3)

        # This remains a valid individual observation but changes just
        # the last repetition. A single good run cannot qualify the walk.
        runs[-1]["activity"]["pressure_x128"] += 1
        dependency_controls.validate(capture, registered)
        with mock.patch.object(dependency_controls, "read", return_value=capture):
            with self.assertRaisesRegex(ValueError, "inconsistent calibration traversals"):
                model.area_walks()

    def test_controls_are_disjoint_from_solvers_and_validation_registrations(self):
        timing_meta, timing = validation.independent.load(validation.INPUTS)
        limit_meta, limits = boundary_panel.load(validation.LIMITS, validation.INPUTS)
        for meta in (timing_meta, limit_meta):
            self.assertEqual(meta["model_sha256"], model.BASIS_SHA256)
        for key in ("problem", "binary_sha256", "input_sha256"):
            original = {r[key] for r in self.anchors}
            added = {r[key] for r in self.extra}
            self.assertTrue(original.isdisjoint(added), key)
            self.assertTrue((original | added).isdisjoint(r[key] for r in self.train + timing + limits), key)
            # A changed native registration must fail before selecting a penalty.
            altered = [self.train[0] | {key: self.extra[0][key]}, *self.train[1:]]
            with self.subTest(key=key), mock.patch.object(model, "fit", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "overlap native " + key):
                    model.calibrate(self.engine, altered)

    def test_original_prices_and_development_spread_reproduce_without_new_walks(self):
        basis = json.loads((model.HERE / "basis.json").read_bytes())
        original = self.train + self.anchors
        projection = [[r["problem"], r["binary_sha256"], r["input_sha256"], r["gce_samples_ns"],
                       {k: v for k, v in model.features(r).items() if k not in model.AREA}]
                      for r in original]
        self.assertEqual(model.fingerprint(projection), basis["training"]["counters_and_reference_sha256"])
        with mock.patch.object(model, "area_walks", side_effect=AssertionError):
            fit, estimates = model.fit(self.train, tuple(model.SCALES), anchors=self.anchors, cross_fit=True)
        for key in ("prices", "ridge", "ticks_per_ns"):
            self.assertEqual(fit[key], basis[key])
        self.assertEqual(model.development_factor(self.train, estimates),
                         basis["training"]["p95_error_factor_x1000"])

    def test_held_out_problem_contributes_to_neither_price_stage(self):
        # These subsets choose the same ridge penalty. Compare a full fold
        # with a fresh fit that never receives any row of the held-out solver.
        held_out = "rectangle-skyline-area"
        problems = {held_out, "offline-color-ranges", "allocator-extent-coalescing", "ring-survivor"}
        rows = [r for r in self.train if r["problem"] in problems]
        full, estimates = model.fit(rows, anchors=self.anchors, cross_fit=True)
        training = [r for r in rows if r["problem"] != held_out]
        basis = model.fit(training, tuple(model.SCALES), anchors=self.anchors)
        self.assertEqual(basis["ridge"], full["ridge"])
        prices = model.price_area(basis["prices"], self.anchors + self.extra)
        features = [model.features(r) for r in rows if r["problem"] == held_out]
        actual = [ns for r, ns in zip(rows, estimates, strict=True) if r["problem"] == held_out]
        self.assertEqual(actual, [model.estimate_ns(d, {"prices": prices}) for d in features])
        # Reusing only the four full-data rates would leak information
        # even if all first-stage coefficients were fitted correctly.
        leaked = {**prices, **{k: full["prices"][k] for k in model.AREA}}
        self.assertNotEqual(actual, [model.estimate_ns(d, {"prices": leaked}) for d in features])
