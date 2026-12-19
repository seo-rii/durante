"""Blind enrollment and receipt integrity for 33 fresh standalone solver/input pairs."""
from collections import Counter
from io import BytesIO
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import revision, size_holdout as study


def capacity(panel, phase="primary"):
    reg, plan = study.capacity_registration(panel)
    path = study.ROOT + panel + "/evidence/"
    host = study.model.decode_report(study.registered(path + "cloud.json", study.CAPACITY[panel].cloud))[phase]
    raw = study.registered(path + phase + ".tar.gz", host["raw_sha256"])
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        trials = list(map(study.model.decode_report, archive.extractfile("output/trials.jsonl")))
        trace = archive.extractfile("output/exec-trace.txt").read().decode()
    return host, reg, plan, trials, trace


class SizeHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        read = revision.read

        def earlier(path=revision.ARCHIVE):
            if path in {study.ARCHIVE, study.shape.ARCHIVE}:
                raise AssertionError("local measurements must not provide this registration")
            return read(path)

        with mock.patch.object(revision, "read", side_effect=earlier):
            cls.prior = study.shape.enrolled_pairs()
            with mock.patch.object(study.shape, "enrolled_pairs", return_value=cls.prior):
                cls.rows = study.references()

    def test_frozen_eligibility_precedes_the_journals(self):
        with mock.patch.object(study.shape, "enrolled_pairs", side_effect=AssertionError), \
                mock.patch.object(study, "capacity_journal", side_effect=AssertionError), \
                mock.patch.object(study, "size_journal", side_effect=AssertionError):
            rows, _ = study.enrollment(prior=self.prior)
            with self.assertRaisesRegex(ValueError, "different earlier size pairs"):
                study.enrollment(prior=set())
        self.assertEqual(len(rows), 33)
        self.assertEqual([(r["panel"], r["pattern"], r["solver"], r["original_split"])
                          for r in rows if r["original_split"]],
                         [(study.CROSS, "ct", solver, "training") for solver in ("coin-first", "amount-first")])
        self.assertEqual(study.model.fingerprint(rows), study.model.fingerprint([
            {k: v for k, v in r.items() if k not in ("gce_samples_ns", "peer_samples_ns")} for r in self.rows]))
        prior = {h for _, h in self.prior}
        inputs = {r["input_sha256"] for r in rows}
        self.assertEqual(len(inputs), 10)
        self.assertTrue(inputs.isdisjoint(prior | study.CUTOFF))
        self.assertEqual(len({r["binary_sha256"] for r in rows}), 17)
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in rows}), 33)
        self.assertNotIn("s16a64", {r["solver"] for r in rows})
        with mock.patch.object(study, "CUTOFF", study.CUTOFF | inputs), \
                self.assertRaisesRegex(ValueError, "reused size input"):
            study.enrollment(prior=self.prior)

    def test_complete_samples_from_two_boots_per_panel(self):
        self.assertEqual(study.model.fingerprint(self.rows), study.REFERENCE)
        self.assertEqual(Counter(r["pattern"] for r in self.rows),
                         {"new": 8, "ct": 2, "coin4": 3, "coin9": 3, "editA": 4, "editB": 4,
                          "short": 3, "edit-small": 2, "edit-medium": 2, "edit-large": 2})
        self.assertEqual(len({r["case"] for r in self.rows}), 33)
        for field in ("gce_samples_ns", "peer_samples_ns"):
            self.assertEqual(Counter((r["panel"], len(r[field])) for r in self.rows),
                             {(study.NARROW, 5): 8, (study.CROSS, 5): 16, (study.MAXSUB, 7): 3, (study.SIZE, 5): 6})
            self.assertEqual(sum(len(r[field]) for r in self.rows), 171)
            self.assertTrue(all(type(ns) is int and ns > 0 and ns % 1000 == 0 for r in self.rows for ns in r[field]))

    def test_capacity_ignores_probe_cpu_but_checks_all_rotations(self):
        for panel in study.CAPACITY:
            for phase, field in zip(study.orders.BOOTS, ("gce_samples_ns", "peer_samples_ns"), strict=True):
                _, _, plan, trials, trace = capacity(panel, phase)
                changed = [t if t["arm"] == "native" else dict(t, user_us=None, system_us=None) for t in trials]
                result = study.capacity_samples(panel, plan, phase, changed, trace)
                for r in self.rows:
                    if r["panel"] == panel:
                        self.assertTrue(result[r["pattern"] + "-" + r["solver"]] == r[field])
                i = next(i for i, t in enumerate(trials) if t["arm"] != "native")
                changed[i] = dict(changed[i], case="swapped")
                with self.assertRaises(ValueError):
                    study.capacity_samples(panel, plan, phase, changed, trace)

    def test_reject_unproven_native_exec_or_completion(self):
        for panel in study.CAPACITY:
            _, _, plan, trials, trace = capacity(panel)
            i = next(i for i, t in enumerate(trials) if t["arm"] == "native")
            for field, bad in (("pid", True), ("system_us", False), ("stdout_sha256", "a" * 64),
                               ("exit_code", 1), ("client_sha256", "f" * 64), ("features", {})):
                changed = trials.copy()
                changed[i] = dict(trials[i], **{field: bad})
                with self.subTest(panel=panel, field=field), self.assertRaises(ValueError):
                    study.capacity_samples(panel, plan, "primary", changed, trace)
            for bad in ("", trace + trace):
                with self.assertRaisesRegex(ValueError, "invalid native exec"):
                    study.capacity_samples(panel, plan, "primary", trials, bad)
            with self.assertRaises(ValueError):
                study.capacity_samples(panel, plan, "repeat", trials, trace)

    def test_reject_different_image_boot_date_or_commit(self):
        panel = study.NARROW
        host, reg, plan, _, _ = capacity(panel)
        for field, value in (("registration_commit", "0" * 40), ("started_at", "2026-11-20T00:00:00+00:00"),
                             ("platform", dict(host["platform"], image="new")),
                             ("platform", dict(host["platform"], threads_per_core=True))):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.capacity_journal(panel, reg, plan, "primary", dict(host, **{field: value}), set())
        for kind, key in (("instance", "instance_id"), ("disk", "boot_disk_id"), ("boot_sha256", "boot_sha256")):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "reused size host"):
                study.capacity_journal(panel, reg, plan, "primary", host, {(kind, host[key])})

    def test_size_schedule_binds_candidate_slots_and_native_receipts(self):
        reg, _ = study.shape.registration(study.SIZE, study.SIZE_PLAN)
        path = study.SIZE + "/evidence/"
        host = study.model.decode_report(study.registered(path + "cloud.json", study.SIZE_PLAN.primary))
        raw = study.registered(path + "guest.tar.gz", host["raw"]["local_sha256"])
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            trials = list(map(study.model.decode_report, archive.extractfile("output/trials.jsonl")))
        for arm, key, bad in (("native", "mode", "both"), ("native", "rep", True),
                              ("native", "cpu_ns", 0), ("candidate", "mode", "native")):
            i = next(i for i, t in enumerate(trials) if t["arm"] == arm)
            changed = trials.copy()
            changed[i] = dict(trials[i], **{key: bad})
            with self.subTest(arm=arm, key=key), self.assertRaises(ValueError):
                study.shape.samples(study.SIZE, reg, changed, study.SIZE_PLAN)

    def test_reject_bad_reference_or_sources_before_build(self):
        args = SimpleNamespace(sources=None)
        with mock.patch.object(study.order_holdout, "build", side_effect=AssertionError):
            changed = [dict(self.rows[0], expected_sha256="0" * 64), *self.rows[1:]]
            with self.assertRaisesRegex(ValueError, "different size holdout"):
                next(study.inputs(changed, args, with_oracle=True))
            with self.assertRaisesRegex(ValueError, "sources"):
                next(study.inputs(self.rows, args))
            with mock.patch.object(study.margin, "source", return_value=b"bad"), \
                    self.assertRaisesRegex(ValueError, "digest mismatch"):
                study.build_sources(None)
        self.assertEqual(study.SOURCES["one-row"][1], ["-DONE_ROW"])
        self.assertEqual(study.SOURCES["kadane"][1], ["-DSOLVER_KADANE"])
