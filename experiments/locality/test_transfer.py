"""Check the additional standalone inputs and the separation of timed and untimed work."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import contest_transfer, corpus_transfer, division, mixed_transfer, orders, query_order, revision
from experiments.locality import component_holdout, divide_controls, paired_limits, transfer, validation, working_set
from experiments.locality import native_holdout, named_inputs, contest_holdout, deadline_holdout
from experiments.locality import alternative_holdout, envelope_holdout, margin_holdout, worker_holdout
from experiments.locality.test_working_set import synthetic_run

DIGESTS = {
    corpus_transfer: "e14c75ed39d02bc6178dbd605b706536546c17eecb5c3ca8c0596954a7deea34",
    query_order: "4396df7e546a4533c5b7b4c01964948558e7e40d364d5ac74ee4cc8ad55988e5",
    division: "550c364eb32aaf816edccdaedfde0fbeb0da2a3488a231bb059858dbc7917001",
    contest_transfer: "ddfb3898e8e74ac709e034d0c6bfacf4784c367b840750c571cd2a1f6f6b2354",
    divide_controls: "05cfdd1a8c5af0a5324aff17ae377ece4bc64e7ee5cbd46c8542a5f2b5559b55",
    component_holdout: "87ba3c32a65b855753828168ed4ff2c86b346fc1b57fb5d2a295404f2896bb38",
    paired_limits: "e16b2765e34fa35ee98549032ca262d9e91da226dd0792bfd9abd034cfd0aa7e",
    named_inputs: "e421ec6942d5eb57728db1c787b84cd30e5bcc0dc43dcd4ac6f15c5e64f212d1",
    native_holdout: "3d9df37ad44123d4a9a7f95cec477be5d6f9914be9c298ee2b565a953ffc2213",
    contest_holdout: "e2d638952f05cec0d89ad4d821541dc19cf6adde18465abb844839bd9c287acc",
    deadline_holdout: "e235948b4301016f153531b598881665c291597bfb9232c210292e0785e5d0cb",
    margin_holdout: "77fa77084c357e3041ff539f10fe1a8412d7b10c2c1824965d6b09f96b315b0e",
    alternative_holdout: "9bf7bc17b15f729ec81499da8fc615cc8eae037b13c7685702441a1aba247404",
    worker_holdout: "bb5cc55f673caed1862123ff5d3b6eb97f455084cf71b9861259685780ad4c81",
    envelope_holdout: "f0217263617a8468ebd00236fbda4d64dd0fe5c2e0572cc8d82e403f84660756",
}
PREVIOUS_DIGESTS = {
    corpus_transfer: "c705fd4ca3166c00cfba3619f2dfb7e40c1c0087a6da3d918d27e4d1929266f6",
    envelope_holdout: "f566e48789346fbf79a654e94b8562b141832c85522e4ef9e3d1b7ddf52cd68a",
    worker_holdout: "bb450bb33cb6cd92458166e9a4f428ce966b133127db4ddf321f883502b365bb",
    margin_holdout: "00468e5e430d15c6d85c878cc01523c838ca75b340078ab08068a7d1a8271491",
    alternative_holdout: "a035e8a1f419a7bb0c8576d0b3fd6014e79f63df1d4d20bba47a7a10f9eedbe7",
    contest_holdout: "170405a50729b37d8ef68b60e143d448f85dd379a88d3c05a09f397cf63a044f",
    deadline_holdout: "8c354a085e1e9d29f0237f7f0a10cf79bdb8622ac003f449d0f85d4ebfa4d1b2",
    native_holdout: transfer.PROTOTYPES["native_holdout"],
    named_inputs: transfer.PROTOTYPES["named_inputs"],
    divide_controls: "1d18099aa3f86ec279f4d57d71f3c21178db3c78bfe6e27853c01eba96bc028d",
    component_holdout: "0af045fa5506b0461eb0dc4ea644b4bf998b0fe51b668535cfe65f89a2880e29",
    paired_limits: "3d46ca8c3bb8c45f619b116c04e429c274750fed3613d4a1358044009af76fc2",
    query_order: "166208a51200659858cf890765e6341e7825bf7bb05897437747d075875522ab",
    division: "4eeef9dd56805e6e4a4fc49f3c81fff6d238a7071d82b9ce1cd00ceceeeec8ad",
    contest_transfer: "cc7323a7cb313a607e76a222ac19990eb931540a5e7b76cc0430bad71768ae73",
}


class CaptureSchema(TestCase):
    def test_only_original_clients_can_supply_v1_even_with_rep_locality(self):
        specs = [dict(case=name, binary_sha256="elf", input_sha256=name) for name in ("a", "b")]
        current = list(map(synthetic_run, specs))
        old = [dict(row, activity=dict(dict.fromkeys(transfer.model.native.ACTIVITY, 0), version=1))
               for row in current]
        for source in (transfer.PREVIOUS, transfer.BEFORE_LOOPS):
            self.assertEqual(revision.attach(specs, old, source=source), old)
            with self.assertRaisesRegex(ValueError, "activity"):
                revision.attach(specs, current, source=source)
        baseline = [{k: v for k, v in row.items() if k not in transfer.model.native.REP_FIELDS} for row in old]
        self.assertEqual(revision.attach(specs, baseline, baseline=True), baseline)
        with self.assertRaisesRegex(ValueError, "baseline"):
            revision.attach(specs, baseline, baseline=True, source=transfer.BEFORE_LOOPS)
        with patch.object(transfer.model, "NEW_SOURCE", "a" * 40):
            self.assertEqual(revision.attach(specs, current), current)
            for rows in (old, [current[0], old[1]]):
                with self.assertRaisesRegex(ValueError, "activity"):
                    revision.attach(specs, rows)
            del current[1]["activity"]["bounded_hops"]
            with self.assertRaisesRegex(ValueError, "activity"):
                revision.attach(specs, current)

    def test_short_v2_is_limited_to_the_sealed_prototype_replay(self):
        from experiments.locality import native_holdout

        data = transfer.prior_capture(native_holdout)
        with self.assertRaisesRegex(ValueError, "activity"):
            revision.attach(data["reference"], data["measured"], source=transfer.BEFORE_HOPS)
        upgraded = transfer.earlier_observations("native_holdout", data, "measured")
        rows = revision.attach(data["reference"], upgraded, source=transfer.BEFORE_HOPS)
        self.assertTrue(all(row["activity"]["bounded_hops"] == 0 for row in rows))
        self.assertNotIn("bounded_hops", data["measured"][0]["activity"])
        data["measured"][0]["activity"]["bounded_hops"] = 0
        with self.assertRaisesRegex(ValueError, "prototype"):
            transfer.earlier_observations("native_holdout", data, "measured")

    def test_v1_receipts_keep_their_original_activity_layout(self):
        for study in (query_order, divide_controls):
            data = transfer.prior_capture(study)
            rows = revision.attach(data["reference"], data["measured"], source=data["meta"]["source"])
            self.assertTrue(all(set(r["activity"]) == {"version", *transfer.model.native.ACTIVITY}
                                for r in rows))


class Transfer(TestCase):
    def test_registered_elves_inputs_and_counts(self):
        prior = mixed_transfer.prior_rows() + revision.read(mixed_transfer.ARCHIVE)["rows"]
        for previous in (orders, working_set):
            prior.extend(revision.read(previous.ARCHIVE)["reference"])
        binaries = {row["binary_sha256"] for row in prior}
        seen = {(r["binary_sha256"], r["input_sha256"]) for r in prior}
        for panel, size, receipts, familiar in ((query_order, 19, 152, 11),
                                                (division, 11, 84, 4),
                                                (contest_transfer, 74, 1332, 43)):
            with self.subTest(panel=panel.__name__):
                data = revision.read(panel.ARCHIVE)
                self.assertEqual(transfer.model.fingerprint(data), DIGESTS[panel])
                rows = panel.references()
                transfer.check_reference(panel, rows)
                self.assertEqual(rows, data["reference"])
                current = revision.attach(rows, data["measured"])
                self.assertEqual(sum(len(r["gce_samples_ns"]) + len(r.get("peer_samples_ns", []))
                                     for r in rows), receipts)
                self.assertEqual(len(current), size)
                self.assertEqual(sum(r["binary_sha256"] in binaries for r in rows), familiar)
                for row in current:
                    key = row["binary_sha256"], row["input_sha256"]
                    self.assertNotIn(key, seen)
                    seen.add(key)

    def test_rust_corpus_deltas_precede_the_first_input_read(self):
        data = revision.read(transfer.model.HERE / "corpus-startup.json.gz")
        self.assertEqual(transfer.model.fingerprint(data),
                         "c4f6d715eaba27732b8020dca41341a32548179030f89e94e0925261c008589f")
        self.assertEqual(data["engines"], dict(initial=transfer.identity(corpus_transfer, previous=True)["engine"],
                                                current=revision.engine()))
        self.assertEqual(data["pipe_bytes"], 4096)
        self.assertEqual(data["child_env"], transfer.benchmark.overhead.CHILD_ENV)
        before = transfer.validated_rows(corpus_transfer, transfer.prior_capture(corpus_transfer), previous=True)
        after = transfer.validated_rows(corpus_transfer, revision.read(corpus_transfer.ARCHIVE))
        rust = [(a, b) for a, b in zip(before, after, strict=True) if a["language"] == "RUST2024"]
        self.assertEqual(len(rust), 60)
        deltas = Counter()
        for row, (a, b) in zip(data["rows"], rust, strict=True):
            for key in revision.JOIN:
                self.assertEqual(row[key], a[key])
                self.assertEqual(a[key], b[key])
            self.assertEqual(row["initial"]["after"], row["current"]["after"])
            self.assertGreater(row["current"]["after"], 0)
            delta = row["current"]["before"] - row["initial"]["before"]
            self.assertEqual(delta, b["instructions"] - a["instructions"])
            deltas[delta] += 1
        self.assertEqual(deltas, {-130: 20, -106: 40})

    def test_revisit_uses_the_same_references_and_prices(self):
        prices = validation.candidates()
        for panel in PREVIOUS_DIGESTS:
            with self.subTest(panel=panel.__name__):
                old = transfer.prior_capture(panel)
                new = revision.read(panel.ARCHIVE)
                self.assertEqual(transfer.model.fingerprint(old), PREVIOUS_DIGESTS[panel])
                self.assertEqual(old["reference"], new["reference"])
                self.assertEqual(old["meta"]["model_sha256"], new["meta"]["model_sha256"])
                self.assertNotEqual(old["meta"]["source"], new["meta"]["source"])
                changed, languages = Counter(), Counter()
                for first, last, spec in zip(old["measured"], new["measured"], new["reference"], strict=True):
                    if panel in (envelope_holdout, corpus_transfer):
                        # The separate first-read probes below account for
                        # exact instruction shifts on the 60 Rust runs.
                        rust = panel is corpus_transfer and spec["language"] == "RUST2024"
                        for field in first.keys() | last.keys():
                            if field == "instructions" and rust:
                                continue
                            if field not in ("cpu_ns", "wall_ns", "activity"):
                                self.assertEqual(first[field], last[field], (first["case"], field))
                        if panel is corpus_transfer and first["activity"] != last["activity"]:
                            languages[spec["language"]] += 1
                        a, b = first["activity"], last["activity"]
                        changed.update(k for k in a.keys() | b.keys() if a[k] != b[k])
                    full_v2 = panel in (contest_holdout, deadline_holdout, margin_holdout,
                                        alternative_holdout, worker_holdout, envelope_holdout, corpus_transfer)
                    v2 = full_v2 or panel in (native_holdout, named_inputs)
                    self.assertEqual(first["activity"]["version"], 2 if v2 else 1)
                    self.assertEqual("bounded_hops" in first["activity"], full_v2)
                    self.assertIn("bounded_hops", last["activity"])
                    self.assertEqual(last["activity"]["version"], 2)
                if panel is envelope_holdout:
                    self.assertEqual(changed, {"pressure_x128": 36, "changes": 34, "addresses": 32,
                                               "branch_pairs": 30, "indirect": 26, "excess_x4": 18,
                                               "regions": 16, "blocks": 14, "periodic_changes": 5})
                if panel is corpus_transfer:
                    self.assertEqual(languages, {"RUST2024": 60, "CPP20": 100})
                    self.assertEqual(changed, {"pressure_x128": 160, "addresses": 156, "indirect": 155,
                                               "branch_pairs": 154, "changes": 152, "regions": 141,
                                               "blocks": 104, "divides": 75, "excess_x4": 53,
                                               "periodic_changes": 33, "load_delay_x4": 15})
                transfer.score(panel, old, prices, previous=True)
                transfer.score(panel, new, prices)
                with self.assertRaisesRegex(ValueError, "different transfer"):
                    transfer.score(panel, old, prices)
                with self.assertRaisesRegex(ValueError, "different transfer"):
                    transfer.score(panel, new, prices, previous=True)

    def test_additional_inputs_are_distinct(self):
        seen = component_holdout.prior_pairs()
        for panel, size, readings, known in ((divide_controls, 7, 56, 0),
                                              (paired_limits, 9, 66, 3),
                                              (component_holdout, 6, 42, 1),
                                              (native_holdout, 30, 306, 10),
                                              (named_inputs, 4, 28, 2),
                                              (contest_holdout, 36, 662, 36),
                                              (deadline_holdout, 54, 356, 19),
                                              (margin_holdout, 32, 192, 29),
                                              (alternative_holdout, 8, 144, 4),
                                              (worker_holdout, 43, 258, 24),
                                              (envelope_holdout, 36, 216, 28),
                                              (corpus_transfer, 160, 1120, 160)):
            with self.subTest(panel=panel.__name__):
                data = revision.read(panel.ARCHIVE)
                self.assertEqual(transfer.model.fingerprint(data), DIGESTS[panel])
                reference = data["reference"]
                transfer.check_reference(panel, reference)
                current = revision.attach(reference, data["measured"])
                self.assertEqual(len(current), size)
                self.assertEqual(sum(len(r["gce_samples_ns"]) + len(r.get("peer_samples_ns", []))
                                     for r in reference), readings)
                binaries = {b for b, _ in seen}
                self.assertEqual(sum(r["binary_sha256"] in binaries for r in current), known)
                pairs = {(r["binary_sha256"], r["input_sha256"]) for r in current}
                self.assertTrue(seen.isdisjoint(pairs))
                seen.update(pairs)

    def test_reject_changes_before_scoring(self):
        original = revision.read(query_order.ARCHIVE)
        for error in ("clock", "price", "timing", "input", "client", "order"):
            with self.subTest(error=error), self.assertRaises(ValueError):
                data = deepcopy(original)
                if error == "clock":
                    data["meta"]["clock"] = 1
                elif error == "price":
                    data["meta"]["model_sha256"] = "f" * 64
                elif error == "timing":
                    data["reference"][0]["gce_samples_ns"].pop()
                elif error == "input":
                    data["measured"][0]["input_sha256"] = data["measured"][1]["input_sha256"]
                elif error == "client":
                    data["measured"][0]["arm"] = "v14"
                elif error == "order":
                    data["measured"].reverse()
                transfer.score(query_order, data, {})
