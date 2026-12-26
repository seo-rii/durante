"""Check the common four-problem deadline grid without collecting worker votes."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import (trial_limits as limits, trial_links_grid, trial_ready, trial_ready_windows as study,
               trial_routing_sum, trial_v15r1, trial_window_replay as replay)
from collect import Invalid


class ReadyWindows(TestCase):
    def test_identical_grid_and_original_controls_for_every_input(self):
        self.assertEqual(study.BATCHES, (trial_links_grid.BATCH, trial_routing_sum.BATCH))
        self.assertEqual(study.DEADLINES, (12, 20, 24, 28, 256))
        problems = ("bestsum", "rerouting", "solidtiles", "unlinking")
        selected, specs = study.registered()
        self.assertEqual(selected, {"grids": {p: list(study.DEADLINES) for p in problems}})
        self.assertEqual(study.selection(), selected)
        original = [s for batch in study.BATCHES for s in limits.registered(batch)]
        original.sort(key=lambda s: s["problem"])
        self.assertEqual(len(specs), 128)
        for row, old in zip(specs, original, strict=True):
            self.assertEqual(dict(row, fixed=old["fixed"]), old)
            self.assertEqual(tuple(row["fixed"]), study.DEADLINES)
            self.assertEqual(row["fixed"][256], old["fixed"][-1])
        hashes = {digest for row in specs for digest in row["fixed"].values()}
        self.assertEqual(len(hashes), 640)
        self.assertEqual(hashes.intersection(d for row in original for d in row["fixed"]),
                         {row["fixed"][-1] for row in original})

    def test_pinned_requests_and_common_selection(self):
        read = study.revision.read
        data = read(study.REGISTRATION)

        def changed(path):
            return data if path == study.REGISTRATION else read(path)

        with patch.object(study.revision, "read", side_effect=changed):
            # A valid-looking digest at a new deadline still needs the original pin.
            data["requests"][0]["fixed"][0] = "0" * 64
            with self.assertRaises(Invalid):
                study.registered()
            data = read(study.REGISTRATION)
            data["selection"]["grids"]["bestsum"][0] = 11
            with patch.object(study, "REQUESTS_SHA256", study.model.fingerprint(data)), self.assertRaises(Invalid):
                study.registered()

    def test_check_rejects_swapped_cases_and_changed_deadline_hashes(self):
        data = study.revision.read(study.REGISTRATION)
        rows = data["requests"]
        args = ["windows", "--check", "requests.gz", "--cpu", "2"]
        with patch("sys.argv", args), patch.object(replay, "requests", return_value=rows) as rebuild:
            study.main()
            rebuild.assert_called_once_with(Path("requests.gz"), data["selection"]["grids"], sources=study.BATCHES)
            rebuild.return_value = [rows[1], rows[0], *rows[2:]]
            with self.assertRaisesRegex(Invalid, "requests"):
                study.main()
            rebuild.return_value = rows
            rows[-1]["fixed"][2] = rows[-1]["fixed"][1]
            with self.assertRaisesRegex(Invalid, "requests"):
                study.main()

    def test_pack_requires_the_target_ready_server_before_accepting_rows(self):
        rows = study.revision.read(study.REGISTRATION)["requests"]
        with TemporaryDirectory() as tmp:
            stream, archive = Path(tmp) / "worker.jsonl", Path(tmp) / "capture.gz"
            args = ["windows", "--pack", str(stream), "--cpu", "0", "--requests", "requests.gz",
                    "--archive", str(archive)]
            with patch("sys.argv", args), patch.object(replay, "requests", return_value=rows), \
                 patch.object(limits, "read", return_value={"meta": {"cpu": 0}}):
                # Only the registered server may reach the row count check.
                for server, error in ((trial_v15r1.SERVER, "server"), (trial_ready.SERVER, "missing window pairs")):
                    stream.write_text(json.dumps({"cpu": 0, "sha256": {"server": server}}) + "\n")
                    with self.assertRaisesRegex(Invalid, error):
                        study.main()
                    self.assertFalse(archive.exists())
