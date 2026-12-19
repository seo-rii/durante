"""Measure first-touch costs with and without a separate compute phase."""
from . import assembly_clock, default_model as model, sweeps, walk_measure as trial

INPUTS = model.HERE / "sweeps-inputs.json.gz"
ARCHIVE = model.HERE / "sweeps.json.gz"
REGISTRATION = "3396cfc647ed4d1136b3c70c7daf1ac74ee30fb5210aab87478d8fcd6c29a497"
PIN = "24afb234fd97a906919e578fda9c861036ac8b69d59c5dcfbe80388bdc8e38bf"
STUDY = assembly_clock.study(sweeps, INPUTS, ARCHIVE, REGISTRATION, PIN)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
