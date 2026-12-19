"""Local Atlas journal checks with synthetic HTTP responses and machine records."""
import json
from unittest import TestCase, mock

from experiments.locality import atlas_receipts as study


def result():
    cpu = dict(selected_source="wait_rusage", wait_target_ns=1_003_000, process_clock_peak_ns=980_000,
               process_clock_baseline_ns=700, wait_user_ns=1_000_000, wait_system_ns=5_000,
               rusage_baseline_ns=2_000)
    return dict(status="Accepted", exit_code=0, verdict_source="stdout", cpu_accounting=cpu,
                cpu_time_ns=1_003_000, cpu_time_ms=2, process_cpu_time_ms=1, memory_kb=512,
                time_ms=19, wall_time_ms=19)


def sse(terminal, *, stream="stdout", tail="\n"):
    events = [("progress", dict(stage="accepted", request_id="a")), ("progress", dict(stage="start", request_id="a")),
              ("log", dict(stream="stdout", chunk="42")), ("log", dict(stream=stream, chunk=tail)),
              ("result", terminal)]
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


ANSWER = study.digest(b"42\n")
CASE = dict(language="RUST2024", expected_sha256=ANSWER, expected_stdout_sha256=ANSWER)


class AtlasReceipts(TestCase):
    def test_only_final_wait_target_is_a_label(self):
        ok = result()
        self.assertEqual(study._terminal(sse(ok), CASE), 1_003_000)
        for change in (dict(cpu_time_ns=1_005_000), dict(cpu_time_ms=1), dict(time_ms=2),
                       dict(process_cpu_time_ms=7),
                       dict(status="Wrong Answer"), dict(exit_code=False), dict(work_measurement={}),
                       dict(stdout_truncated=True), dict(verdict_source="cpu_time_final")):
            with self.assertRaises(ValueError):
                study._terminal(sse(dict(ok, **change)), CASE)
        for change in (dict(rusage_baseline_ns=0), dict(wait_target_ns=1_005_000),
                       dict(process_clock_peak_ns=1_003_000, selected_source="process_clock")):
            cpu = dict(ok["cpu_accounting"], **change)
            with self.assertRaises(ValueError):
                study._terminal(sse(dict(ok, cpu_accounting=cpu)), CASE)

    def test_incomplete_duplicate_or_misattributed_sse(self):
        raw = sse(result())
        for bad in (raw[:-1], raw + raw, raw.replace(b'"start"', b'"accepted"'),
                    raw.replace(b'"a"', b'"b"', 1), sse(result(), stream="stderr"), sse(result(), tail=" ")):
            with self.assertRaises(ValueError):
                study._terminal(bad, CASE)

    def test_exact_round_order_and_sample_identity(self):
        order = study.schedule(["a", "b", "c"])
        self.assertEqual(["".join(x) for x in order], ["cba", "cab", "acb", "acb", "cab", "acb", "abc"])
        shard = dict(worker_nonce="worker", boot_id="boot", shard="new-00")
        cases = {k: dict(CASE, case_id=k) for k in "abc"}
        labels = {k: dict(shard, request_sha256=k, case_id=k, samples_ns=[1_003_000] * 7) for k in cases}
        raw = sse(result())
        logs = []
        for rep, keys in enumerate(order, 1):
            for key in keys:
                logs.append(dict(ordinal=len(logs) + 1, rep=rep, case_id=key, request_sha256=key, boot_id="boot",
                                 worker_nonce="worker", valid=True, http=200, kind="text/event-stream", error=None,
                                 response_body=raw.decode(), sse_sha256=study.digest(raw)))

        def replay(events):
            study._journal((json.dumps(r).encode() for r in events), order, shard, cases, labels)

        replay(logs)
        for bad in (logs[:-1], logs + logs[:1], [logs[1], logs[0], *logs[2:]]):
            with self.assertRaises(ValueError):
                replay(bad)
        for update in (dict(worker_nonce="other"), dict(boot_id="different"), dict(rep=True), dict(case_id="a"),
                       dict(http=500), dict(valid=False), dict(sse_sha256="different")):
            with self.assertRaises(ValueError):
                replay([dict(logs[0], **update), *logs[1:]])
        labels["a"]["samples_ns"][-1] += 1  # The median is unchanged.
        with self.assertRaises(ValueError):
            replay(logs)

    def test_registered_server_cpu_and_worker_must_match(self):
        protocol = dict(server="server", runtime="runtime", affinity=[1], image_id="image", OCI="oci", zone="zone",
                        machine="n2d-standard-4")
        platform = dict(machine_type=protocol["machine"], cpu_platform="AMD Milan", threads_per_core=1,
                        image_id="image", zone="zone", oci_source_manifest_sha256="oci", instance_id="instance")
        shard = dict(worker_nonce="worker", boot_id="boot", instance_id="instance")
        boot = dict(boot_id="boot", instance_id="instance", cpu_model="AMD EPYC 7B13", kernel="kernel",
                    page_size_bytes=4096, cpu1_thread_siblings="1")
        host = dict(boot_id="boot", models=[boot["cpu_model"]], affinity=[1], kernel="kernel", page_size_bytes=4096,
                    cpu1_thread_siblings="1", inherited_thp_disable=0)
        identity = dict(host=host, worker=dict(affinity=[1], worker_nonce="worker"), executables={"tool": "checksum"},
                        ordinary=True, policy={"Cpus_allowed_list": "1", "THP_enabled": "1"},
                        server_sha256="server", runtime_sha256="runtime")
        with mock.patch.object(study, "EXECUTABLES", study.model.fingerprint(identity["executables"])):
            study._identity(protocol, shard, platform, boot, identity)
            for original, changed in ((platform, dict(cpu_platform="other")), (platform, dict(threads_per_core=2)),
                                      (boot, dict(boot_id="other")), (host, dict(affinity=[0])),
                                      (identity, dict(ordinary=False)), (identity, dict(server_sha256="other")),
                                      (identity, dict(executables={})), (shard, dict(worker_nonce="other"))):
                with mock.patch.dict(original, changed), self.assertRaises(ValueError):
                    study._identity(protocol, shard, platform, boot, identity)
