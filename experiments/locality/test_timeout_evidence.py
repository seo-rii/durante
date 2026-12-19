"""Check native CPU timeout evidence before simulating an expected-output replay."""
from collections import Counter
import unittest

from experiments.locality import default_model as m, revision


TLE = "Time Limit Exceeded"
CALIBRATION = dict(method="go-fixed-int-v1", reference_time_ns=2_000_000, observed_time_ns=3_000_000,
                   scale_ppm=666_667)


def sample(raw, status="Accepted"):
    ns = (2 * raw + 2) // 3
    return dict(status=status, raw_cpu_time_ns=raw, raw_cpu_time_ms=(raw + 999_999) // 1_000_000,
                cpu_time_ns=ns, cpu_time_ms=(ns + 999_999) // 1_000_000)


class TimeoutEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = m.read_model()
        rows = revision.read(m.HERE / "observed-http.json.gz")
        cls.stopped = next(row for row in rows if row["status"] == TLE)
        cls.compact = {k: cls.stopped[k] for k in ("status", "verdict_source", "work_measurement_observation")}
        cls.expected = m._simulate(cls.stopped, cls.model, 1000)

    def rejected(self, *rows):
        for row in rows:
            with self.subTest(fields=row), self.assertRaises(ValueError):
                m._simulate(self.compact | row, self.model, 1000)

    def test_real_calibrated_primaries_price_only_the_ordinary_replay(self):
        data = revision.read(m.HERE / "observed-calibrated.json.gz")
        self.assertEqual(m.fingerprint(data),
                         "d8d3166b29f035839bcc2b53b20ccf02a6b4fed6ff85a42731d45afd59948713")
        groups = Counter()
        for row in data["rows"]:
            primary = row["result"]
            replay = primary["work_measurement_observation"]["report"]
            sampling = primary.get("cpu_time_sampling")
            stop = primary["status"] == TLE
            with self.subTest(case=row["case"], limit=row["limit"], status=primary["status"]):
                self.assertEqual(primary["cpu_time_ns"] > row["limit"] * 1_000_000, stop)
                self.assertEqual(primary["cpu_time_normalization"]["method"], "go-fixed-int-v1")
                if sampling:
                    self.assertEqual(sampling["selected_sample"] == 0, stop)
                groups[primary["status"], len(sampling["samples"]) if sampling else 1] += 1
                for limit in (1, row["limit"], 20_000):
                    priced = m._simulate(replay, self.model, limit)
                    outcome = "Accepted" if stop else primary["status"]
                    for price in (priced, priced["worker_projection"]):
                        price["simulated_verdict"] = TLE if price["simulated_over_limit"] else outcome
                    self.assertEqual(m._simulate(primary, self.model, limit), priced)
        self.assertEqual(groups, {("Accepted", 3): 28, ("Wrong Answer", 1): 4,
                                  (TLE, 1): 34, (TLE, 2): 4, (TLE, 3): 2})

    def test_native_limit_is_independent_of_simulation(self):
        self.assertEqual(self.expected["simulated_verdict"], "Accepted")
        self.assertEqual(m._simulate(self.stopped, self.model, None)["simulated_verdict"], TLE)
        for fields in ({}, dict(cpu_time_ms=2), dict(cpu_time_ns=1_000_001)):
            self.assertEqual(m._simulate(self.compact | fields, self.model, 1000), self.expected)
        self.rejected(dict(raw_cpu_time_ns=0), dict(raw_cpu_time_ms=0),
                      dict(cpu_time_sampling=dict(method="short-case-median-v1", selected_sample=2, samples=[])))

    def test_normalized_overrun_rounds_up_twice(self):
        row = dict(sample(1_500_001, TLE), cpu_time_normalization=CALIBRATION)
        self.assertEqual(m._simulate(self.compact | row, self.model, 1000), self.expected)
        self.rejected(row | sample(1_500_000, TLE), dict(row, raw_cpu_time_ns=1_500_002),
                      dict(row, raw_cpu_time_ms=1), dict(row, raw_cpu_time_ns=True),
                      dict(row, cpu_time_ns=1_000_002), dict(row, raw_cpu_time_ns=1 << 64))
        for key in ("raw_cpu_time_ns", "raw_cpu_time_ms", "cpu_time_ns", "cpu_time_ms", "cpu_time_normalization"):
            self.rejected({k: v for k, v in row.items() if k != key})
        for bad in (dict(method="other"), dict(reference_time_ns=0), dict(observed_time_ns=0),
                    dict(observed_time_ns=False), dict(scale_ppm=666_666), dict(scale_ppm=True)):
            self.rejected(dict(row, cpu_time_normalization=CALIBRATION | bad))

    def test_saturated_normalized_time_cannot_prove_an_overrun(self):
        norm = dict(CALIBRATION, observed_time_ns=1_000_000, scale_ppm=2_000_000)
        ns = (1 << 64) - 1
        self.rejected(dict(cpu_time_normalization=norm, raw_cpu_time_ns=1 << 63,
                           raw_cpu_time_ms=((1 << 63) + 999_999) // 1_000_000,
                           cpu_time_ns=ns, cpu_time_ms=(ns + 999_999) // 1_000_000))

    def test_failed_repeat_returns_the_first_failure_without_a_median(self):
        first = sample(150_000_000)  # Exactly 100 ms after normalization.
        last = sample(150_000_001, TLE)
        row = dict(last, cpu_time_normalization=CALIBRATION)
        sampling = dict(method="short-case-median-v1", selected_sample=0)

        def replay(*samples, **changes):
            return dict(row, cpu_time_sampling=dict(sampling, samples=list(samples), **changes))

        for result in (replay(first, last), replay(first, sample(0), last)):
            self.assertEqual(m._simulate(self.compact | result, self.model, 1000), self.expected)
        unscaled = [{k: v for k, v in s.items() if not k.startswith("raw_")} for s in (first, last)]
        self.rejected(dict(unscaled[-1], cpu_time_sampling=dict(sampling, samples=unscaled)))
        self.rejected(replay(last), replay(first, first, first, last), replay(first, last, selected_sample=1),
                      replay(first, last, selected_sample=False), replay(first, last, method="other"),
                      replay(dict(first, status="Wrong Answer"), last), replay(first, last, last),
                      replay(first, dict(last, status="Accepted")), replay(first, sample(150_000_002, TLE)),
                      replay(dict(first, raw_cpu_time_ms=149), last), replay(first, dict(last, raw_cpu_time_ns=0)))
        # A 100 ms deadline fits the first sample but cannot also fit a
        # second accepted sample that already rounds up to 101 ms.
        self.rejected(replay(first, sample(150_000_001), last))
        later = sample(153_000_000, TLE)
        self.rejected(replay(sample(150_000_001), later) | later)
        valid = replay(first, sample(150_000_001), later) | later
        self.assertEqual(m._simulate(self.compact | valid, self.model, 1000), self.expected)
        # Two different raw samples can round to the same normalized ns.
        self.rejected(replay(first, sample(152_999_999, TLE)) | later)
