"""Check the new solver's native records without Git, a compiler or measurement files."""
from unittest import TestCase

from experiments.locality import snapshot_reference as study


class SnapshotReference(TestCase):
    def setUp(self):
        self.expected = {g: study.digest(g.encode()) for g in study.GRAPHS}
        self.trials = [dict(mode="both", end_ns=i + 1) for i in range(252)]
        # The guest rotates the four inputs and reverses the middle round.
        for i, graph in enumerate((0, 1, 2, 3, 0, 3, 2, 1, 2, 3, 0, 1)):
            name = study.GRAPHS[graph]
            self.trials.append(dict(graph=name, solver="lazy_snapshot", mode="native",
                                    index=252 + i, rep=i // 4, user_us=i + 1, system_us=2,
                                    cpu_ns=(i + 3) * 1000, start_ns=(i + 1) * 100000, end_ns=(i + 2) * 100000,
                                    stdout_sha256=self.expected[name], fit_sha256="fit", forecast_sha256="forecast"))

    def samples(self):
        return study.native_samples(self.trials, self.expected, "fit", "forecast")

    def test_wait4_samples_grouped_by_graph_in_trial_order(self):
        self.assertEqual(self.samples(), {
            "dc-ordered": [3000, 7000, 13000], "dc-shuffled": [4000, 10000, 14000],
            "dc-braided": [5000, 9000, 11000], "dc-tree": [6000, 8000, 12000],
        })

    def test_reject_mixed_or_modified_trials(self):
        original = self.trials[252]
        for change in (dict(mode="ordinary"), dict(features={}), dict(solver="rollback"),
                       dict(graph="dc-tree"), dict(index=253), dict(rep=False), dict(stdout_sha256="other"),
                       dict(fit_sha256="other"), dict(forecast_sha256="other"), dict(start_ns=251),
                       dict(user_us=True), dict(system_us=-1), dict(cpu_ns=3000.0), dict(cpu_ns=100000),
                       dict(user_us=0, system_us=0, cpu_ns=0)):
            self.trials[252] = original | change
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.samples()
        self.trials[252] = original
        self.trials[0]["mode"] = "native"
        with self.assertRaises(ValueError):
            self.samples()
        self.trials[0]["mode"] = "ordinary"
        self.trials.pop()
        with self.assertRaises(ValueError):
            self.samples()

    def test_offline_reference_binds_inputs_oracles_and_samples(self):
        shared = "a648d18cb052b82a59a4df8cd60361544ce830a8999480267bad0a0d088c22ae"
        cases = (
            ("ordered", "07c04f8e085ef0fd74d432f6ff8305083656de51422cac38efa30baf727e24cb",
             shared, [31061000, 31273000, 31056000]),
            ("shuffled", "9ca6431b67bc928c4b1e86c7b5a2331694f80f26a14b9ff1e14cee274745dec2",
             shared, [34398000, 34316000, 34259000]),
            ("braided", "40e8fccaae054a95e50da4c45ff356ab97891704b81f3e0bbd059b5e5aad1d20",
             "e4cadba83cc3335e0e198509e3f9c97bd9b069324e8aab82fe91a5bc0711c587", [63052000, 61359000, 59895000]),
            ("tree", "a0897b9a2c86ea4baf1643565aa4bd5f298a0c61d9ece9f3d6fee9a9a13cf0bc",
             "cce55ffc5e0e4e704fd777ba4aaf75971705cfe415155eb57f3862f8c9bc946f", [54491000, 56558000, 54371000]),
        )
        rows = [dict(case="snapshot/dc-" + name, problem="dynamic-connectivity", solver="lazy_snapshot",
                     language="CPP20", input_sha256=stdin, expected_sha256=stdout, gce_samples_ns=ns,
                     source_sha256="5deaf9fa489d7363ba658d2591db3e39314dfce85ce84277bdf74c9d2bd84e99",
                     binary_sha256="359c478d9402049239c9e728c065090f24c4ce0aa6b90f49259ea2d06d9b023e")
                for name, stdin, stdout, ns in cases]
        self.assertIs(study.checked(rows), rows)
        for other in (rows[::-1], rows[1:], rows + rows[:1], tuple(rows)):
            with self.assertRaises(ValueError):
                study.checked(other)
        for change in (dict(input_sha256=rows[1]["input_sha256"]), dict(expected_sha256=rows[2]["expected_sha256"]),
                       dict(binary_sha256="other"), dict(gce_samples_ns=tuple(rows[0]["gce_samples_ns"])),
                       dict(gce_samples_ns=rows[0]["gce_samples_ns"][::-1]), dict(limit_ms=64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                study.checked([rows[0] | change, *rows[1:]])
