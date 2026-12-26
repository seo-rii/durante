"""Score one scaled-index group on the original and intermediate grids."""
import argparse
import json

from . import (trial_indexed_pairs as clients, trial_links_results, trial_owner_recordings,
               trial_owner_span, trial_owner_windows, trial_ready_window_results as windows)
from .device_votes import TLE
from collect import require


REGISTRATIONS = {batch.GROUPS[1]: batch for batch in (*windows.REGISTRATIONS, trial_owner_span)}


def recordings(key):
    """Check all streams sharing an archive, even when displaying just one group."""
    require(key in REGISTRATIONS, "unregistered scaled index recording")
    if key == clients.NEW:
        return windows.recordings(source=clients, registrations=(trial_owner_span,), plan=trial_owner_windows,
                                  reader=trial_owner_recordings.read, development_only=False)
    return windows.recordings(source=clients)


def changes(replay, times, *, baseline="base"):
    """Keep unanimous changes and identify which confirmed late inputs explain a new timeout."""
    require(baseline in ("base", "installed"), "invalid lookup comparison baseline")
    pooled = replay["results"]["pooled"]
    result = {}
    for unit in ("input_limits", "submissions"):
        moved = pooled[unit]["changes_to_plus"][baseline]
        for phase in ("original", "repeat"):
            earlier = replay["results"][phase][unit]["changes_to_plus"][baseline]
            for direction in ("corrected", "regressed"):
                require(all(change in earlier[direction] for change in moved[direction]),
                        "pooled change missing from a recording")
        result[unit] = moved
    rows = {(r["program"], r["ms"]): r for r in replay["rows"]}
    causes = []
    for change in result["submissions"]["corrected"]:
        if change["native"] != TLE:
            continue
        ms = change["ms"]
        row = rows[change["case"], ms]
        require(row["pooled"] == TLE and row["timeouts"], "no confirmed late input")
        late = [name for name in row["timeouts"] if min(times[name]["plus"]) > ms * 1_000_000]
        causes.append(dict(**change, matching_inputs=late))
    return dict(**result, corrected_timeouts=causes)


def compare(key, source, registration, meta, panels):
    """Keep the same estimates, clients and registration across both deadline grids."""
    data, repeated, identity = panels[key]
    regular = trial_links_results.score(source=source, registration=registration)
    require(regular["server"] == meta["server"] and regular["model_sha256"] == meta["model_sha256"]
            and regular["direct"]["clients"] == meta["clients"] and regular["installed"] == meta["installed"]
            and tuple(regular["direct"]["cpus"]) == source.PANELS[key].cpus
            and regular["requests"] == identity["prior_registration"]
            and regular["direct"]["registration"] == identity["direct_registration"],
            "different indexed comparison")
    times = regular["times_ns"]
    require(all({name: r[arm] for name, r in times.items()} == values
                for arm, values in data["readings"].items()), "different indexed estimates")
    middle = windows.group(data, repeated, identity)
    matched = dict(regular=changes(regular["replay"], times), windows=changes(middle, times))
    return dict(**meta, group=key, original=regular, windows=middle, changes=matched)


def score(key):
    meta, panels = recordings(key)
    return compare(key, clients, REGISTRATIONS[key], meta, panels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=REGISTRATIONS)
    print(json.dumps(score(parser.parse_args().group), indent=2, allow_nan=False))
