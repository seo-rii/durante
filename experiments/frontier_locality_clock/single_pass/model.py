"""Check the compact frozen prices used for an ordinary frontier input."""
from hashlib import sha256
import json
from pathlib import Path

from experiments.frontier_fill_clock import score as fill
from experiments.frontier_locality_clock import score

MODEL_FILE = Path(__file__).with_name("model-v1.json")
MODEL_SHA256 = "fa437480193e742ec931c727d0bea6084cc90b1927efbc6aa18f23f0ce6254b0"


def load_model(path=MODEL_FILE):
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise ValueError(f"missing frozen frontier model: {path}") from None
    if sha256(raw).hexdigest() != MODEL_SHA256:
        raise ValueError("frozen frontier model digest does not match")
    record = json.loads(raw)
    sources = dict(calibration_commit="c0db21b178829e7a5a81f4a9b706555b37117718",
                   executable_sha256=fill.FRONTIER_ELF, fill_calibration_sha256=fill.RESULTS,
                   historical_locality_sha256=score.FEATURE_SHA,
                   panels={name: dict(registration_sha256=reg, primary_archive_sha256=archive)
                           for name, (_count, reg, archive) in score.HISTORY.items()})
    if record["version"] != 1 or record["sources"] != sources:
        raise ValueError("frozen frontier model sources do not match the calibration")
    return record["model"]
