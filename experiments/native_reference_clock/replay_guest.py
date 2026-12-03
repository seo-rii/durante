"""Read the three independently registered native-only journals and their cloud receipts."""
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.contest_shape_clock.replay import qualified_rows


def read_boots(folder, freeze, payload=None):
    if not __debug__:
        raise RuntimeError("replay requires Python assertions")
    reg = json.loads((folder / "registration.json").read_bytes())
    groups = {}
    identities = []
    for phase in ("primary", "repeat", "cross"):
        evidence = folder / "evidence" / phase
        receipt = json.loads((evidence / "cloud.json").read_bytes())
        copies = receipt["independent_downloads"]
        assert copies["first_sha256"] == copies["second_sha256"] == copies["remote_sha256"] == receipt["raw"]["remote_sha256"]
        assert receipt["attempt"]["phase"] == phase and receipt["attempt"]["zone"] == "asia-northeast3-a"
        host = receipt["platform"]
        assert host["image_id"] == "2250282185721494505" and host["zone"] == receipt["attempt"]["zone"]
        with tarfile.open(evidence / "guest.tar.gz") as archive:
            platform = json.load(archive.extractfile("output/platform.json"))
        assert platform["phase"] == phase
        if phase == "cross":
            assert host["cpu_platform"].startswith("Intel ") and "Intel" in platform["model"]
            expected_host = (1, "n2-standard-4", host["cpu_platform"])
        else:
            assert "AMD" in platform["model"]
            expected_host = (1, "n2d-standard-4", "AMD Milan")
        ids = receipt["identity"]
        identities.append((receipt["attempt"]["name"], ids["instance"], ids["disk"], platform["boot_sha256"]))
        order = [tuple(row) for row in reg["orders"][phase]]
        groups[phase] = qualified_rows(folder, freeze, order, reg["expected"], payload, evidence_dir=evidence,
                                       expected_host=expected_host)
    if any(len(set(pair)) != 3 for pair in zip(*identities)):
        raise ValueError("the three phases require independent VM, disk and boot identities")
    return groups
