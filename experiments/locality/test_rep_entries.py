"""REP entry controls on the registered and synthetic timings."""
from collections import Counter
from copy import deepcopy
from struct import pack, pack_into
import unittest

from experiments.locality import rep_entries as rep


class EntryCases(unittest.TestCase):
    def test_registered_replay(self):
        data = rep.revision.read(rep.ARCHIVE)
        self.assertEqual(rep.model.fingerprint(data),
                         "800ac4587043b2133d49f733d493b152fd87ed3ce01d7a2eac2ded6761e92f27")
        result = rep.score(data)
        self.assertEqual(result["launches"], 324)
        self.assertEqual(result["native_repeats"], 7)
        self.assertEqual(len(result["cases"]), 36)
        self.assertEqual(sum("native_minus_nop_ns" in r for r in result["cases"]), 24)

    def test_work_and_complete_output(self):
        specs = list(rep.cases())
        expected = {(op, size) for op in ("movsb", "stosb", "movsq", "stosq", "nop_b", "nop_q")
                    for size in (0, 16, 64, 256, 2048, 8192)}
        self.assertEqual({(s["operation"], s["bytes_per_rep"]) for s in specs}, expected)
        self.assertEqual(len({s["case"] for s in specs}), 36)
        for spec in specs:
            size, n = spec["bytes_per_rep"], spec["iterations"]
            nop = spec["operation"].startswith("nop")
            self.assertEqual(n, (64 << 20) // size if size else 1 << 22)
            self.assertEqual(spec["entries"], 0 if nop else n)
            self.assertEqual(spec["instructions"], 4128 + 6 * n)
            self.assertEqual(spec["input_sha256"], rep.benchmark.sha(pack("<II", size, n)))
            output = bytearray(b"\xff" * 8200)
            for offset in range(0, 0 if nop else size, 8):
                word = offset // 8 + 1 if spec["operation"][:4] == "movs" else 0xa5a5a5a5a5a5a5a5
                pack_into("<Q", output, offset, word)
            self.assertEqual(spec["expected_sha256"], rep.benchmark.sha(output))


def synthetic():
    rows = []
    for turn, spec, arm in rep.schedule():
        row = dict(case=spec["case"], turn=turn, arm=arm, cpu_ns=turn + 1, wall_ns=turn + 2)
        op = spec["operation"][:4]
        if arm != "native":
            row.update(instructions=spec["instructions"], movs_bytes=0, stos_bytes=0,
                       movs_entries=0, stos_entries=0)
            if op in ("movs", "stos"):
                row[op + "_bytes"] = 64 << 20 if spec["bytes_per_rep"] else 0
                row[op + "_entries"] = spec["iterations"]
        if arm == "v15":
            row.update(locality=dict(version=1, serial_pairs=0, serial_far=0,
                                     parallel_pairs=0, parallel_far=0),
                       activity=dict(dict.fromkeys(rep.model.native.ACTIVITY, 0), version=1, blocks=2,
                                     pressure_x128=60 if op == "movs" else 20),
                       rep_locality=dict(dict.fromkeys(rep.model.native.REP_LOCALITY, 0), version=1))
        rows.append(row)
    return dict(meta=rep.identity(), cpu=0, model="fixture", kernel="test", rows=rows)


class EntryReplay(unittest.TestCase):
    def test_schedule_and_timing_independence(self):
        data = synthetic()
        result = rep.score(data)
        self.assertEqual(result["launches"], 324)
        for case in result["cases"]:
            arms = Counter(r["arm"] for r in data["rows"] if r["case"] == case["case"])
            self.assertEqual(arms, {"native": 7, "v14": 1, "v15": 1})
            self.assertEqual((case["native_ns"], case["native_range_ns"]), (5, [1, 9]))
        for row in data["rows"]:
            row.update(cpu_ns=999_999_999, wall_ns=1_000_000_000)
        self.assertEqual([c["predicted_ns"] for c in result["cases"]],
                         [c["predicted_ns"] for c in rep.score(data)["cases"]])

    def test_native_pairs_use_same_turn_width_and_iterations(self):
        data = synthetic()
        for name, values in (("movsb-16", [100] * 4 + [110] * 3),
                             ("nop_b-16", [102] * 3 + [80] + [90] * 3)):
            runs = [r for r in data["rows"] if r["arm"] == "native" and r["case"] == name]
            for run, cpu in zip(runs, values, strict=True):
                run.update(cpu_ns=cpu, wall_ns=cpu + 1)
        cases = {c["case"]: c for c in rep.score(data)["cases"]}
        # The paired median differs from the difference of medians (10).
        self.assertEqual(cases["movsb-16"]["native_minus_nop_ns"], 20)
        self.assertLess(cases["stosb-16"]["native_minus_nop_ns"], 0)
        for c in cases.values():
            if c["operation"].startswith("nop"):
                self.assertEqual((c["entries"], c["total_bytes"]), (0, 0))
                self.assertNotIn("control_case", c)
                continue
            ctrl = cases[c["control_case"]]
            self.assertEqual(ctrl["operation"], "nop_b" if c["operation"].endswith("b") else "nop_q")
            for key in ("iterations", "instructions", "bytes_per_rep"):
                self.assertEqual(c[key], ctrl[key])
            self.assertEqual(c["predicted_minus_nop_ns"], c["predicted_ns"] - ctrl["predicted_ns"])

    def test_reject_wrong_identity_or_order(self):
        data = synthetic()
        for key in ("model_sha256", "cases_sha256", "source_sha256", "engine", "binary_sha256"):
            bad = deepcopy(data)
            bad["meta"][key] = "changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                rep.score(bad)
        rows = data["rows"]
        for bad in (rows[:-1], rows + rows[-1:], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                rep.score(dict(data, rows=bad))

    def test_reject_wrong_work_even_with_preserved_totals(self):
        for arm, name, change in (
            ("v14", "stosq-16", dict(stos_bytes=0, movs_bytes=64 << 20)),
            ("v15", "movsb-16", dict(movs_bytes=0, stos_bytes=64 << 20)),
            ("v14", "movsq-0", dict(instructions=4128)),
            ("v15", "stosb-0", dict(instructions=4128)),
            ("v15", "movsb-0", dict(movs_entries=0)),
            ("v15", "stosq-0", dict(stos_entries=0, movs_entries=1 << 22)),
            ("v15", "movsq-64", dict(movs_entries=float(1 << 20))),
            ("v15", "stosb-256", dict(movs_entries=False)),
            ("v15", "movsq-8192", dict(movs_entries=8191)),
            ("v14", "movsb-0", dict(movs_entries=0)),
            ("v14", "nop_b-16", dict(movs_entries=1)),
            ("v14", "nop_q-64", dict(stos_bytes=1)),
            ("v15", "nop_b-0", dict(stos_entries=1)),
            ("v15", "nop_q-8192", dict(movs_bytes=64 << 20)),
        ):
            data = synthetic()
            row = next(r for r in data["rows"] if r["arm"] == arm and r["case"] == name)
            row.update(change)
            with self.subTest(arm=arm, name=name), self.assertRaisesRegex(ValueError, "wrong REP work"):
                rep.score(data)
        data = synthetic()
        row = next(r for r in data["rows"] if r["arm"] == "v15" and r["movs_bytes"])
        row["rep_locality"]["movs_wide_bytes"] = 1
        with self.assertRaisesRegex(ValueError, "hot REP"):
            rep.score(data)

    def test_reject_pressure_drift_with_matching_exact_work(self):
        for name, pressure in (("nop_b-64", 21), ("nop_q-0", 0), ("movsq-0", 20), ("stosb-8192", 60)):
            data = synthetic()
            row = next(r for r in data["rows"] if r["arm"] == "v15" and r["case"] == name)
            row["activity"]["pressure_x128"] = pressure
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "NOP pressure"):
                rep.score(data)
