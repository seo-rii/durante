"""Check archived standalone receipts and fixture identity without running solvers."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import inventory_holdout as study, revision, shape_holdout as shape, transfer
from experiments.locality.archive_panel import digest


def primary(panel):
    plan = study.PANELS[panel]
    reg, _ = shape.registration(panel, plan)
    folder = f"{panel}/evidence/primary/"
    host = study.model.decode_report(shape.registered(folder + "cloud.json", plan.primary))
    data = shape.registered(folder + "guest.tar.gz", host["raw"]["local_sha256"])
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        trials = list(map(study.model.decode_report, archive.extractfile("output/trials.jsonl")))
    return reg, host, trials


class InventoryHoldout(TestCase):
    @classmethod
    def setUpClass(cls):
        # Enrollment needs only the registered identities of the prior shape
        # cohort. Neither set of direct measurements may supply any labels.
        read = revision.read

        def earlier(path=revision.ARCHIVE):
            if path in (study.ARCHIVE, shape.ARCHIVE):
                raise AssertionError("direct measurements cannot supply registrations")
            return read(path)

        with mock.patch.object(revision, "read", side_effect=earlier), \
                mock.patch.object(shape, "references", side_effect=AssertionError):
            cls.prior = shape.enrolled_pairs()
            with mock.patch.object(shape, "enrolled_pairs", return_value=cls.prior):
                cls.rows = study.references()

    def test_distinct_inputs_and_native_repetitions(self):
        transfer.check_reference(study, self.rows)
        self.assertEqual(len(self.prior), 3261)
        self.assertEqual(len(study.workloads()), 96)
        self.assertEqual(len(self.rows), 67)
        self.assertEqual(Counter(r["solver"] for r in self.rows), dict(frontier=37, residue=21, bundles=9))
        self.assertEqual(Counter(r["original_split"] for r in self.rows),
                         {None: 12, "fresh": 15, "calibration": 4, "holdout": 36})
        binaries = {r["binary_sha256"] for r in self.rows}
        inputs = Counter(r["input_sha256"] for r in self.rows)
        self.assertEqual(len(binaries), 3)
        self.assertTrue(binaries <= {binary for binary, _ in self.prior})
        self.assertTrue(inputs.keys().isdisjoint(value for _, value in self.prior))
        self.assertEqual(Counter(inputs.values()), {1: 40, 3: 9})
        self.assertFalse(any(r["pattern"] == "loop-large-modular" for r in self.rows))
        for field in ("gce_samples_ns", "peer_samples_ns"):
            self.assertEqual(Counter((r["panel"], len(r[field])) for r in self.rows),
                             {(study.TRANSFER, 5): 12, (study.LOOP, 5): 15, (study.SHORT, 9): 16,
                              (study.FILL, 9): 12, (study.FALLBACK, 7): 12})
            self.assertEqual(sum(len(r[field]) for r in self.rows), 471)
            self.assertTrue(all(type(v) is int and v > 0 and v % 1000 == 0 for r in self.rows for v in r[field]))

    def test_prior_stdin_is_excluded_before_opening_journals(self):
        previous = self.prior | {("0" * 64, self.rows[0]["input_sha256"])}
        with mock.patch.object(shape, "enrolled_pairs", return_value=self.prior), \
                mock.patch.object(shape, "journals", side_effect=AssertionError):
            pairs = study.enrolled_pairs()
            self.assertEqual(pairs - self.prior, {(r["binary_sha256"], r["input_sha256"]) for r in self.rows})
            with self.assertRaisesRegex(ValueError, "unexpected inventory overlap"):
                study.selected(previous)

    def test_profile_and_candidate_times_are_ignored(self):
        for panel, plan in study.PANELS.items():
            reg, _, trials = primary(panel)
            changed = [t if t["arm"] == "native" else dict(t, user_us=1, system_us=0, cpu_ns=1000) for t in trials]
            times = shape.samples(panel, reg, changed, plan)
            self.assertEqual(len(times), plan.pairs)
            for row in self.rows:
                if row["panel"] == panel:
                    self.assertEqual(times[row["pattern"], row["solver"]], row["gce_samples_ns"])

    def test_excluded_history_and_reused_input_are_still_checked(self):
        panel, plan = study.LOOP, study.PANELS[study.LOOP]
        reg, _, trials = primary(panel)
        self.assertEqual(sum(c["split"] == "history" for c in reg["cases"]), 26)
        times = shape.samples(panel, reg, trials, plan)
        self.assertEqual(set(times), {(c["case"], c["solver"]) for c in reg["cases"] if c["split"] == "fresh"})
        reused = next(i for i, t in enumerate(trials) if t["graph"] == "loop-large-modular" and t["arm"] == "native")
        for i, changes in ((0, dict(arm="native", mode="native")), (0, dict(rep=True)), (1, dict(pid=trials[0]["pid"])),
                           (1, dict(graph=trials[0]["graph"], solver=trials[0]["solver"])),
                           (reused, dict(stdout_sha256="0" * 64)), (reused, dict(system_us=False)),
                           (reused, dict(cpu_ns=trials[reused]["cpu_ns"] + 1))):
            bad = trials.copy()
            bad[i] = dict(trials[i], **changes)
            with self.subTest(index=i, fields=list(changes)), self.assertRaises(ValueError):
                shape.samples(panel, reg, bad, plan)
        duplicate = dict(reg, cases=[reg["cases"][0], *reg["cases"][:-1]])
        with self.assertRaisesRegex(ValueError, "registration"):
            shape.samples(panel, duplicate, trials, plan)
        with self.assertRaises(ValueError):
            shape.samples(panel, reg, trials[:-1], plan)

    def test_explicit_order_and_host_identity(self):
        panel, plan = study.FILL, study.PANELS[study.FILL]
        reg, host, trials = primary(panel)
        with self.assertRaisesRegex(ValueError, "order"):
            shape.samples(panel, {k: v for k, v in reg.items() if k != "order"}, trials, plan)
        for field, key, value in (("platform", "threads_per_core", True), ("raw", "boot_sha256", "0" * 64),
                                  ("registration", "commit", "0" * 40), ("guest_exit", "returncode", 1)):
            bad = deepcopy(host)
            bad[field][key] = value
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                shape.journal(panel, reg, "primary", bad, plan)
        for group, key in (("identity", "disk"), ("identity", "instance"), ("raw", "boot_sha256")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "reused shape host"):
                shape.journals(panel, reg, plan, {(key, host[group][key])})

    def test_build_checks_and_oracle_packets(self):
        args = SimpleNamespace(sources="pinned")
        files = {shape.build_spec(name)[0]: sha.encode() for name, sha in study.SOURCES.items()}

        def build(args, path, flags, key):
            row = next(r for r in self.rows if r["binary_sha256"] == key)
            self.assertEqual(flags, shape.orders.FLAGS)
            self.assertEqual(path.read_bytes(), row["source_sha256"].encode())
            return key.encode()

        with mock.patch.object(shape, "build_sources", return_value=files), \
                mock.patch.object(shape.order_holdout, "build", side_effect=build) as compiler:
            packets = list(study.inputs(self.rows, args, with_oracle=True))
            self.assertEqual(compiler.call_count, 3)
            self.assertEqual(list(study.inputs(self.rows, args)), [p[:3] for p in packets])
        for r, elf, data, answer in packets:
            self.assertEqual(elf, r["binary_sha256"].encode())
            self.assertEqual(digest(data), r["input_sha256"])
            self.assertEqual(digest(answer), r["expected_sha256"])
        bad = [dict(self.rows[0], expected_sha256="0" * 64), *self.rows[1:]]
        with self.assertRaisesRegex(ValueError, "different inventory holdout"):
            next(study.inputs(bad, args))
        with self.assertRaisesRegex(ValueError, "sources"):
            next(study.inputs(self.rows, SimpleNamespace(sources=None)))
