"""Measure SIMD reloads that cross two recently written words."""
from . import assembly_clock, default_model as model, forwarding, walk_measure as trial

INPUTS = model.HERE / "forwarding-inputs.json.gz"
ARCHIVE = model.HERE / "forwarding.json.gz"
REGISTRATION = "b993c5e3ed3ae6e712210f386ca634da5c919a9845516fe20ce3cadc16a91d95"
PIN = "dd33f33c3a3c830736f8815e9c379ce603b26132f883d95dd361f4188f41232b"
STUDY = assembly_clock.study(forwarding, INPUTS, ARCHIVE, REGISTRATION, PIN)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
