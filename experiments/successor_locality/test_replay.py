import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from check_pointer import reference
from replay import AC, TLE, classify, comparison, samples

POLICY = dict(minimum_pairs=1024, far_numerator=9, far_denominator=10, repetitions=3,
              inputs={"one": {"stdin": "a" * 64, "stdout": "b" * 64}}, solvers={"prog": "c" * 64})


def site(offset, pairs, far):
    return dict(offset=offset, loads=pairs * 1024, pairs=pairs, far_pairs=far, near_pairs=pairs-far)


def sample(sites, pid=25):
    return dict(schema=1, pid=pid, threads=1, period=1024, line_bytes=64, sites=sites,
                **{k: sum(s[k] for s in sites) for k in ("loads", "pairs", "near_pairs", "far_pairs")})


def trial(native, corrected, original="direct"):
    def row(route, verdict):
        return dict(route=route, verdict=verdict, first_cpu_ns=40 if route in ("completed_cpu", "clock_crossing") else 0,
                    final_cpu_ns=60, elapsed_ns=200)
    return dict(native=row("native", native), baseline=row(original, AC), candidate=row(corrected, native))


class Locality(unittest.TestCase):
    def test_reference_pairs_cross_query_boundaries(self):
        n = 64
        identity = " ".join(str(i) for i in range(1, n + 1))
        # Visits 1 and 2 touch vertices 0 and 63; later loads do not form another sampled pair.
        case = f"{n} 3\n{identity}\n1 1\n64 1\n5 2\n".encode()
        self.assertEqual(reference(case, 1024), (4, 1, {1}))
        # A distance of 17 ints crosses one or two lines depending on array alignment.
        case = f"{n} 2\n{identity}\n1 1\n18 1\n".encode()
        self.assertEqual(reference(case, 1024), (2, 1, {0, 1}))

    def test_exact_site_threshold_and_inclusive_fraction(self):
        receipt = sample([site(1, 1023, 1023), site(2, 1024, 921), site(3, 1024, 922), site(4, 1030, 927)])
        self.assertEqual(classify(POLICY, receipt, 25)["triggering_offsets"], [3, 4])

    def test_pid_cadence_unique_offsets_and_totals(self):
        a = site(1, 1024, 950)
        for invalid in [sample([a, a]), dict(sample([a]), pid=26),
                        dict(sample([a]), pairs=1023), sample([dict(a, loads=1)])]:
            with self.assertRaises(ValueError):
                classify(POLICY, invalid, 25)

    def test_guest_membership_binary_and_stdout(self):
        records = [dict(input="one", solver="prog", rep=i, cpu=1, pid=25+i, elf_sha256="c"*64,
                        stdin_sha256="a"*64, stdout_sha256="b"*64) for i in range(3)]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "guest.tar"
            def archive(rows):
                with tarfile.open(path, "w") as t:
                    data = {"output/trials.jsonl": "\n".join(json.dumps(r) for r in rows),
                            "output/platform.json": json.dumps(dict(affinity=[1], siblings="1", boot_sha256="b"*64))}
                    for i in range(3):
                        data[f"output/samples/one-prog-{i}.json"] = json.dumps(sample([site(1, 1024, i)], 25+i))
                    for name, payload in data.items():
                        body = payload.encode()
                        m = tarfile.TarInfo(name)
                        m.size = len(body)
                        t.addfile(m, io.BytesIO(body))
            archive(records)
            self.assertEqual(len(samples(POLICY, path)[1]), 3)
            for rows in ([*records[:2], records[0]], records[:2],
                         [dict(records[0], stdout_sha256="wrong"), *records[1:]],
                         [dict(records[0], elf_sha256="wrong"), *records[1:]]):
                archive(rows)
                with self.assertRaises(ValueError):
                    samples(POLICY, path)

    def test_or_and_replacement_preserve_crossings_and_expose_errors(self):
        rows = [trial(TLE, "completed_cpu"), trial(AC, "completed_cpu"), trial(AC, "direct"),
                trial(AC, "clock_crossing", "clock_crossing")]
        off = comparison(rows, False)
        self.assertEqual(off["or"]["would_confirm"], 3)
        self.assertEqual(off["replace"]["would_confirm"], 1)
        self.assertEqual(off["replace"]["would_direct_disagreements"], 1)
        self.assertEqual(off["replace"]["removed_corrected_confirmations"], 2)
        self.assertEqual(off["corrected"]["first_cpu_ns"], 120)
        self.assertEqual(off["corrected"]["final_cpu_ns"], 240)
        on = comparison(rows, True)
        self.assertEqual(on["or"]["additional_over_corrected"], 1)
        self.assertEqual(on["replace"]["baseline_direct_disagreements_deferred"], 1)

    def test_unstable_sample_reports_no_route(self):
        direct = comparison([trial(AC, "direct")], None)
        completed = comparison([trial(TLE, "completed_cpu")], None)
        crossing = comparison([trial(TLE, "clock_crossing", "clock_crossing")], None)
        for rule in ("or", "replace"):
            self.assertEqual(direct[rule], {"trials": 1, "unresolved": 1})
            self.assertEqual(crossing[rule]["would_confirm"], 1)
        self.assertEqual(completed["or"]["would_confirm"], 1)
        self.assertEqual(completed["replace"], {"trials": 1, "unresolved": 1})


if __name__ == "__main__":
    unittest.main()
