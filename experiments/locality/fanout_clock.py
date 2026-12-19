"""Measure multiple data reads through one loaded pointer."""
from . import assembly_clock, default_model as model, fanout, walk_measure as trial

INPUTS = model.HERE / "fanout-inputs.json.gz"
ARCHIVE = model.HERE / "fanout.json.gz"
REGISTRATION = "9f55742314babca9cec368b8f70f6f7fd07afd4d616295d7d45d2421b61d6d7b"
PIN = "8905bd54758c145c3e05f6ea2ccf7f9353df01afcd2fe96cb362b0a8b2cf4773"
STUDY = assembly_clock.study(fanout, INPUTS, ARCHIVE, REGISTRATION, PIN)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
