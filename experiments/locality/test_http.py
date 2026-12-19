"""Replay complete JSON work_measurements from two local Aonohako v15 servers."""
import gzip
import json
import unittest
from hashlib import sha256
from statistics import median

from experiments.locality import default_model as model, observations as native_observations, parallel, revision

DIGEST = "260b1828031adef825c3f84cbb8cd4c7a1c69e38f149463ce8ac260c888b9d96"
LATEST = "767aa1afef764234793e89d83e2468a5925016d9b4eaaf7c46821886b8ac2fce"
AUTOMATIC = "c66b10b426a566d71cf428dbc0775dac6f321a2c77c285d842e4646a606306bd"
REPEAT = "217703bcb8cfa55bd5e5496288633b2d29570f59e1bff643b56798cf4684965b"


def observations():
    rows = json.loads(gzip.decompress((model.HERE / "http128.json.gz").read_bytes()),
                      object_pairs_hook=model.unique)
    if model.fingerprint(rows) != DIGEST:
        raise ValueError("changed HTTP measurements")
    return rows


def replay():
    frozen = model.read_model()
    _, atlas = model.capture(model.HERE / "atlas512.jsonl", "atlas")
    selected = {}
    for r in atlas:
        if r["tier"] == 4:
            selected.setdefault(r["problem"], r["case"])
    cases = {r["case"]: r for r in atlas if r["case"] in selected.values()}
    seen = {}
    for row in observations():
        name, report = row["case"], row["work_measurement"]
        key = name, row["clock"], row["route"]
        expected = "cpp" if row["lang"] == "CPP20" else "native"
        if (key in seen or type(key[1]) is not bool or key[2] not in ("embedded", "forwarded")
                or cases[name]["language"] != row["lang"] or report["family"] != expected):
            raise ValueError("unpaired report")
        result = model.predict(report, frozen)
        if not result["installation_matched"] or result["trusted_verdict_eligible"]:
            raise ValueError("wrong receipt or authority")
        seen[key] = report, result["estimated_cpu_ns"]
    if len(cases) != 32 or len(seen) != 4 * len(cases):
        raise ValueError("missing HTTP observations")
    return compare(cases, seen)


def worker_replay():
    """Keep forwarded observations paired with the worker's same-run digest."""
    import numpy as np

    rows = revision.read(model.HERE / "parallel-http.json.gz")
    model.require(model.fingerprint(rows) == LATEST, "changed worker measurements")
    frozen = model.read_model()
    cases = {r["case"]: r for r in parallel.load()}
    seen = {}
    outputs = {}
    requests = {}
    for row in rows:
        name, clock, route = row["case"], row["clock"], row["route"]
        key = name, clock, route
        model.require(key not in seen and name in cases and type(clock) is bool
                      and route in ("embedded", "forwarded"), "unpaired current worker response")
        work = row["work_measurement"]
        family = "cpp" if cases[name]["language"] == "CPP20" else "native"
        result = model.predict(row, frozen)
        model.require(work["family"] == family and work["installation"]["source_commit"] == model.NEW_SOURCE
                      and result["installation_matched"] and not result["trusted_verdict_eligible"],
                      "wrong worker or authority")
        outputs.setdefault(name, row["stdout_sha256"])
        requests.setdefault((name, clock), row["request_sha256"])
        model.require(outputs[name] == row["stdout_sha256"] and requests[name, clock] == row["request_sha256"],
                      "different output or request")
        expected = {"work_measurement": model.fingerprint(work)}
        model.require(clock == ("work_measurement_execution" in row), "missing or unexpected clock")
        if clock:
            execution = row["work_measurement_execution"]
            # Diagnostic envelopes with uncredited resources intentionally
            # return INIT_FAIL even on successful guest completion.
            model.require(row["status"] == "Container Initialization Failed" and execution["output_matches"] is True
                          and execution["clock"]["budget"] == 1 << 45, "unexpected diagnostic receipt")
            expected["work_measurement_execution"] = model.fingerprint(execution)
        else:
            model.require(row["status"] == "Accepted", "unexpected ordinary outcome")
        model.require(row["worker"] == (expected if route == "forwarded" else None), "changed in transit")
        seen[key] = work, result["estimated_cpu_ns"]
    model.require(len(seen) == 4 * len(cases), "incomplete worker study")
    stats = compare(cases, seen)
    stats["accuracy"] = {}
    for clock in (False, True):
        for route in ("embedded", "forwarded"):
            ms = np.array([seen[name, clock, route][1] for name in cases]) / 1e6
            metrics = model.native.metric(list(cases.values()), ms, lambda _: True)
            label = route + ("_clock" if clock else "_plain")
            stats["accuracy"][label] = {k: metrics[k] for k in
                                        ("n", "median_pct", "p95_pct", "within_30pct", "within_30pct_or_10ms")}
    return stats


def compare(cases, seen):
    # These are separate guest invocations with normal address randomization.
    # The path comparison includes guest variability and scheduling noise.
    def pair(before, after):
        same, delta = 0, []
        changed = set()
        for name in cases:
            first, a = seen[(name, *before)]
            last, b = seen[(name, *after)]
            same += first == last
            changed.update(k for k in first.keys() | last.keys()
                           if k not in first or k not in last or first[k] != last[k])
            delta.append(100 * abs(a - b) / a)
        return {"n": len(delta), "identical_reports": same, "changed": sorted(changed),
                "median_delta_pct": round(median(delta), 5), "max_delta_pct": round(max(delta), 5)}

    return {"observations": len(seen),
            "without_clock": pair((False, "embedded"), (False, "forwarded")),
            "with_clock": pair((True, "embedded"), (True, "forwarded")),
            "embedded": pair((False, "embedded"), (True, "embedded")),
            "forwarded": pair((False, "forwarded"), (True, "forwarded"))}


class HTTP(unittest.TestCase):
    def check_automatic_observations(self, rows, counts):
        cases = {r["case"]: r["language"] for r in parallel.load()}
        changed = {"native-parallel-cpp-thread-primes-8", "native-parallel-rust-thread-lattice-8"}
        expected = {(name, route, arm) for name in cases for route in ("embedded", "forwarded")
                    for arm in (("ordinary", "mismatch", "tight") if name in changed else ("ordinary",))}
        outcomes = {"ordinary": "Accepted", "mismatch": "Wrong Answer", "tight": "Time Limit Exceeded"}
        requests = {}
        frozen = model.read_model()
        for row in rows:
            name, route, arm = row["case"], row["route"], row["scenario"]
            expected.remove((name, route, arm))
            self.assertEqual(row["lang"], cases[name])
            self.assertEqual(row["status"], outcomes[arm])
            self.assertEqual(requests.setdefault((name, arm), row["request_sha256"]), row["request_sha256"])
            obs = row["work_measurement_observation"]
            forwarded = {"work_measurement_observation": model.fingerprint(obs)}
            self.assertEqual(row["worker"], forwarded if route == "forwarded" else None)
            report = obs["report"]
            self.assertEqual(report["installation"]["source_commit"], model.NEW_SOURCE)
            # The primary may have been cut off by the native CPU limit.
            # Only the completed replay is priced, even for AC and WA.
            self.assertEqual(model.predict(row, frozen), model.predict(report, frozen))
            simulated = model._simulate(row, frozen, None)
            self.assertEqual(simulated.pop("simulated_verdict"), outcomes[arm])
            projected = simulated["worker_projection"]
            completed = "Wrong Answer" if arm == "mismatch" else "Accepted"
            self.assertEqual(projected.pop("simulated_verdict"),
                             "Time Limit Exceeded" if projected["simulated_over_limit"] else completed)
            self.assertEqual(simulated, model.predict(report, frozen, limit_ms=row["limit_ms"]))
            if arm == "tight":
                # The replay passed the expected-output check even though
                # the primary exceeded its real CPU deadline.
                self.assertEqual(model._simulate(row, frozen, 20000)["simulated_verdict"], "Accepted")
        self.assertFalse(expected)
        self.assertEqual(len(set(requests.values())), 68)
        comparison = native_observations.summarize(json.dumps(row).encode() for row in rows)
        self.assertEqual(comparison["completed"]["n"], 132)
        self.assertEqual(tuple(comparison["completed"][k] for k in
                               ("zero_within_10ms", "within_20pct", "within_30pct", "within_30pct_or_10ms")), counts)
        self.assertEqual(comparison["cpu_timeouts"], 4)
        self.assertEqual(comparison["deadlines"]["n"], 136)
        self.assertEqual(comparison["deadlines"]["native_timeouts"], 4)
        self.assertEqual(comparison["distance_to_limit_pct"]["over_30"], comparison["deadlines"])
        self.assertEqual(comparison["deadlines_by_development_band"]["one_side"], comparison["deadlines"])

    def test_native_grading_with_an_automatic_observation(self):
        first = revision.read(model.HERE / "observed-http.json.gz")
        repeat = revision.read(model.HERE / "observed-repeat.json.gz")
        self.assertEqual(model.fingerprint(first), AUTOMATIC)
        self.assertEqual(model.fingerprint(repeat), REPEAT)
        self.check_automatic_observations(first, (103, 18, 24, 125))
        self.check_automatic_observations(repeat, (102, 25, 49, 123))

        # The same 68 requests reached both routes on each logical CPU.
        # Keep timeouts out of the paired completion-time comparison.
        frozen = model.read_model()
        native, estimates = [], []
        for a, b in zip(first, repeat, strict=True):
            for key in ("case", "route", "request_sha256", "scenario", "status", "limit_ms"):
                self.assertEqual(a[key], b[key])
            if a["scenario"] == "tight":
                continue
            native.append(100 * abs(b["cpu_time_ns"] / a["cpu_time_ns"] - 1))
            x, y = (model.predict(row, frozen)["estimated_cpu_ns"] for row in (a, b))
            estimates.append(100 * abs(y / x - 1))
        self.assertEqual(len(native), 132)
        self.assertEqual(round(median(native), 5), 10.12767)
        self.assertEqual(round(median(estimates), 5), 0.15218)

    def test_current_worker_reports_and_forwarding(self):
        result = worker_replay()
        self.assertEqual(result["observations"], 256)
        self.assertEqual(result["without_clock"]["identical_reports"], 10)
        self.assertEqual(result["with_clock"]["identical_reports"], 15)
        for comparison in ("without_clock", "with_clock", "embedded", "forwarded"):
            self.assertEqual(result[comparison]["n"], 64)
            self.assertEqual(result[comparison]["changed"], ["activity", "instructions"])
        for group in result["accuracy"].values():
            self.assertEqual((group["n"], group["within_30pct"], group["within_30pct_or_10ms"]),
                             (64, 61, 64))

    def test_same_execution_reached_the_controller(self):
        raw = gzip.decompress((model.HERE / "forwarded.json.gz").read_bytes())
        self.assertEqual(sha256(raw).hexdigest(), "d18deedfd05c45b65c100d8afa08385c140128e7e4662b81267a8fb799f91690")
        result = json.loads(raw)
        self.assertEqual(result["source"], model.SOURCE)
        self.assertEqual(result["client_sha256"], model.read_model()["engine"]["client"])
        expected = [(r["case"], r["lang"], r["clock"]) for r in observations() if r["route"] == "embedded"]
        self.assertEqual(model.fingerprint(expected), result["order_sha256"])
        pairs = result["pairs"]
        self.assertEqual([r["kind"] for r in pairs[:3]], ["ordinary", "exact", "cutoff"])
        self.assertEqual([(r["case_id_sha256"], r["lang"], r["clock"]) for r in pairs[3:]],
                         [(sha256(name.encode()).hexdigest(), lang, clock) for name, lang, clock in expected])
        for row in pairs:
            self.assertEqual(row["clock"], "work_measurement_execution" in row)
            for field in (["work_measurement", "work_measurement_execution"] if row["clock"] else ["work_measurement"]):
                digests = row[field]
                self.assertRegex(digests["worker_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(digests["worker_sha256"], digests["controller_sha256"])

    def test_live_and_terminal_reports(self):
        result = replay()
        self.assertEqual(result["observations"], 128)
        for comparison in ("without_clock", "with_clock", "embedded", "forwarded"):
            self.assertEqual(result[comparison]["n"], 32)
            self.assertLessEqual(set(result[comparison]["changed"]), {"activity", "instructions"})
        # The archive digest pins these observations. Independent guest
        # runs can legitimately differ, including on the same route.
        self.assertEqual(result["without_clock"]["identical_reports"], 21)
        self.assertEqual(result["with_clock"]["identical_reports"], 21)


if __name__ == "__main__":
    print(json.dumps({"calibration": replay(), "current": worker_replay()}, indent=2))
