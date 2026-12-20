"""Check integer memory operands against the unchanged motion client on each group of problems."""
import argparse
import json

from . import trial_operands, trial_update_history, trial_update_score, trial_v15r1 as worker


def score():
    controls = dict(keyslots=worker.KEYSLOTS, updates=worker.UPDATES, operands=worker.OPERANDS)
    return trial_update_score.evaluate(trial_operands, controls, "operands")


def history():
    return trial_update_history.score(source=trial_operands)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="replay the 66 earlier problems and repeated limits")
    print(json.dumps(history() if parser.parse_args().history else score(), allow_nan=False, indent=2))
