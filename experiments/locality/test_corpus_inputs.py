"""Check the corpus transfer boundary without Aonohako, toolchains or guests."""
import io
import tarfile
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import corpus_inputs as study


ELF = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)


def archive(items):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, raw in items:
            info = tarfile.TarInfo(path)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


class CorpusInputs(TestCase):
    def test_artifact_hash_format_and_exact_membership(self):
        items = [("cpp/Main", ELF), ("java/Main.class", b"class")]
        groups = {"cpp": {"Main": study.digest(ELF)}, "java": {"Main.class": study.digest(b"class")}}
        self.assertEqual(study._artifacts(archive(items), groups), {"cpp": ELF})
        for changed in (items[:1], items * 2, items + [("other/Main", ELF)], [items[0], ("java/Main.class", b"")]):
            with self.assertRaises(ValueError):
                study._artifacts(archive(changed), groups)
        with self.assertRaises(ValueError):
            study._artifacts(archive([("cpp/Main", b"")]), {"cpp": {"Main": study.digest(b"")}})

    def test_registration_binds_order_and_native_variants(self):
        cases, items = [], []
        languages = ["CPP20"] * 5 + ["RUST2024"] * 3 + ["JAVA21"] * 12
        problems = [p for group in study.NATIVE.values() for p in group] + [f"other-{i}" for i in range(12)]
        for lang, problem in zip(languages, problems, strict=True):
            src = study.digest(problem.encode())
            name = "Main.class" if lang == "JAVA21" else "Main"
            binary = ELF + problem.encode()
            items.append((src + "/" + name, binary))
            for i in range(1, 6):
                key = f"{problem}-{i}"
                cases.append(dict(case_id=key, problem=problem, variant=i, language=lang, entry_point="Main",
                                  source_sha256=src, artifact_digests={name: study.digest(binary)},
                                  input_sha256=study.digest(key.encode())))
        files = {"artifacts.tar.gz": archive(items), "packet.py": b"packet"}
        reg = dict(case_order=[r["case_id"] for r in cases], corpus_commit=study.ORIGINAL,
                   artifacts_archive_sha256=study.digest(files["artifacts.tar.gz"]),
                   source_sha256={"packet.py": study.digest(files["packet.py"])})

        def load(requests, corrupt=False):
            files["request-manifest.json"] = study.wire(dict(cases=requests))
            reg["request_manifest_sha256"] = study.digest(files["request-manifest.json"])
            files["registration.json"] = study.wire(reg)
            pins = {study.BASE: study.digest(files["registration.json"])}
            if corrupt:
                files["request-manifest.json"] += b" "

            def read(root, path, commit):
                self.assertEqual(commit, study.AONOHAKO)
                return files[path.rsplit("/", 1)[1]]

            with mock.patch.object(study, "git", read), mock.patch.object(study, "REGISTRATIONS", pins):
                return study.manifests(None)

        self.assertEqual(load(cases), [(study.BASE, reg, cases)])
        with self.assertRaises(ValueError):
            load(cases, corrupt=True)
        with self.assertRaises(ValueError):
            load(cases[::-1])
        for change in (dict(variant=2), dict(language="JAVA21"), dict(input_sha256=cases[-1]["input_sha256"])):
            with self.assertRaises(ValueError):
                load([dict(cases[0], **change), *cases[1:]])

    def test_measurement_replays_the_exact_worker_wire(self):
        reg = dict(raw_watchdog_ms=12000, accepted_limit_ms=6000, memory_mb=1536, wall_time_ms=30000,
                   stdout_capture_bytes=2097152, stdout_execution_bytes=2097152)
        request = (b'{"lang":"CPP20","problem_id":"component-live-wall-1","entry_point":"Main","stdin":"in",'
                   b'"binaries":[{"name":"Main","data_b64":"ZWxm"}],"emit_logs":true,'
                   b'"capture_limits":{"stdout_bytes":2097152},"expected_stdout":"out",'
                   b'"limits":{"time_ms":12000,"memory_mb":1536,"wall_time_ms":30000,"output_bytes":2097152}}')
        identity = dict(problem="wall", variant=1, language="CPP20", source_sha256="src",
                        input_sha256=study.digest(b"in"), expected_sha256=study.digest(b"out"),
                        request_sha256=study.digest(request))
        binary = study.digest(b"elf")
        case = dict(identity, case_id="wall-1", artifact_digests={"Main": binary})
        row = dict(identity, case="panel/wall-1", panel="panel", binary_sha256=binary, gce_samples_ns=[1])
        panels = [("panel", reg, [case, dict(case, language="JAVA21", case_id="java-1")])]
        args = SimpleNamespace(sources=None)
        material = {row["case"]: (b"in", b"out")}
        with mock.patch.object(study, "_recover", return_value=(panels, {"src": b"elf"})), \
                mock.patch.object(study, "_generate", return_value=material):
            self.assertEqual(list(study.inputs([row], args)), [(row, b"elf", b"in")])
            for changed in ([], [row, row], [dict(row, binary_sha256="other")], [dict(row, variant=True)],
                            [dict(row, request_sha256="other")], [dict(row, panel="different")]):
                with self.assertRaises(ValueError):
                    list(study.inputs(changed, args))
            for payload in ((b"in ", b"out"), (b"in", b"out\n")):
                material[row["case"]] = payload
                with self.assertRaises(ValueError):
                    list(study.inputs([row], args))
