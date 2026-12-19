"""Measure division and square root throughput and dependency chains."""
from . import assembly_clock, default_model as model, fp_units, walk_measure as trial

INPUTS = model.HERE / "fp_units-inputs.json.gz"
ARCHIVE = model.HERE / "fp_units.json.gz"
REGISTRATION = "23c065505777e089339bbfb441a6f9e64583298ea832f583fc9a476a8438298a"
PIN = "de1f39d31ce9188783cfe7bf6b36e64b2e0b23c589f78d6affdf3f6e536f2d04"
STUDY = assembly_clock.study(fp_units, INPUTS, ARCHIVE, REGISTRATION, PIN, candidate=trial.PHASE)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
