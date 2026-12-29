"""Keep startup cost, serial guest cost and estimate equality separate."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import trial_cache_cost as study
from collect import Invalid


class BytecodePlan(TestCase):
    def test_single_build_groups_keep_all_inputs_and_orders_on_both_cpus(self):
        one, three = (list(study.schedule(cpu)) for cpu in study.elf.CPUS)
        self.assertEqual((len(one), len(three)), (288, 288))
        expected = Counter(s["name"] for s in study.study.cases(study.GROUP))
        self.assertEqual(len(expected), 64)
        for runs in (one, three):
            for arm in study.ARMS:
                for width in (1, 8):
                    actual = Counter(s["name"] for item, key in runs if key == arm and len(item["cases"]) == width
                                     for s in item["cases"])
                    self.assertEqual(actual, expected + expected)
        for start in range(0, len(one), 4):
            end = len(three) - start
            pair = one[start:start + 4] + three[end - 4:end]
            first = pair[0][0]
            self.assertTrue(all(item == first for item, _ in pair))
            self.assertEqual(len({s["binary"] for s in first["cases"]}), 1)
            x, y = study.ARMS if start % 8 == 0 else study.ARMS[::-1]
            self.assertEqual([arm for _, arm in pair], [x, y, y, x, y, x, x, y])
        with self.assertRaises(Invalid):
            list(study.schedule(0))

    def test_verify_binds_import_paths_and_bytecode_bytes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            pins = {}
            for arm in study.ARMS:
                tree = root / arm
                tree.mkdir()
                src = tree / "cli.py"
                src.write_text("pass")
                files = {src.name: study.cli.digest(src)}
                if arm == "cached":
                    cache = tree / "cli.pyc"
                    cache.write_bytes(b"example")
                    files[cache.name] = study.cli.digest(cache)
                pins[arm] = study.model.fingerprint(files)
            with patch.dict(study.TREES, pins):
                study.verify_trees(root)
                cache.write_bytes(b"changed")
                with self.assertRaisesRegex(Invalid, "bytecode"):
                    study.verify_trees(root)
                cache.write_bytes(b"example")
                (root / "source" / "other.py").write_text("pass")
                with self.assertRaisesRegex(Invalid, "bytecode"):
                    study.verify_trees(root)


class RecordedBytecode(TestCase):
    def test_replay_all_serial_commands_and_threshold_pairs(self):
        result = study.score()
        self.assertFalse(result["trusted_verdict_eligible"])
        self.assertEqual(result["client"], study.study.CLIENTS["plus"])
        self.assertEqual(result["reports"].keys(), {1, 3})
        for panels in result["reports"].values():
            for key, n in (("one_input", 64), ("eight_inputs", 8)):
                report = panels[key]
                self.assertEqual((report["groups"], report["pairs"]), (n, 128))
                for arm in study.ARMS:
                    totals = report["totals"][arm]
                    self.assertEqual((totals["commands"], totals["guests"]), (2 * n, 128))
                    self.assertGreater(totals["cpu_ns"], totals["metered_ns"])
                    self.assertGreater(totals["wall_ns"], 0)

    def test_reject_swapped_arms_source_substitutions_and_wrong_client(self):
        data = study.trial_counters.pinned("import-cost-cpu1.json.gz", study.PINS[1])
        meta, rows = data["meta"], data["rows"]
        for change in (dict(python="other"), dict(client=study.cli.BACKPORT_REMAP),
                       dict(trees={"source": study.TREES["cached"], "cached": study.TREES["source"]})):
            with self.assertRaisesRegex(Invalid, "protocol"):
                study.checked(dict(data, meta={**meta, **change}), 1, set())
        command = rows[0]["command"]
        wrong = dict(command["rows"][0], candidate=study.cli.BACKPORT_REMAP)
        altered = dict(command, rows=[wrong, *command["rows"][1:]])
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]], [dict(rows[0], command=altered), *rows[1:]]):
            with self.assertRaises(Invalid):
                study.checked(dict(data, rows=changed), 1, set())
        with self.assertRaisesRegex(Invalid, "repeated CLI observation"):
            study.checked(data, 1, {study.model.fingerprint(command)})
