"""Check the data sent to the row comparison viewer without loading the archives."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from . import row_view, trial_entry as entry, trial_final_rows, trial_view, trial_xor_count
from collect import Invalid


def readings(offset):
    return dict(base=[dict(worker_ns=offset + i) for i in (2, 1)],
                plus=[dict(worker_ns=offset + i) for i in (4, 3)])


def controls():
    return {cpu: {"walk/a": dict(readings(cpu * 10),
                                 native=[cpu * 100 + n for n in (96, 32, 4, 200, 40, 10, 3, 80)])}
            for cpu in (2, 1)}


class RowView(TestCase):
    def test_paired_order_repeats_and_votes(self):
        groups = {cpu: {"z": readings(cpu * 10), "a/b-1": readings(cpu * 10 + 100),
                        "unmatched": readings(400)} for cpu in (3, 0)}
        limits = {("z", 4): entry.votes.AC, ("a/b-1", 2): entry.votes.TLE, ("a/b-1", 4): None}
        rows = row_view.paired_rows(groups, limits, {"z": 80, "a/b-1": 400})
        self.assertEqual(rows, [
            ["a/b-1", [[100, 102, 101, 104, 103], [100, 132, 131, 134, 133]], {2: True, 4: None}],
            ["z", [[20, 2, 1, 4, 3], [20, 32, 31, 34, 33]], {4: False}],
        ])
        self.assertIs(rows[0][2][2], True)
        self.assertIs(rows[1][2][4], False)

    def test_missing_references_cpus_and_repeats(self):
        groups = {cpu: {"a": readings(10), "b": readings(20)} for cpu in (0, 3)}
        limits = {("a", 4): entry.votes.AC}
        for times in ({"b": 400}, {"a": 400, "b": 80}, {"a": 401}, {"a": 4 * 2**53}):
            with self.subTest(times=times), self.assertRaises(Invalid):
                row_view.paired_rows(groups, limits, times)
        with self.assertRaises(Invalid):
            row_view.paired_rows({0: groups[0]}, limits, {"a": 400})
        for count in (1, 3):
            groups[3]["a"]["plus"] = [dict(worker_ns=19)] * count
            with self.assertRaises(Invalid):
                row_view.paired_rows(groups, limits, {"a": 400})

    def test_case_names_safe_for_export(self):
        for name in ("=1", "+1", "-1", "@x", "<b>", "a,b", "a\n", "a/b<script>"):
            groups = {cpu: {name: readings(10)} for cpu in (0, 3)}
            with self.subTest(name=name), self.assertRaises(Invalid):
                row_view.paired_rows(groups, {(name, 4): entry.votes.AC}, {name: 400})

    def test_native_medians_stay_on_each_control_cpu(self):
        self.assertEqual(row_view.control_rows(controls()),
                         [["walk/a", [[136, 12, 11, 14, 13], [236, 22, 21, 24, 23]]]])

    def test_controls_require_identical_cases_and_eight_native_times(self):
        groups = controls()
        groups[2]["walk/b"] = groups[2].pop("walk/a")
        with self.assertRaises(Invalid):
            row_view.control_rows(groups)
        for count in (7, 9):
            groups = controls()
            groups[1]["walk/a"]["native"] = [140] * count
            with self.assertRaises(Invalid):
                row_view.control_rows(groups)
        for value in (9, 0, True):
            groups = controls()
            groups[1]["walk/a"]["native"] = [8] * 4 + [value] * 4
            with self.assertRaises(Invalid):
                row_view.control_rows(groups)

    def test_reversed_cpus_cannot_relabel_table_or_export(self):
        for name, panel in (("paired", entry.ENTRY), ("walk", row_view.row_origins.PANEL)):
            study = SimpleNamespace(CLIENTS=panel.clients, PANELS={name: replace(panel, cpus=panel.cpus[::-1])})
            with self.assertRaisesRegex(Invalid, "CPU order"):
                row_view.comparison("id", "title", "change", study, None, {}, {}, {}, {})

    def test_endpoint_panels_use_their_own_cpu_order_and_native_reference(self):
        panels = row_view.endpoint_sets(row_view.model.read_model())
        self.assertEqual(set(panels), {"branchWorker", "xorLocal", "xorWorker", "xorCount"})
        for panel in panels.values():
            self.assertEqual(panel["cpus"], (1, 2))
            self.assertEqual(len(panel["data"]), 24)
        for key, split in (("branchWorker", 7), ("xorWorker", 8)):
            cases = panels[key]["data"]
            self.assertEqual(sum(v is None for _, _, votes in cases for v in votes.values()), split)
            for _, (a, b), votes in cases:
                self.assertEqual(a[0], b[0])
                self.assertEqual(set(votes), {2, 4, 8, 16, 32, 64, 128, 256})
        for local, worker in zip(panels["xorLocal"]["data"], panels["xorWorker"]["data"], strict=True):
            self.assertEqual(len(local), 2)
            self.assertEqual(local[0], worker[0])
            for a, b in zip(local[1], worker[1], strict=True):
                self.assertEqual(a[1:], b[1:])
        self.assertTrue(all(len(r) == 2 for r in panels["xorCount"]["data"]))
        with patch.object(trial_xor_count, "PANEL", replace(trial_xor_count.PANEL, cpus=(2, 1))), \
             self.assertRaisesRegex(Invalid, "protocol"):
            row_view.endpoint_sets(row_view.model.read_model())
        self.assertEqual(trial_final_rows.CLIENTS, trial_xor_count.PANEL.clients)

    def test_entry_point_escapes_titles_and_preserves_an_existing_file(self):
        versions = [dict(title="비교 </script><b>")]
        with TemporaryDirectory() as folder, patch.object(row_view, "versions", return_value=versions):
            path = Path(folder) / "report.html"
            with patch("sys.argv", ["trial_view", "--row-history", str(path)]):
                trial_view.main()
                html = path.read_text(encoding="utf-8")
                with self.assertRaises(FileExistsError):
                    trial_view.main()
                self.assertEqual(path.read_text(encoding="utf-8"), html)
        payload = html.split('<script id="payload" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", payload)
        self.assertEqual(json.loads(payload), dict(versions=versions))
