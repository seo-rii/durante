"""Verify the original working-set records without launching any guest."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from experiments.locality import working_set as ws
from experiments.locality.test_fixtures import activity_v2


def synthetic_run(row):
    native = ws.model.native
    return dict({k: row[k] for k in ws.revision.JOIN}, arm="v15", cpu_ns=1, wall_ns=2,
                instructions=100, movs_bytes=0, stos_bytes=0, movs_entries=0, stos_entries=0,
                activity=dict.fromkeys(native.ACTIVITY, 0) | activity_v2(),
                rep_locality=dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1),
                locality=dict(dict.fromkeys(native.COUNTERS, 0), version=1))


class Replay(TestCase):
    def test_registered_capture(self):
        data = ws.revision.read(ws.ARCHIVE)
        self.assertEqual(ws.model.fingerprint(data),
                         "a9f3abcfb0f05153344934054a30eaf2d0f04b323444bea118bac2e31a4116b7")
        self.assertEqual(ws.references(), data["reference"])
        result = ws.score(data)
        self.assertEqual(result["measured"], 16)
        self.assertEqual(result["calibration_excluded"], 3)
        self.assertEqual(result["all"]["n"], 13)
        self.assertEqual(result["all"]["at_least_100ms"]["n"], 8)


class Registered(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = ws.references()
        engine = patch.object(ws.revision, "engine", return_value={"client": "synthetic"})
        engine.start()
        cls.addClassCleanup(engine.stop)
        cls.data = dict(reference=cls.rows, meta=ws.identity(), cpu=1, host="test",
                        measured=list(map(synthetic_run, cls.rows)))

    def test_complete_plan_and_direct_native_rounds(self):
        rows = ws.validate(self.data)
        self.assertEqual(Counter(r["cohort"] for r in rows), dict(prospective=9, previous=4, calibration=3))
        for field, n in (("case", 16), ("input_sha256", 16), ("binary_sha256", 3), ("source_sha256", 3)):
            self.assertEqual(len({r[field] for r in rows}), n)
        mixed = []
        for row in rows:
            samples, limits = row["gce_samples_ns"], row["limits_ms"]
            self.assertEqual(ws.benchmark.sha(row["stdin"].encode()), row["input_sha256"])
            self.assertEqual((len(samples), len(limits)), (0, 0) if row["cohort"] == "calibration" else (9, 4))
            self.assertTrue(all(type(t) is int and t > 0 and t % 1000 == 0 for t in samples))
            mixed.extend((row["case"], ms) for ms in limits if min(samples) <= ms * 1_000_000 < max(samples))
        self.assertEqual(mixed, [("fenwick/intermediate_low", 175), ("window/quarter_table", 60)])

    def test_reject_altered_evidence_or_incomplete_measurements(self):
        for key, value in (("stdin", "0\n"), ("expected_sha256", "0" * 64),
                           ("gce_samples_ns", []), ("limits_ms", [1])):
            data = deepcopy(self.data)
            data["reference"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                ws.validate(data)
        for key, value in (("meta", dict(self.data["meta"], clock=1)),
                           ("measured", self.data["measured"][1:]),
                           ("measured", self.data["measured"][::-1])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ws.validate(self.data | {key: value})

    def test_reject_wrong_binary(self):
        row = dict(self.rows[0], problem="model.json")
        with self.assertRaisesRegex(ValueError, "ELF"):
            list(ws.inputs([row], ws.model.HERE))


class WorkingSet(TestCase):
    def test_strict_deadline_and_split_votes(self):
        at, late = 10_000_000, 10_000_001
        rows = [dict(gce_samples_ns=[at] * i + [late] * (9 - i), limits_ms=[10]) for i in (9, 0, 5, 4)]
        self.assertEqual(ws.deadlines(rows, [at, late, late, at]), dict(
            majority=dict(n=4, correct=2, false_timeouts=1, missed_timeouts=1),
            unanimous=dict(n=2, correct=2, false_timeouts=0, missed_timeouts=0)))
        with self.assertRaises(ValueError):
            ws.deadlines(rows, [late])

    def test_compare_only_constant_operation_count_and_mode_on_the_same_binary(self):
        rows = [dict(case=i, binary_sha256=elf, stdin=args, gce_samples_ns=[i + 1] * 9)
                for i, (elf, args) in enumerate([("a", "16 40 1"), ("b", "4 40 1"), ("a", "8 15 1"),
                                                  ("a", "4 40 0"), ("a", "2 40 1")])]
        group, = ws.scaling(rows, [10, 11, 12, 13, 14])
        self.assertEqual(group["operations"], 40)
        self.assertEqual([(p["case"], p["entries"], p["predicted_ns"]) for p in group["points"]],
                         [(4, 2, 14), (0, 16, 10)])

    def test_old_calibration_inputs_never_supply_a_price_or_reference(self):
        rows = [dict(cohort="calibration")]
        for name, ns, work in (("small", 20_000_000, 30_000_000), ("large", 120_000_000, 120_000_000)):
            row = dict(case=name, stdin="1 2", binary_sha256=name, input_sha256=name)
            rows.append(dict(synthetic_run(row), instructions=work, stdin=row["stdin"], cohort="previous",
                             gce_samples_ns=[ns] * 9, limits_ms=[30]))
        prices = {"prices": {"instructions": ws.model.TICKS}}
        with patch.object(ws, "validate", return_value=rows), \
                patch.object(ws.model, "read_model", return_value=prices) as load:
            result = ws.score({})
        load.assert_called_once_with()
        self.assertEqual(result["all"]["within_30pct"], 1)
        self.assertEqual(result["all"]["within_30pct_or_10ms"], 2)
        self.assertEqual(result["calibration_excluded"], 1)
