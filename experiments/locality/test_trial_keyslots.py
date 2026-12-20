"""Require identical cases for each multiplier and both direct clients."""
from unittest import TestCase
from unittest.mock import patch

from . import trial_keyslots as panel
from collect import Invalid


class SlotPanel(TestCase):
    def test_local_references_surround_both_orders_of_the_two_clients(self):
        frozen, specs = panel.model.read_model(), panel.cases()
        hosts = set()
        for cpu in panel.PANEL.cpus:
            data = panel.read(cpu)
            hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
            runs = panel.entry.checked(data, cpu, specs, frozen, panel.PANEL)
            self.assertEqual(len(runs), 40)
            self.assertEqual(len(data["rows"]), 480)
        self.assertEqual(len(hosts), 1)
        a, b = (list(panel.entry.schedule(specs, cpu, panel.PANEL)) for cpu in panel.PANEL.cpus)
        orders = {("base", "plus", "plus", "base"), ("plus", "base", "base", "plus")}
        for (left, first), (right, second) in zip(a, reversed(b), strict=True):
            self.assertEqual(left, right)
            self.assertEqual({first[4:8], second[4:8]}, orders)
            for order in (first, second):
                self.assertEqual(order[:4] + order[8:], ("native",) * 8)

    def test_layout_is_independent_of_registered_history(self):
        self.assertEqual(panel.registrations(), dict(previous_cases=2266, cases=40, binaries=4, inputs=10))
        self.assertEqual(panel.PANEL.clients, panel.trial_final_rows.CLIENTS)
        self.assertEqual(panel.PANEL.cpus, (1, 3))

    def test_layout_moves_keys_without_changing_answers(self):
        observed = {s["name"]: s for s in panel.cases()}
        for build in panel.keyslots.BUILDS:
            for count in panel.keyslots.SIZES:
                a, b = (observed[f"keyslots/{build}/{count}/{order}"] for order in panel.keyslots.ORDERS)
                self.assertEqual((a["binary"], a["stdout"]), (b["binary"], b["stdout"]))
                self.assertNotEqual(a["stdin"], b["stdin"])

    def test_swapped_bytes_or_profile_are_ineligible(self):
        rows = panel.worker.packets("keyslots")
        for key in ("binary_sha256", "expected_sha256", "input_sha256"):
            changed = [dict(rows[0], **{key: "0" * 64}), *rows[1:]]
            with self.subTest(key=key), patch.object(panel.worker, "packets", return_value=changed), \
                 self.assertRaisesRegex(Invalid, "cases"):
                panel.cases()
        for cpu in (True, 0, 1.0, 2):
            with self.subTest(cpu=cpu), self.assertRaisesRegex(Invalid, "CPU"):
                panel.read(cpu)
