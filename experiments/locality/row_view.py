"""Rebuild a Korean comparison of repeated, paired client measurements."""
import json
from pathlib import Path
import re

from . import default_model as model, row_origins, trial_automaton, trial_entry as entry, trial_origins
from collect import require


def exact(value, divisor=1):
    """Only emit positive integers that survive JSON and JavaScript arithmetic."""
    require(type(value) is int and value > 0 and value % divisor == 0
            and value // divisor < 2**53, "inexact viewer value")
    return value // divisor


def estimates(arms):
    result = []
    for arm in ("base", "plus"):
        require(arm in arms and len(arms[arm]) == 2, "missing repeat")
        result.extend(exact(row["worker_ns"]) for row in arms[arm])
    return result


def check_name(name):
    # Labels are also the first column of the downloadable CSV.
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]*", name), "unexpected case label")


def paired_rows(groups, limits, times, *, cpus=entry.CPUS):
    """Share the four-run native mean and the votes at each limit across both CPUs."""
    require(cpus in (entry.CPUS, row_origins.PANEL.cpus) and groups.keys() == set(cpus)
            and all(times.keys() <= g.keys() for g in groups.values()),
            "incomplete paired measurements")
    votes = {}
    for (name, ms), outcome in limits.items():
        require(outcome in (entry.votes.AC, entry.votes.TLE, None), "unexpected deadline decision")
        require(exact(ms) * 1_000_000 < 2**53, "inexact deadline")
        votes.setdefault(name, {})[ms] = None if outcome is None else outcome == entry.votes.TLE
    require(votes.keys() == times.keys(), "incomplete native references")
    rows = []
    for name in sorted(times):
        check_name(name)
        native = exact(times[name], 4)
        values = [[native, *estimates(groups[cpu][name])] for cpu in cpus]
        rows.append([name, values, votes[name]])
    return rows


def control_rows(groups):
    """The eight native control readings belong to the same CPU as the estimates."""
    cpus = row_origins.PANEL.cpus
    require(groups.keys() == set(cpus) and groups[cpus[0]].keys() == groups[cpus[1]].keys(),
            "different control inputs")
    rows = []
    for name in sorted(groups[cpus[0]]):
        check_name(name)
        values = []
        for cpu in cpus:
            arms = groups[cpu][name]
            require(len(arms.get("native", ())) == 8, "missing native readings")
            native = exact(model.native.twice_median(exact(t) for t in arms["native"]), 2)
            values.append([native, *estimates(arms)])
        rows.append([name, values])
    return rows


def read_original(key, cpu):
    study = {"paired": trial_origins, "controls": row_origins, "transfer": trial_automaton}[key]
    return study.read(cpu)


def measurements(panel, reader, key, specs, frozen):
    check = row_origins.checked if key in ("controls", "walk", "scales") else entry.checked
    groups, hosts = {}, set()
    for cpu in panel.cpus:
        data = reader(key, cpu)
        groups[cpu] = check(data, cpu, specs, frozen, panel)
        hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
    require(len(hosts) == 1, "different host or kernel")
    return groups


NOTES = {
    "transfer": "상태 수와 기호열을 고정하고 방문 범위를 바꿨습니다. C++과 Rust에서 행 우선·열 우선 배치를 비교합니다.",
    "screen": "행 번호 복사, 행 크기, 영역 순서가 영향을 미치는지 확인하는 조립어 대조군입니다.",
    "interleave": "두 영역을 번갈아 읽습니다. 9바이트·15바이트 행을 순차·부분 섞기·전체 섞기 순서로 비교합니다.",
    "walk": "읽는 주소와 순서는 같습니다. 직전 읽기 결과로 다음 행을 고르는 경우와 독립적으로 계산하는 경우를 비교합니다.",
    "roads": "두 갈래 도로망의 이동과 통행료 계산입니다. 3차 후보를 고정한 뒤 추가했고 4차 후보 설계에 사용했습니다.",
    "transducer": "다음 상태와 점수를 한 표에 넣거나 분리합니다. 4차 후보를 고정한 뒤 추가했고 5차 후보 설계에 사용했습니다.",
    "scales": "동일 주소 실험에서 빠졌던 10개 크기입니다. 네 방식 모두 26,534,340개 명령을 실행합니다. 크기로 검색할 수 있습니다.",
    "codebook": "트리와 조회표로 같은 비트열에서 기호 262,144개를 읽습니다. 6차 후보를 고정한 뒤 추가했고 7차 후보 설계에 사용했습니다.",
    "branches": "같은 트리를 너비 우선과 전위 순서로 저장해 키 131,072개를 분류합니다. 7차 후보를 고정한 뒤 추가했고 8차 후보 설계에 사용했습니다.",
    "branchWorker": "트리 배치 실험과 같은 예측을 워커의 네이티브 시간과 대조합니다. 시간 제한별로 네 번의 판정을 확인할 수 있습니다.",
    "xorWorker": "8차 후보를 고정한 뒤 처음 측정한 최근접 XOR입니다. 워커의 네이티브 시간과 제한별 판정을 사용합니다.",
    "xorLocal": "XOR 워커 비교와 같은 예측입니다. 시간 기준은 예측을 측정한 CPU에서 실행한 네이티브 8회의 중앙값입니다.",
    "xorCount": "첫 XOR 측정 뒤에 사전과 실행 파일은 그대로 두고 질의를 1개와 65,536개로 바꿨습니다. 두 경우 모두 사전 구성 시간을 포함합니다.",
}


def comparison(key, title, change, study, reader, specs, frozen, limits, times):
    sets = {}
    for name, panel in study.PANELS.items():
        require(panel.clients == study.CLIENTS, "different panel clients")
        require(panel.cpus == (entry.CPUS if name == "paired" else row_origins.PANEL.cpus),
                "different viewer CPU order")
        groups = measurements(panel, reader, name, specs[name], frozen)
        if name == "paired":
            data = paired_rows(groups, limits, times)
            result = trial_origins.repeat_decisions(groups, limits)
            count = sum(map(sum, result["correct_counts"]))
            note = (f"전체 {len(specs[name]):,}개 중 네이티브 기준이 있는 {len(data):,}개로 오차를 계산했습니다. "
                    f"실제 판정이 일치한 {count:,}건 중 예측이 네 번 모두 오답에서 정답으로 바뀐 경우는 "
                    f"{result['corrected']}건, 반대는 {result['regressed']}건입니다. "
                    f"실제 판정이 갈린 {len(limits) - count:,}건은 제외했습니다.")
            sets["all"] = dict(data=data, cpus=panel.cpus, note=note)
            costs = [entry.cost(g)["total"] for g in groups.values()]
            a, b = [sum(t[arm]["cpu_ns"] for t in costs) / 1e9 for arm in ("base", "plus")]
            cost = (f"{change}. 64문제의 실행 파일과 입력 조합 {len(specs[name]):,}개를 CPU 0과 3에서 후보별로 두 번씩 "
                    f"측정했습니다. 계측에 쓴 CPU 시간은 {a:,.3f}초에서 {b:,.3f}초로 바뀌었습니다({(b/a-1)*100:+.2f}%). "
                    "비교마다 측정 시점은 다릅니다.")
        elif name == "controls":
            data = control_rows(groups)
            for label in ("screen", "interleave"):
                subset = [r for r in data if r[0].startswith("interleave/") == (label == "interleave")]
                sets[label] = dict(data=subset, cpus=panel.cpus, note=NOTES[label])
        else:
            sets[name] = dict(data=control_rows(groups), cpus=panel.cpus, note=NOTES[name])
    return dict(id=key, title=title, sets=sets, cost=cost, **study.CLIENTS)


def endpoint_sets(frozen):
    """Keep the new worker schedules and the later query-count check outside the historical totals."""
    from . import trial_final_rows, trial_v15r1, trial_xor_count, trial_xornearest
    clients = trial_final_rows.CLIENTS
    cpus = row_origins.PANEL.cpus
    trials = (("branchWorker", trial_final_rows, trial_v15r1.BRANCHES),
              ("xorWorker", trial_xornearest, trial_v15r1.XOR))
    captures = {key: [] for _, _, (key, _) in trials}
    for key, _, data, _ in trial_v15r1.captures(captures):
        captures[key].append(data)
    result = {}
    for label, study, (key, name) in trials:
        panel = study.PANELS[name]
        require(panel.clients == clients and panel.cpus == cpus, "different endpoint protocol")
        specs = study.cases(name)
        groups = measurements(panel, study.read, name, specs, frozen)
        native = entry.server_group(trial_v15r1.TRANSFERS[key], captures[key])
        limits, times = entry.references(specs, groups=[native])
        require(len(times) == len(specs), "missing endpoint reference")
        result[label] = dict(data=paired_rows(groups, limits, times, cpus=cpus), cpus=cpus, note=NOTES[label])
        if label == "xorWorker":
            result["xorLocal"] = dict(data=control_rows(groups), cpus=cpus, note=NOTES["xorLocal"])
    panel = trial_xor_count.PANEL
    require(panel.clients == clients and panel.cpus == cpus, "different query-count protocol")
    groups = measurements(panel, lambda _, cpu: trial_xor_count.read(cpu), "xor-count",
                          trial_xor_count.cases(), frozen)
    result["xorCount"] = dict(data=control_rows(groups), cpus=cpus, note=NOTES["xorCount"])
    return result


def versions():
    from . import (trial_cadence, trial_feedback, trial_final_rows, trial_loop_rows, trial_record_walk,
                   trial_row_total, trial_table_loop, trial_tree_rows, trial_warm_rows)
    sources = (
        ("origins", "1차 · 이동 거리", "행 복사 감지 → 이동 거리", trial_origins),
        ("cadence", "2차 · 행별 반복 주기", "행 복사 감지 → 행별 반복 주기", trial_cadence),
        ("feedback", "3차 · 다음 인덱스 추적", "반복 주기 → 다음 인덱스 추적", trial_feedback),
        ("records", "4차 · 같은 레코드의 두 값", "다음 인덱스 추적 → 같은 레코드의 두 값", trial_record_walk),
        ("tables", "5차 · 두 배열과 직접 갱신", "같은 레코드의 두 값 → 두 배열과 직접 갱신", trial_table_loop),
        ("warmRows", "6차 · 최근에 방문한 행", "두 배열과 직접 갱신 → 최근에 방문한 행", trial_warm_rows),
        ("treeRows", "7차 · 두 갈래 트리", "최근에 방문한 행 → 부호 있는 트리 링크", trial_tree_rows),
        ("loopRows", "8차 · 트리 반복문", "부호 있는 트리 링크 → 트리 반복문", trial_loop_rows),
        ("totalRows", "전체 · 기존 수집기와 6차", "행 복사 감지 추가 전 → 6차 후보", trial_row_total),
        ("finalRows", "전체 · 기존 수집기와 8차", "행 복사 감지 추가 전 → 8차 후보", trial_final_rows),
    )
    specs = {name: trial_final_rows.cases(name) for name in trial_final_rows.PANELS}
    limits, times = entry.references(specs["paired"])
    frozen = model.read_model()
    for key, title, change, study in sources:
        reader = read_original if study is trial_origins else study.read
        report = comparison(key, title, change, study, reader, specs, frozen, limits, times)
        if study is trial_final_rows:
            report["sets"].update(endpoint_sets(frozen))
        yield report


def html():
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    require(template.count("__PAYLOAD__") == 1, "different viewer template")
    data = json.dumps(dict(versions=list(versions())), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return template.replace("__PAYLOAD__", data.replace("<", r"\u003c"))
