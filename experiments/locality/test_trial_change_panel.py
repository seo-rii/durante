"""Keep the new direct comparison on previously unseen inputs."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_change_panel as panel
from collect import Invalid


class ChangePanel(TestCase):
    def test_checked_timing_archives_use_the_same_inputs_and_hosts(self):
        frozen, specs = panel.model.read_model(), panel.cases()
        hosts = set()
        for cpu in panel.PANEL.cpus:
            data = panel.read(cpu)
            hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
            runs = panel.entry.checked(data, cpu, specs, frozen, panel.PANEL)
            self.assertEqual(len(runs), 72)
            self.assertEqual(len(data["rows"]), 864)
        self.assertEqual(len(hosts), 1)
        for invalid in (True, 1.0, 0, 3):
            with self.subTest(cpu=invalid), self.assertRaisesRegex(Invalid, "CPU"):
                panel.read(invalid)

    def test_registration_and_counterbalanced_order(self):
        counts = panel.registrations()
        self.assertGreater(counts["previous_cases"], 1900)
        self.assertEqual((counts["cases"], counts["binaries"], counts["inputs"]), (72, 12, 18))
        specs = panel.cases()
        a, b = (list(panel.entry.schedule(specs, cpu, panel.PANEL)) for cpu in panel.PANEL.cpus)
        for (left, first), (right, second) in zip(a, reversed(b), strict=True):
            self.assertEqual(left, right)
            self.assertEqual(first.count("native"), 8)
            self.assertEqual({first[4:8], second[4:8]},
                             {("base", "plus", "plus", "base"), ("plus", "base", "base", "plus")})

    def test_overlap_and_packet_substitution(self):
        item = dict(name="a", binary="b", stdin="c", stdout="d")
        other = dict(name="e", binary="f", stdin="g", stdout="d")
        panel.distinct([item], [other])
        for key in ("name", "binary", "stdin"):
            with self.subTest(key=key), self.assertRaisesRegex(Invalid, key):
                panel.distinct([item], [dict(other, **{key: item[key]})])
        rows = panel.worker.packets("changes")
        rows[0]["expected_sha256"] = "0" * 64
        with patch.object(panel.worker, "packets", return_value=rows), self.assertRaisesRegex(Invalid, "cases"):
            panel.cases()
