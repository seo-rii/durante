"""Exercise the new deadline replay with in-memory programs and synthetic worker replies."""
import base64
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from . import trial_window_replay as study
from collect import Invalid

w = study.worker


class Selection(TestCase):
    def test_pick_the_nearest_new_integer_using_the_worst_repeat_and_break_ties_down(self):
        # The midpoint of 2.1 and 5.9 is already on the old grid.
        under = dict(additional=True, missed=True, peaks_ns=[1, 1, 1, 2_100_000], native_low_ns=5_900_000,
                     first_ms=3, last_ms=5, grid_ms=[2, 4, 16])
        over = dict(additional=True, missed=False, peaks_ns=[14_000_000] * 3 + [10_900_000],
                    native_high_ns=6_100_000, first_ms=7, last_ms=10, grid_ms=[2, 4, 16])
        rows = {"p/d": dict(over, native_high_ns=6_100_001), "p/c": over, "p/b": under,
                "p/a": under, "q/a": dict(under, grid_ms=[2, 4, 32]), "r/x": dict(additional=False)}
        selected = study.plan(rows)
        self.assertEqual(selected["grids"], {"p": [3, 8, 9, 16], "q": [3, 32]})
        self.assertEqual(list(selected["targets"]), ["p/a", "p/b", "p/c", "p/d", "q/a"])
        self.assertEqual(selected["targets"]["p/a"], dict(ms=3, miss=True, window=[3, 5], control=16))
        self.assertEqual(selected["targets"]["p/c"], dict(ms=8, miss=False, window=[7, 10], control=16))
        self.assertEqual(selected["targets"]["p/d"]["ms"], 9)
        with patch.object(study.windows, "load", return_value=({}, {})), \
             patch.object(study.windows, "windows", return_value=rows) as select, \
             patch.object(study, "PLAN_SHA256", study.model.fingerprint(selected)):
            self.assertEqual(study.selection(), selected)
            select.assert_called_once_with({}, {}, "installed")
            rows["p/d"] = over
            with self.assertRaisesRegex(Invalid, "selection"):
                study.selection()

    def test_three_rounds_rotate_the_lead_and_balance_each_limit_across_cpus(self):
        for width in range(2, 6):
            deadlines = [1, 3, 7, 12, w.LIMIT][:width]
            for pair in range(6):
                leads = Counter()
                for cpu in (0, 2):
                    runs = list(w.window_schedule(pair, deadlines, cpu))
                    self.assertEqual(Counter(runs), {(2 * pair + i, ms): 3 for i in (0, 1) for ms in deadlines})
                    first = runs[::2]
                    for (index, ms), (other, limit) in zip(first, runs[1::2], strict=True):
                        self.assertEqual((index ^ 1, ms), (other, limit))
                    leads.update(first)
                    for ms in deadlines:
                        a, b, c = [i for i, limit in first if limit == ms]
                        self.assertEqual((b, c), (a ^ 1, a))
                    for turn in range(3):
                        order = [ms for _, ms in first[turn * width:(turn + 1) * width]]
                        axis = deadlines if cpu == 0 else deadlines[::-1]
                        step = (pair + turn) % width
                        self.assertEqual(order, axis[step:] + axis[:step])
                self.assertEqual(leads, Counter(runs))

    def test_no_illegal_grid_or_cpu(self):
        for values in (None, [], [1], list(range(1, 7)), [0, 1], [1, w.LIMIT + 1],
                       [1, 1], [2, 1], [True, 2], [1, 2.0], (1, 2)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                list(w.window_schedule(0, values, 0))
        for pair, cpu in ((0, False), (0, 1), (0, 2.0), (False, 0), (-1, 2)):
            with self.assertRaises(ValueError):
                list(w.window_schedule(pair, [1, 2], cpu))

    def test_panels_select_all_four_builds_before_reconstructing_packets(self):
        panels = tuple(SimpleNamespace(STUDY=SimpleNamespace(inputs=Path(f"{p}-inputs.json.gz"))) for p in "zyx")
        batch = study.limits.Batch("mock", panels, {}, "", {})
        specs = [dict(problem=p, label=f"{c}-{m}/0", method=m, input_sha256=p, expected_sha256=p, input_bytes=1,
                      binary_sha256=f"{p}-{c}-{m}") for p in "zyx" for c in ("gcc", "rust") for m in "ab"]
        with patch.object(study.phase_summary, "HISTORY", {"old": batch}), \
             patch.object(study.trial_prospective, "BATCHES", {}), \
             patch.object(study.limits, "registered", return_value=specs):
            chosen = list(study.panels({"z": [1, 2], "x": [3, 4]}))
            self.assertEqual([p for p, _, _ in chosen], ["x", "z"])
            for p, selected, rows in chosen:
                self.assertEqual(len(selected.panels), 1)
                self.assertEqual(selected.studies, {p: selected.panels[0].STUDY})
                self.assertEqual(rows, [s for s in specs if s["problem"] == p])
            with self.assertRaisesRegex(Invalid, "unknown"):
                list(study.panels({"missing": [1, 2]}))
            with patch.dict(study.trial_prospective.BATCHES, repeated=batch), \
                 self.assertRaisesRegex(Invalid, "duplicate"):
                list(study.panels({"z": [1, 2]}))
            specs.pop()
            with self.assertRaisesRegex(Invalid, "incomplete"):
                list(study.panels({"x": [1, 2]}))


def line(value):
    return w.canonical(value) + b"\n"


class WindowReplay(TestCase):
    def setUp(self):
        self.grid = [3, 9, 16]
        self.grids = {"p": self.grid}
        self.binaries = {w.digest(bytes([i])): base64.b64encode(bytes([i])).decode() for i in range(4)}
        self.header = dict(deadlines=self.grid, binaries=self.binaries)
        self.specs, self.packets, self.fixed, self.inputs = [], [], [], []
        # Two inputs share all four binaries. The second answer exceeds 4096 bytes.
        for sample, answer in enumerate(("7\n", "한" * 1400)):
            for i, (key, encoded) in enumerate(self.binaries.items()):
                case = dict(language="CPP20" if i < 2 else "RUST2024", stdin=f"{sample}\0\n", expected_stdout=answer)
                self.inputs.append([key, case])
                size = max(4096, len(answer.encode()))
                body = w.request(case, encoded, True, w.LIMIT, output_bytes=size)
                self.packets.append(body + b"\n")
                fixed = {ms: w.digest(w.request(case, encoded, False, ms, output_bytes=size)) for ms in self.grid}
                self.fixed.append(fixed)
                self.specs.append(dict(problem="p", case=f"p/b{i}/{sample}", packet=w.digest(body), binary_sha256=key,
                                       expected_sha256=w.digest(answer.encode()), fixed=[fixed[16]]))
        self.lines = [line(self.header), *(line(self.inputs[i:i + 2]) for i in range(0, 8, 2)), b"\n"]
        self.bound = [dict(s, fixed=f) for s, f in zip(self.specs, self.fixed, strict=True)]
        self.requests = [dict(case=s["case"], fixed=list(s["fixed"].values())) for s in self.bound]
        self.enterContext(patch.object(study, "panels", return_value=[("p", None, self.specs)]))

    def test_prepare_and_rebuild_original_packets_including_utf8_lengths(self):
        def original(path, batch):
            with gzip.open(path, "xb") as stream:
                stream.writelines(self.packets)
            return self.specs

        with TemporaryDirectory() as tmp, patch.object(study.limits, "generate", side_effect=original):
            path = Path(tmp) / "requests.gz"
            study.prepare(path, self.grids)
            self.assertEqual(gzip.decompress(path.read_bytes()), b"".join(self.lines))
            self.assertEqual(study.requests(path, self.grids), self.requests)
            with self.assertRaises(FileExistsError):
                study.prepare(path, self.grids)
            for changed in ([line(dict(self.header, deadlines=[3, 7, 16])), *self.lines[1:]],
                            [self.lines[0], self.lines[2], self.lines[1], *self.lines[3:]],
                            self.lines[:-2] + [b"\n"], self.lines * 2):
                path.write_bytes(gzip.compress(b"".join(changed)))
                with self.assertRaises(ValueError):
                    study.requests(path, self.grids)

    def test_sections_are_separate_canonical_and_complete(self):
        pairs = list(w.window_pairs(iter(self.lines * 2)))
        self.assertEqual([body for grid, lines in pairs for body in lines], self.packets * 2)
        key, case = self.inputs[0]
        for bad in (self.lines[:-1], [*self.lines[:2], b"\n"], [b" " + self.lines[0], *self.lines[1:]],
                    [line(dict(self.header, extra=True)), *self.lines[1:]],
                    [line(dict(self.header, deadlines=[3.0, 9, 16])), *self.lines[1:]],
                    [line(dict(self.header, binaries={key: "AA=="})), *self.lines[1:]]):
            with self.assertRaises(ValueError):
                list(w.window_pairs(iter(bad)))
        for pair in (self.inputs[:1], self.inputs[:3], [["unknown", case], self.inputs[1]],
                     [[key, dict(case, extra=True)], self.inputs[1]]):
            with self.assertRaises(ValueError):
                list(w.window_pairs(iter([self.lines[0], line(pair), *self.lines[2:]])))

    def test_registered_hashes_bind_selection_order_controls_and_unique_requests(self):
        selection = dict(grids=self.grids, targets={})
        data = dict(selection=selection, requests=self.requests)

        def read(items, fingerprint=None):
            with patch.object(study.revision, "read", return_value=items), \
                 patch.object(study, "PLAN_SHA256", study.model.fingerprint(selection)), \
                 patch.object(study, "REQUESTS_SHA256", fingerprint or study.model.fingerprint(items)):
                return study.registered()

        self.assertEqual(read(data), (selection, self.bound))
        with self.assertRaisesRegex(Invalid, "registration"):
            read(data, "0" * 64)
        with self.assertRaisesRegex(Invalid, "plan"):
            read(dict(data, selection=dict(selection, targets={"p/b0": {}})))
        for rows in (self.requests[::-1], self.requests[:-1], self.requests + self.requests):
            with self.assertRaises(ValueError):
                read(dict(data, requests=rows))
        for position, digest in ((0, "bad"), (0, self.fixed[0][9]), (0, self.fixed[1][3]), (-1, "0" * 64)):
            changed = deepcopy(data)
            changed["requests"][0]["fixed"][position] = digest
            with self.assertRaises(Invalid):
                read(changed)

    def test_check_rebuilds_each_digest_and_registration_cannot_overwrite_a_file(self):
        selected = dict(grids=self.grids, targets={})
        with patch("sys.argv", ["replay", "--check", "in.gz", "--cpu", "2"]), \
             patch.object(study, "registered", return_value=(selected, self.bound)), \
             patch.object(study, "requests", return_value=self.requests) as rebuild:
            study.main()
            rebuild.assert_called_once_with(Path("in.gz"), self.grids, sources=None)
            rebuild.return_value = self.requests[::-1]
            with self.assertRaisesRegex(Invalid, "requests"):
                study.main()
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "existing.gz"
            out.write_bytes(b"preserve")
            with patch.object(study, "selection", side_effect=AssertionError("unexpected registration")), \
                 patch("sys.stderr"), patch("sys.argv", ["replay", "--register", "in.gz", "--archive", str(out)]), \
                 self.assertRaises(SystemExit):
                study.main()
            self.assertEqual(out.read_bytes(), b"preserve")

    def replay(self, cpu):
        calls = []

        def execute(body):
            calls.append(body)
            request = json.loads(body)
            self.assertNotIn("work_measurement", request)
            ms = request["limits"]["time_ms"]
            # Equality passes. At the lowest deadline the final wait goes one ns over.
            over = ms == 3
            ns = ms * 1_000_000 + int(over)
            accounting = dict(wait_target_ns=ns, wait_user_ns=ns, wait_system_ns=0, selected_source="wait_rusage",
                              process_clock_peak_ns=ns - 1, rusage_baseline_ns=0, process_clock_baseline_ns=0)
            result = dict(stdout=request["expected_stdout"], status=w.TLE if over else w.AC, exit_code=0,
                          verdict_source="cpu_time_final" if over else "stdout", cpu_accounting=accounting,
                          cpu_time_ns=ns, cpu_time_ms=ms + int(over))
            return w.digest(f"{cpu}/{len(calls)}".encode()), result

        with patch.object(w, "execute", side_effect=execute), patch("builtins.print") as emit:
            w.replay_windows(iter(self.lines), cpu)
        self.assertEqual((len(calls), len(set(calls))), (72, 24))
        rows = [json.loads(call.args[0]) for call in emit.call_args_list]
        return dict(meta=dict(cpu=cpu, sha256=dict(server=study.trial_v15r1.SERVER)), rows=rows)

    def test_replay_never_reuses_a_receipt_and_checks_both_processors(self):
        seen = set()
        for cpu in (0, 2):
            data = self.replay(cpu)
            with patch.object(study.limits, "read", return_value=dict(meta=dict(cpu=cpu))):
                self.assertEqual(study.validate(data, cpu, self.bound, seen), 72)
                with self.assertRaisesRegex(Invalid, "reused"):
                    study.validate(data, cpu, self.bound, seen)
        self.assertEqual(len(seen), 144)

    @patch.object(study.limits, "read", return_value=dict(meta=dict(cpu=0)))
    def test_validate_rejects_missing_reordered_or_changed_evidence(self, _):
        original = self.replay(0)
        different = deepcopy(self.bound)
        different[1]["fixed"].pop(3)
        with self.assertRaisesRegex(Invalid, "paired"):
            study.validate(original, 0, different, set())
        for cpu in (False, 1, 2.0):
            with self.assertRaisesRegex(Invalid, "CPU"):
                study.validate(original, cpu, self.bound, set())
        for change in (
            lambda d: d["meta"].update(cpu=False),
            lambda d: d["meta"]["sha256"].update(server="0" * 64),
            lambda d: d["rows"].pop(),
            lambda d: d["rows"].reverse(),
            lambda d: d["rows"][0]["trials"].pop(),
            lambda d: d["rows"][0]["trials"].reverse(),
        ):
            data = deepcopy(original)
            change(data)
            with self.assertRaises(ValueError):
                study.validate(data, 0, self.bound, set())
        for change in (
            lambda r: r.update(index=False),
            lambda r: r.update(elapsed_ns=0),
            lambda r: r["receipt"].update(request_sha256="0" * 64),
            lambda r: r["receipt"].update(stdout_sha256="0" * 64),
            lambda r: r["receipt"]["result"].update(cpu_time_ms=0),
            lambda r: r["receipt"]["result"]["cpu_accounting"].update(selected_source="process_clock"),
        ):
            data = deepcopy(original)
            trial = next(t for t in data["rows"][0]["trials"] if t["limit_ms"] == 16 and t["index"] == 0)
            change(trial)
            with self.assertRaises(ValueError):
                study.validate(data, 0, self.bound, set())
