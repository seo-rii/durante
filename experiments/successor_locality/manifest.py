"""Recover the exact enrolled payload metadata from its published file/digest rows."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def enrolled(name, key):
    spec = json.loads((HERE / name).read_bytes())
    rows = spec[key]
    files = {r["file"]: r["sha256"] for r in rows}
    if len(files) != len(rows):
        raise ValueError("duplicate registered filename")
    spec[key] = files
    return spec, (json.dumps(spec, indent=2) + "\n").encode()
