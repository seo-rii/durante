"""Replay the registry join, client revision and fixed-price comparison."""
from copy import deepcopy
from unittest import TestCase

from experiments.locality import default_model as model, dependency_controls, revision


class Revisions(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current = revision.read()
        cls.before = revision.read(revision.BASELINE)
        cls.frozen = model.read_model()

    def test_archived_observations_and_control_runs(self):
        self.assertEqual(model.fingerprint(self.before),
                         "743a2818c59ca2930840fa95a710c7561152860f7be34b8c24a2d81521807220")
        self.assertEqual(model.fingerprint(self.current),
                         "cc4ab569c669b497b3ff5059b679b62ed9a9aee31b87d449f2c64ec3c56f6437")
        comparison = revision.compare(self.before, self.current)
        for panel in comparison.values():
            self.assertEqual(panel["changed"]["movs_bytes"], 0)
            self.assertEqual(panel["changed"]["stos_bytes"], 0)
        self.assertEqual(comparison["contest"]["exact_work_changes"], [])
        _, dev, external, _, _ = revision.validate(self.current)
        for group, rows in (("development", dev), ("independent", external)):
            changed = set(comparison[group]["exact_work_changes"])
            by_binary = {}
            for a, b in zip(self.before[group], self.current[group], strict=True):
                by_binary.setdefault(a["binary_sha256"], set()).add(b["instructions"] - a["instructions"])
            self.assertTrue(changed)
            for row in rows:
                if row["problem"].startswith(("thread-", "concurrent-", "parallel-")):
                    continue
                deltas = by_binary[row["binary_sha256"]]
                if row["language"] == "CPP20":
                    self.assertEqual(deltas, {0}, row["case"])
                else:
                    self.assertEqual(len(deltas), 1, row["case"])

    def test_compare_all_single_threaded_rust_binaries_at_the_first_read(self):
        data = revision.read(model.HERE / "revision-startup.json.gz")
        self.assertEqual(model.fingerprint(data),
                         "a7a9032f2d033d13b2249764d144046361c2a9ca3b9698f4324ea80276e87810")
        self.assertEqual(data["original"], revision.engine(baseline=True))
        self.assertEqual(data["current"], revision.engine())
        self.assertEqual(data["pipe_bytes"], 4096)
        _, dev, external, _, _ = revision.validate(self.current)
        targets = {r["case"]: r for r in dev + external
                   if r["language"] == "RUST2024" and not r["problem"].startswith(("thread-", "concurrent-"))}
        self.assertEqual(len(targets), 194)
        self.assertEqual({r["binary_sha256"] for r in targets.values()}, {r["binary_sha256"] for r in data["rows"]})
        self.assertEqual(len(data["rows"]), 27)
        for row in data["rows"]:
            for key in ("input_sha256", "binary_sha256"):
                self.assertEqual(row[key], targets[row["case"]][key])
            self.assertEqual(row["original"]["after"], row["current"]["after"])
            self.assertGreater(row["current"]["after"], 0)

    def test_rust_transfer_instruction_deltas_are_explained_by_startup(self):
        from experiments.locality import benchmark, mixed_transfer, size_transfer

        data = revision.read(model.HERE / "transfer-startup.json.gz")
        self.assertEqual(model.fingerprint(data),
                         "5189f94e5e38edb0398a5f0196d261f428f9248496596090d4e94fc09bea98fd")
        self.assertEqual(data["engine"], revision.engine())
        self.assertEqual(data["child_env"], benchmark.overhead.CHILD_ENV)
        self.assertEqual(data["pipe_bytes"], 4096)
        targets = {}
        for study in (size_transfer, mixed_transfer):
            for row in study.validate(revision.read(study.ARCHIVE)):
                if row["language"] == "RUST2024" and row["panel"] != "threaded":
                    self.assertNotIn(row["case"], targets)
                    targets[row["case"]] = row
        self.assertEqual(len(targets), 40)
        self.assertCountEqual([r["case"] for r in data["rows"]], list(targets))
        self.assertEqual(len({r["binary_sha256"] for r in data["rows"]}), 12)
        for row in data["rows"]:
            name = row["case"]
            spec = targets[name]
            with self.subTest(case=name):
                for key in revision.JOIN:
                    self.assertEqual(row[key], spec[key])
                before = row["v15"]["before"] - row["v14"]["before"]
                self.assertEqual(before, spec["instructions"] - spec["v14"]["instructions"])
                self.assertEqual(row["v15"]["after"], row["v14"]["after"])
                self.assertGreater(row["v15"]["after"], 0)

    def test_both_engines_use_the_same_inputs_without_reusing_paired_costs(self):
        for data, baseline in ((self.current, False), (self.before, True)):
            original, rows, external, deadlines, limits = revision.validate(data, baseline=baseline)
            self.assertEqual([len(a) for a in (original, rows, external, deadlines, limits)], [984, 984, 105, 24, 6])
            self.assertTrue(all("v14" not in row and "first" not in row for row in rows + external + deadlines))
            self.assertEqual(data["meta"]["model_sha256"], model.BASIS_SHA256 if baseline else model.FROZEN_SHA256)
            self.assertEqual(data["meta"]["client"], revision.engine(baseline=baseline)["client"])
            self.assertEqual(data["meta"]["client_options"], ["-rep_bytes"])
            self.assertIs(data["meta"]["clock"], True)
            by_case = {r["case"]: r for r in deadlines}
            for row in limits:
                self.assertEqual(model.features(row), model.features(by_case[row["case"]]))

    def test_v2_fit_uses_the_same_units_as_prediction(self):
        # Compare the shared prices and the divide discount. Changing the raw region total
        # also changes footprint interactions in the full model.
        _, rows = model.training()
        original = list({r["problem"]: r for r in rows}.values())[:6]
        shifted = deepcopy(original)
        for j, row in enumerate(shifted, 1):
            a = row["activity"]
            a.update(version=2, blocks=max(2 * j, a["blocks"]), addresses=j, regions=0,
                     periodic_changes=0, pressure_x128=0, write_evictions=j, load_delay_x4=j * j,
                     divides=2 * j, overlapped_divides=j, bounded_hops=0)
        expanded = deepcopy(shifted)
        for row in expanded:
            a = row["activity"]
            a.update(regions=a["write_evictions"], pressure_x128=32 * a["load_delay_x4"],
                     write_evictions=0, load_delay_x4=0, divides=a["divides"] - a["overlapped_divides"],
                     overlapped_divides=0, bounded_hops=0)
        keys = ("regions", "pressure_x128", "divides")
        self.assertEqual(model.fit(shifted, keys, cross_fit=True), model.fit(expanded, keys, cross_fit=True))

    def test_replacement_counts_do_not_enter_fit_or_ridge_search(self):
        # Replace counts on one row and leave every other registered
        # input untouched. Only one held-out prediction should change.
        _, rows = model.training()
        chosen = list({r["problem"]: r for r in rows}.values())[:6]
        other = deepcopy(chosen)
        other[0]["instructions"] *= 2
        first, a = model.fit(chosen, cross_fit=True)
        second, b = model.fit(chosen, cross_fit=True, comparison_rows=other)
        self.assertEqual(first, second)
        self.assertGreater(b[0], a[0])
        self.assertEqual(a[1:], b[1:])
        for key in (*model.IDENTIFIERS, "gce_samples_ns", "language", "panel"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "registrations"):
                model.fit(chosen, cross_fit=True, comparison_rows=[other[0] | {key: None}, *other[1:]])
        with self.assertRaisesRegex(ValueError, "registrations"):
            model.fit(chosen, comparison_rows=other)

    def test_reject_missing_mixed_or_reordered_observations(self):
        current = self.current
        for key in ("client", "source_commit", "model_sha256", "reference_sha256"):
            data = current | {"meta": current["meta"] | {key: "0" * 64}}
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "incompatible"):
                revision.validate(data)
        with self.assertRaisesRegex(ValueError, "incompatible"):
            revision.validate(self.before)
        for key in ("development", "independent", "contest"):
            first, *rest = current[key]
            for rows in (rest, rest + [first], [first | {"input_sha256": "0" * 64}, *rest],
                         [first | {"activity": {}}, *rest], [first | {"gce_samples_ns": [1]}, *rest]):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    revision.validate(current | {key: rows})

    def test_transformed_dependency_matches_the_direct_walk(self):
        from experiments.locality import chain_forms
        result = chain_forms.score(self.current["chains"], dict(self.frozen, engine=revision.engine()))
        for size, direct in result["direct"].items():
            self.assertEqual(direct["serial_pairs"], 2562)
            for form in ("mask", "copy", "mask_copy"):
                row = result[form][size]
                for field in ("serial_pairs", "serial_far", "parallel_pairs", "addresses", "regions"):
                    self.assertEqual(row[field], direct[field], (form, size, field))
            self.assertEqual(result["reset"][size]["serial_pairs"], 0)
            # The dense write-only initialization is not a sampled read.
            # The reset walk visits just one page and contributes no hops.
            self.assertEqual(result["reset"][size]["regions"], 1)

    def test_serial_and_parallel_divides_no_longer_collide(self):
        cases = dependency_controls.registrations()
        for data, revised in ((self.before, False), (self.current, True)):
            result = dependency_controls.score(data["dependencies"], cases, revised=revised)
            estimates = {name: r["predicted_ns"] for name, r in result["workloads"].items()}
            for form in ("small", "large", "mov"):
                serial = estimates[f"div_{form}_serial"]
                parallel = estimates[f"div_{form}_parallel"]
                if revised:
                    self.assertGreater(serial, parallel)
                elif form != "mov":
                    self.assertEqual(serial, parallel)
            if revised:
                for kind in ("serial", "parallel"):
                    self.assertEqual(estimates["div_xor_" + kind], estimates["div_mov_" + kind])
        with self.assertRaisesRegex(ValueError, "incompatible"):
            dependency_controls.validate(self.current["dependencies"], cases)

    def test_same_host_assignments_required(self):
        altered = deepcopy(self.before)
        altered["hosts"]["native"]["cpu"] += 1
        with self.assertRaisesRegex(ValueError, "host assignments"):
            revision.compare(altered, self.current)
