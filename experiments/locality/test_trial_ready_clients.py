"""Check the shared client identity, native brackets and exact program coverage."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from . import default_model as model, revision, trial_entry as entry, trial_ready_clients as study
from collect import Invalid


class ReadyClients(TestCase):
    def test_direct_inputs_match_the_five_worker_groups(self):
        report = study.registrations()
        keys = ("links-grid", "routing-sum", "owner-span", "ids-steps", "join-pairs")
        self.assertEqual((report["problems"], report["cases"]), (10, 320))
        self.assertEqual(tuple(report["groups"]), keys)
        self.assertEqual(study.CLIENTS, dict(base=model.R1_CLIENT, plus=study.trial_reload_pairs.CLIENTS["plus"]))
        self.assertNotEqual(study.CLIENTS["base"], study.CLIENTS["plus"])
        for i, key in enumerate(keys):
            self.assertEqual(report["groups"][key], dict(previous_cases=64 * i, cases=64, binaries=8, inputs=16))
            panel = study.PANELS[key]
            self.assertEqual(panel.prepare.keywords, {"batch": study.REGISTRATIONS[key].BATCH})
            self.assertEqual(panel.clients, study.CLIENTS)
            self.assertEqual(panel.cpus, (4, 6))
            self.assertEqual(len({s["name"] for s in study.cases(key)}), 64)

    def test_native_brackets_and_both_cpu_orders(self):
        native = ("native",) * 4
        for key, panel in study.PANELS.items():
            left, right = [list(entry.schedule(study.cases(key), cpu, panel)) for cpu in (4, 6)]
            for i, ((spec, a), (other, b)) in enumerate(zip(left, reversed(right), strict=True)):
                self.assertEqual(spec, other)
                x, y = ("base", "plus") if i % 2 == 0 else ("plus", "base")
                self.assertEqual(a, (*native, x, y, y, x, *native))
                self.assertEqual(b, (*native, y, x, x, y, *native))

    def test_reject_an_earlier_client_or_an_incomplete_control(self):
        key = "links-grid"
        original = study.PANELS[key]
        for change in (dict(clients=study.trial_indexed_pairs.CLIENTS), dict(native_each_side=0),
                       dict(cpus=(0, 2)), dict(registration=study.PANELS["routing-sum"].registration)):
            with patch.dict(study.PANELS, {key: replace(original, **change)}), self.assertRaises(Invalid):
                study.registrations()
        with self.assertRaises(Invalid):
            study.cases("reuse")

    def test_recordings_are_unique_and_bound_to_this_pair_and_cpu(self):
        self.assertEqual(study.PINS.keys(), study.PANELS.keys())
        frozen = model.read_model()
        seen, hosts = set(), set()
        for key, panel in study.PANELS.items():
            self.assertEqual(set(study.PINS[key]), set(panel.cpus))
            for cpu in panel.cpus:
                capture = study.read(key, cpu)
                groups, metered = entry.checked_run(capture, cpu, study.cases(key), frozen, panel)
                self.assertEqual((len(groups), len(metered), len(capture["rows"])), (64, 256, 768))
                hosts.add((capture["meta"]["machine"], capture["meta"]["kernel"]))
                seen.update(model.fingerprint(r) for r in capture["rows"])
        self.assertEqual((len(hosts), len(seen)), (1, 7680))
        other = study.read("join-pairs", 4)
        with patch.object(revision, "read", return_value=other):
            for key, cpu in (("join-pairs", 6), ("join-pairs", 4.0), ("ids-steps", 4), ("reuse", 4)):
                with self.assertRaises(Invalid):
                    study.read(key, cpu)
