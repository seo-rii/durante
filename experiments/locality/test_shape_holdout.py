"""Verify the two standalone Milan acquisitions per panel without running solvers."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import revision, shape_holdout as study


def journal(panel):
    reg, _ = study.registration(panel)
    path = panel + "/evidence/primary/"
    host = study.model.decode_report(study.registered(path + "cloud.json", study.PANELS[panel].primary))
    archive = study.registered(path + "guest.tar.gz", host["raw"]["local_sha256"])
    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as tf:
        trials = list(map(study.model.decode_report, tf.extractfile("output/trials.jsonl")))
    return reg, host, trials


class ShapeHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        excluded = {study.ARCHIVE, study.clock_holdout.ARCHIVE, study.layout_holdout.ARCHIVE,
                    study.capacity_holdout.ARCHIVE}
        read = revision.read

        def earlier(path=revision.ARCHIVE):
            if path in excluded:
                raise AssertionError("direct measurements must not supply this registration")
            return read(path)

        with mock.patch.object(revision, "read", side_effect=earlier):
            cls.rows = study.references()

    def test_later_panels_can_exclude_the_inputs_without_accessing_shape_times(self):
        prior = study.prior_pairs()
        fresh = {(r["binary_sha256"], r["input_sha256"]) for r in self.rows}
        with mock.patch.object(study, "journal", side_effect=AssertionError), \
                mock.patch.object(study, "references", side_effect=AssertionError):
            self.assertEqual(study.enrolled_pairs(), prior | fresh)

    def test_complete_native_repetitions_on_both_boots(self):
        self.assertEqual(study.model.fingerprint(self.rows), study.REFERENCE)
        self.assertEqual(len(set(r["case"] for r in self.rows)), 70)
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in self.rows}), 70)
        self.assertEqual(len(set(r["input_sha256"] for r in self.rows)), 38)
        self.assertEqual(len(set(r["binary_sha256"] for r in self.rows)), 5)
        self.assertEqual(Counter(r["solver"] for r in self.rows),
                         dict(frontier=30, residue=16, bundles=16, block8=4, radix=4))
        for field in ("gce_samples_ns", "peer_samples_ns"):
            self.assertEqual(Counter((r["panel"], len(r[field])) for r in self.rows),
                             {(study.COIN, 7): 36, (study.SHAPE, 5): 16, (study.FRONTIER, 9): 18})
            self.assertEqual(sum(len(r[field]) for r in self.rows), 494)
            self.assertTrue(all(type(ns) is int and ns > 0 and ns % 1000 == 0 for r in self.rows for ns in r[field]))

    def test_only_native_wait4_times_supply_labels(self):
        for panel in study.PANELS:
            reg, _, trials = journal(panel)
            changed = [r if r["arm"] == "native" else dict(r, cpu_ns=1000, user_us=1, system_us=0)
                       for r in trials]
            times = study.samples(panel, reg, changed)
            for row in self.rows:
                if row["panel"] == panel:
                    self.assertEqual(times[row["pattern"], row["solver"]], row["gce_samples_ns"])

    def test_reject_changed_schedule_or_receipt(self):
        for panel in study.PANELS:
            reg, _, trials = journal(panel)
            index = next(i for i, t in enumerate(trials) if i and t["arm"] == "native")
            trial = trials[index]
            for key, value in (("index", True), ("rep", True), ("mode", "both"), ("arm", "candidate"),
                               ("pid", trials[index - 1]["pid"]), ("start_ns", trials[index - 1]["end_ns"] - 1),
                               ("system_us", False), ("cpu_ns", trial["cpu_ns"] + 1), ("features", {}),
                               ("stdout_sha256", "0" * 64)):
                changed = trials.copy()
                changed[index] = dict(trial, **{key: value})
                with self.subTest(panel=panel, field=key), self.assertRaises(ValueError):
                    study.samples(panel, reg, changed)
            with self.assertRaises(ValueError):
                study.samples(panel, reg, trials[:-1])
            # Even an arm that contributes no CPU label must retain its
            # original position and role in the registered schedule.
            changed = [dict(t, mode="other") if t["arm"] != "native" else t for t in trials]
            with self.assertRaises(ValueError):
                study.samples(panel, reg, changed)

    def test_reject_substituted_host_or_registration(self):
        panel = study.FRONTIER
        reg, host, _ = journal(panel)
        for group, field, value in (("raw", "boot_sha256", "0" * 64), ("raw", "rows", 1),
                                    ("platform", "cpu_platform", "AMD Rome"), ("platform", "threads_per_core", True),
                                    ("registration", "commit", "0" * 40), ("registration", "payload_sha256", "0" * 64),
                                    ("guest_exit", "returncode", 1)):
            other = deepcopy(host)
            other[group][field] = value
            with self.subTest(group=group, field=field), self.assertRaises(ValueError):
                study.journal(panel, reg, "primary", other)
        with self.assertRaises(ValueError):
            study.journal(panel, reg, "repeat", host)

    def test_build_checks_before_compilation(self):
        with mock.patch.object(study.order_holdout, "build", side_effect=AssertionError):
            args = SimpleNamespace(sources=None)
            mismatched = [dict(self.rows[0], input_sha256="0" * 64), *self.rows[1:]]
            with self.assertRaisesRegex(ValueError, "different shape holdout"):
                next(study.inputs(mismatched, args, with_oracle=True))
            with self.assertRaisesRegex(ValueError, "sources"):
                next(study.inputs(self.rows, args))
            with mock.patch.object(study.deadline, "read", return_value=b"changed"):
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    study.build_sources(None)
        self.assertEqual(study.build_spec("frontier")[1], study.orders.FLAGS)
        self.assertIn("-march=x86-64-v2", study.build_spec("radix")[1])
        self.assertIn("-DBLOCK_SIZE=8", study.build_spec("block8")[1])
