import json
import os
from collections import deque
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.frontier_locality_clock.collect_historical import REGISTRATIONS, collect, install_registered_files, observe
from experiments.frontier_locality_clock.observation import parse_report


def queue_oracle(stdin):
    """Reproduce the read stream from an ordinary queue and an initially empty tag map."""
    target, n, *coins = map(int, stdin.split())
    assert len(coins) == n
    seen = bytearray(target + 1)
    seen[0] = 1
    queue = deque([(0, 0)])
    tags = {}
    reads = misses = 0
    while queue:
        value, depth = queue.popleft()
        if value == target:
            return f"{depth}\n".encode(), reads, misses
        for coin in coins:
            child = value + coin
            if child <= target:
                line = child // 64
                slot = line % 512
                reads += 1
                if tags.get(slot) != line:
                    misses += 1
                    tags[slot] = line
                if not seen[child]:
                    seen[child] = 1
                    queue.append((child, depth + 1))
    return b"-1\n", reads, misses


class LocalityTest(unittest.TestCase):
    def test_parser_rejects_bad_pid_cache_identity_types_and_counts(self):
        valid = dict(schema=1, complete=True, cpuid_profile="x86-64-v2", pid=31, threads=1,
                     read_site=16024, line_bytes=64, sets=512, reads=7, misses=2)
        self.assertEqual(parse_report(json.dumps(valid).encode(), 31), valid)
        for update in ({"pid": 30}, {"schema": True}, {"complete": 1}, {"threads": 2}, {"read_site": 1},
                       {"sets": 256}, {"line_bytes": 128}, {"cpuid_profile": "host"}, {"other": 1},
                       {"reads": True}, {"misses": 1.5}, {"reads": -1}, {"misses": 8},
                       {"reads": 2**62}, {"misses": 0}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                parse_report(json.dumps(valid | update).encode(), 31)
        with self.assertRaises(ValueError):
            parse_report(json.dumps(valid).replace('"schema":', '"schema": 1, "schema":').encode(), 31)

    def test_history_rejects_another_client_before_first_observation(self):
        with tempfile.TemporaryDirectory() as temp:
            unrelated = Path(temp) / "other.so"
            unrelated.write_bytes(b"unregistered")
            def layout(_source, root):
                (root / "profile").mkdir()
            with patch("experiments.frontier_locality_clock.collect_historical.install_registered_files", layout), \
                 patch("experiments.frontier_locality_clock.collect_historical.observe") as run:
                with self.assertRaisesRegex(ValueError, "different registered locality client"):
                    collect(None, unrelated)
                run.assert_not_called()

    def test_historical_profile_matches_independent_queue_and_shadow(self):
        manifest = json.loads((HERE / "historical.json").read_bytes())
        self.assertEqual(set(manifest["panels"]), set(REGISTRATIONS))
        for panel, (cases, _digest) in REGISTRATIONS.items():
            rows = manifest["panels"][panel]
            samples = cases()
            self.assertEqual([r["case"] for r in rows], [c["case"] for c in samples])
            for row, case in zip(rows, samples):
                with self.subTest(case=row["case"]):
                    data = case["stdin"].encode()
                    stdout, reads, misses = queue_oracle(data)
                    self.assertEqual((reads, misses), (row["reads"], row["misses"]))
                    self.assertEqual(sha256(data).hexdigest(), row["input_sha256"])
                    self.assertEqual(sha256(stdout).hexdigest(), row["stdout_sha256"])

    @unittest.skipUnless(os.getenv("DURANTE_FRONTIER_REGISTERED") and os.getenv("DURANTE_FRONTIER_CLIENT"),
                         "enable the CTest target to run the exact ELF fixture")
    def test_actual_client_empty_repeated_conflicting_and_wrong_site(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            install_registered_files(Path(os.environ["DURANTE_FRONTIER_REGISTERED"]), root)
            shutil.copyfile(os.environ["DURANTE_FRONTIER_CLIENT"], root / "profile/libfrontier_locality.so")
            for stdin in (b"0 1\n1\n", b"1 2\n1 1\n", b"65536 4\n32768 32 64 1\n",
                          b"9 3\n2 4 8\n", b"1 1\n5\n"):
                with self.subTest(stdin=stdin):
                    stdout, report = observe(root, stdin)
                    self.assertEqual((stdout, report["reads"], report["misses"]), queue_oracle(stdin))
            # A modified comparison must fail even on the no-search zero case.
            with (root / "bin/frontier").open("r+b") as stream:
                stream.seek(0x3e98)
                stream.write(b"\x90")
            with self.assertRaisesRegex(ValueError, "registered machine code"):
                observe(root, b"0 1\n1\n")


if __name__ == "__main__":
    unittest.main()
