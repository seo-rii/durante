"""Cross-check the frozen input inventory and the contest-solution source identities."""

from collections import Counter, defaultdict
import json
import unittest

from expanded import MANIFEST
import managed
from native import CONTEST_LEVELS, SIZES, native
from register import HERE


class ConfirmationRegistrationTest(unittest.TestCase):
    def test_frozen_inputs_and_sources(self):
        rows = json.loads((HERE / "manifest.json").read_bytes())["cases"]
        hashes = {r["stdin_sha256"] for r in rows}
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({r["case_id"] for r in rows}), 100)
        self.assertEqual(len(hashes), 100)
        self.assertEqual(Counter(r["language"] for r in rows),
                         {"CPP20": 20, "RUST2024": 20, "JAVA21": 15,
                          "ERLANG": 15, "PYPY3": 15, "JAVASCRIPT": 15})
        sources = defaultdict(set)
        for r in rows:
            sources[r["language"]].add(r["source"])
            self.assertEqual(native.digest((native.ROOT / r["source"]).read_bytes()), r["source_sha256"])
            self.assertTrue(0 < r["stdin_bytes"] < 26 << 20)
            self.assertTrue(0 < r["stdout_bytes"] <= 2 << 20)
        for language in sources:
            self.assertGreaterEqual(len(sources[language]), 5 if language in ("CPP20", "RUST2024") else 3)
        other = HERE.parent / "contest_hundred"
        for path in (native.HERE / "manifest.json", native.HERE / "mixed-manifest.json",
                     other / "manifest.json", other / "validation-v2.json"):
            old = json.loads(path.read_bytes())["cases"]
            self.assertFalse(hashes & {r["stdin_sha256"] for r in old}, path.name)

    def test_native_variants(self):
        rows = json.loads((HERE / "manifest.json").read_bytes())["cases"]
        variants = defaultdict(set)
        old = set(native.SOURCES)
        for r in rows:
            if r["language"] in ("CPP20", "RUST2024"):
                variants[r["problem"]].add(r["variant"])
        self.assertEqual(set(variants), set(SIZES) | set(CONTEST_LEVELS))
        self.assertEqual(set(variants) - old, {"rice", "money", "plane", "dreaming", "posterize"})
        self.assertTrue(all(levels == {1, 2, 3, 4} for levels in variants.values()))

    def test_expansion_preserves_coverage_and_disjoint_input_bytes(self):
        rows = json.loads(MANIFEST.read_bytes())["cases"]
        previous = json.loads((HERE / "manifest.json").read_bytes())["cases"]
        hashes = {row["stdin_sha256"] for row in rows}
        self.assertEqual(len(rows), 240)
        self.assertEqual(len(hashes), 240)
        self.assertEqual(len({row["case_id"] for row in rows}), 240)
        self.assertEqual(Counter(row["language"] for row in rows),
                         dict.fromkeys({"CPP20", "RUST2024", *managed.SOLVERS}, 40))
        by_source = Counter(row["source"] for row in rows)
        self.assertEqual(Counter(by_source.values()), {8: 10, 13: 8, 14: 4})
        self.assertEqual({(r["source"], r["source_sha256"]) for r in rows},
                         {(r["source"], r["source_sha256"]) for r in previous})
        earlier = HERE.parent / "contest_hundred"
        for path in (HERE / "manifest.json", native.HERE / "manifest.json", native.HERE / "mixed-manifest.json",
                     earlier / "manifest.json", earlier / "validation-v2.json"):
            old = json.loads(path.read_bytes())["cases"]
            self.assertFalse(hashes & {r["stdin_sha256"] for r in old}, path.name)


if __name__ == "__main__":
    unittest.main()
