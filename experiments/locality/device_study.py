"""Replay relative timings, native verdicts and cost with the single frozen v15 model."""
import argparse
import json
from pathlib import Path

from . import default_model as model, device, device_controls, device_metrics
from . import device_peers, device_replay, device_votes
from collect import require


PANELS = {"standard": device.STANDARD, "long": device.LONG, "clang": device.CLANG,
          "window": device.WINDOW, "memory": device.MEMORY}
LABELS = {"standard": "8 tasks", "long": "4 GCC", "clang": "4 Clang", "window": "Window", "memory": "4 Rust"}


def registered_score():
    schedules, reports, limits = {}, {}, {}
    for name, panel in PANELS.items():
        schedules[name], reports[name] = device_replay.results(panel)
        limits[name] = device_votes.registered_score(schedules[name], panel=panel)
    gcc, clang = schedules["long"], schedules["clang"]
    builds = device_controls.compiler_score(gcc, clang)
    direct = dict(standard=device_controls.registered_score(schedules["standard"]),
                  long=builds["long"], clang=builds["clang"],
                  window=device_controls.panel_score(schedules["window"], device.WINDOW),
                  memory=device_controls.panel_score(schedules["memory"], device.MEMORY))
    winners = device_votes.single_winners([dict(case, panel=name) for name, group in limits.items()
                                          for case in group["joint"]["winner_cases"]])
    return dict(authority="diagnostic_only", model_sha256=model.FROZEN_SHA256, pooled_winners=winners,
                worker_launches=sum(run["launches"] for run in (*reports.values(), *limits.values())),
                direct_launches=sum(run["launches"] for run in direct.values()),
                **reports, compiler=device_metrics.compilers(gcc, clang), limits=limits,
                direct=dict(direct, compiler=builds["compiler"], compiler_order=builds["order_by_round"]),
                peers=device_peers.registered_score())


def comparison(label, group):
    total = group["all"]
    stable = total["stable"]
    clear = total["stable_125"]
    ratio = total["durante"]["worse_of_two"]
    return (f"{label:<26} {stable['durante']['both']:>3}/{stable['n']:<3}    "
            f"{clear['durante']['both']:>3}/{clear['n']:<3}    "
            f"{ratio['within']['130']:>3}/{ratio['n']:<3}    {ratio['median']:>4.2f}x   {ratio['p95']:>4.2f}x")


def brief(score):
    lines = [f"Single ordinary measurement on new problems, {score['worker_launches']:,} worker launches, "
             f"{score['direct_launches']:,} direct native controls",
             "Order requires disjoint native ranges on both cores. Clear requires at least 1.25x on both.",
             "Ratio errors use the worse core per pair. Each panel reuses its cases across rows.",
             "                           Ordered    Clear      <=1.30x    Median  P95"]
    for key, name in LABELS.items():
        study = score[key]
        for item, label in (("algorithms", "solutions"), ("growth", "size"), ("distribution", "distribution")):
            if key == "window" and item == "growth":
                label = "width"
            lines.append(comparison(name + " / " + label, study["comparisons"][item]))
    lines.append(comparison("Same source, Clang / GCC", score["compiler"]))
    lines.append("Direct native controls, same order in at least 14 of 16 rounds per core")
    rounds = {label: score["direct"][key]["order_by_round"] for key, label in LABELS.items()}
    rounds["Clang / GCC"] = {"compiler": score["direct"]["compiler_order"]}
    for name, groups in rounds.items():
        for key, counts in groups.items():
            c = counts["14"]
            lines.append(f"{name:<12} {key:<15} {c['durante']}/{c['agree']} correct on both, "
                         f"instructions plus REP bytes {c['work']}/{c['agree']}")
    lines.append("Solution order, first CPU run and first estimate vs later native medians. Both cores must agree.")
    lines.append("                              Agreed            >=1.25x        Ratio <=1.30x        P95 cost of pick")
    lines.append("                         CPU     Durante     CPU     Durante     CPU     Durante     CPU   Durante")
    for key, label in LABELS.items():
        for kind, data in (("worker", score[key]), ("direct", score["direct"][key])):
            one = data["comparisons"]["algorithms"]["first_runs"]
            counts = [f"{one[gap][k]['both']:>3}/{one[gap]['n']:<3}" for gap in ("agreed", "agreed_125")
                      for k in ("cpu", "durante")]
            counts.extend(f"{one[k]['worse_of_two']['within']['130']:>3}/{one['n']:<3}" for k in ("cpu", "durante"))
            costs = [f"{one[k]['regret']['p95']:>5.2f}x" for k in ("cpu", "durante")]
            lines.append(f"{label:<10} {kind:<11}" + "  ".join(counts + costs))
    lines.append("Twofold slowdowns vs later native medians. First readings must agree on both cores.")
    lines.append("                       Slower identified   Both below 2x   Reference    Opposite by >=2x on either core")
    lines.append("                          CPU    Durante     CPU    Durante   split            CPU  Durante")
    for key, label in LABELS.items():
        for kind, data in (("worker", score[key]), ("direct", score["direct"][key])):
            band = data["comparisons"]["algorithms"]["first_runs"]["slowdowns"]["200"]
            counts = [f"{band[k][hits]:>3}/{band[total]:<3}" for hits, total in
                      (("detected", "slower"), ("closer", "closer")) for k in ("cpu", "durante")]
            reversed_ = [f"{band[k]['opposite_on_either_core']:>5}" for k in ("cpu", "durante")]
            lines.append(f"{label:<10} {kind:<11}" + "  ".join(counts)
                         + f"{band['unresolved']:>6}             " + "   ".join(reversed_))
    lines.append("Common deadlines on CPUs 2 and 0, 2 to 256 ms. One prediction per schedule.")
    lines.append("Held out: each first vote vs agreement of the four remaining native votes, excluding both firsts.")
    lines.append("Boundaries: highest agreed timeout and lowest agreed finish both correct, same holdout.")
    for key, label in LABELS.items():
        votes = score["limits"][key]["joint"]
        lines.append(f"{label}: {votes['consensus']}/{votes['n']} unanimous on all six native votes, "
                     f"{votes['conflict']} opposite unanimities, {votes['prediction_flips']} changing predictions")
        for name in ("forward", "reverse"):
            counts = votes[name]["consensus"]
            pairs = votes[name]["paired_limits"]
            lines.append(f"  {name:<9} {counts['correct']}/{counts['n']} agreed, {counts['missed_timeouts']} missed "
                         f"and {counts['false_timeouts']} false timeouts, "
                         f"{pairs['correct']}/{pairs['separated']} sole winners identified")
        lines.append("  Held out    " + "   ".join(f"{name} {s['correct']}/{s['n']}"
                                                  for name, s in votes["held_out"].items()))
        bounds = votes["boundaries"]
        lines.append("  Boundaries  " + "   ".join(f"{name} {s['both']}/{bounds['bracketed']}"
                                                  for name, s in bounds["held_out"].items()))
        lines.append(f"  Excluded    {bounds['timeout_only']} timeout only ({bounds['timeout_at_max']} at 256 ms), "
                     f"{bounds['finish_only']} finish only ({bounds['finish_at_min']} at 2 ms), "
                     f"{bounds['crossed']} crossed, {bounds['neither']} no agreement")
    lines.append("One solver passed on all four reference votes and the other timed out.")
    lines.append("Count each build, input and limit. F and R are the forward and reverse schedules.")
    lines.append("Upper bounds use all labels in hindsight, separately per row, measure and schedule.")
    lines.append("Scale uses one multiplier. Monotone allows any nondecreasing conversion.")
    lines.append("            CPU 2     CPU 0         F         R       Scale F/R     Monotone F/R   Work scale F/R   Work monotone F/R")
    for key, label in [*LABELS.items(), ("pooled", "All")]:
        item = score["pooled_winners"] if key == "pooled" else score["limits"][key]["joint"]["winners"]
        best = item["scale_ceiling"]
        actual = [f"{item[a]['correct']:>3}/{item['n']:<3}" for a in ("cpu2", "cpu0", "forward", "reverse")]
        ceilings = [f"{best['forward' + suffix][mode]:>7} / {best['reverse' + suffix][mode]:<4}"
                    for suffix in ("", "_work") for mode in ("maximum", "monotone")]
        lines.append((f"{label:<10}" + "   ".join(actual) + "   ".join(ceilings)).rstrip())
    item = score["pooled_winners"]
    lines.append(f"Correct at every separating limit for the same build and input, "
                 f"{item['repeated_pairs']} of {item['distinct_pairs']} pairs have several such limits.")
    lines.append("  " + "   ".join(f"{name} {item[name]['all_limits_correct']}/{item['distinct_pairs']}"
                                   for name in ("cpu2", "cpu0", "forward", "reverse")))
    return lines


def html(report):
    template = (model.HERE / "device_view.html").read_text(encoding="utf-8")
    marker = "__DEVICE_REPORT_JSON__"
    require(template.count(marker) == 1, "invalid comparison template")

    def details(source):
        charts = {"compiler": {"details": source["compiler"]["details"]}}
        for name in PANELS:
            entries = source[name]["comparisons"]
            charts[name] = {"comparisons": {k: {"details": v["details"]} for k, v in entries.items()}}
        return charts

    charts = details(report)
    charts["direct"] = details(report["direct"])
    charts["passes"] = {k: v["joint"]["passes"] for k, v in report["limits"].items()}
    payload = json.dumps(charts, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return template.replace(marker, payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", action="store_true")
    parser.add_argument("--html", type=Path, help="also write a new standalone comparison viewer")
    args = parser.parse_args()
    result = registered_score()
    if args.html:
        document = html(result)
        with args.html.open("x", encoding="utf-8") as out:
            out.write(document)
    print("\n".join(brief(result)) if args.brief else json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
