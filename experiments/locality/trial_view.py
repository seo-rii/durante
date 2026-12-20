"""Generate a self-contained comparison of single CPU and Durante observations."""
import argparse
import json
from pathlib import Path
from string import Template

from . import phase_replay, trial_clock, trial_limits as limits, trial_replay as replay, trial_worker
from collect import require

CAMPAIGNS = {c.name: c for c in (
    phase_replay.PHASE, phase_replay.ARITHMETIC, phase_replay.FEEDBACK,
    phase_replay.ROTATION, phase_replay.TRAFFIC, phase_replay.FOOTPRINT,
    phase_replay.OVERLAP, phase_replay.DEPTH, phase_replay.CURSORS, phase_replay.RESIDENT,
    phase_replay.RECURRENCE, phase_replay.TRAVERSAL, phase_replay.LAYOUT, phase_replay.ADDRESS,
    phase_replay.BRANCHES, phase_replay.WRITEBACK,
)}
CLIENTS = {c.candidate: c for c in CAMPAIGNS.values()}

LABELS = {
    "midrank": "정렬 후 가운데 두 값 중 작은 값",
    "routecost": "순환 그래프의 최단 거리 합",
    "windowmax": "길이 257인 이동 구간별 최댓값 합",
    "districts": "서로 도달할 수 있는 정점 쌍의 수",
    "hullarea": "볼록 껍질 넓이의 두 배",
    "runlength": "연속된 바이트의 압축 크기와 구간 끝의 합",
    "brackets": "올바른 괄호 부분 문자열 수",
    "lanes": "관문 통과 시간과 지연",
    "colors": "두 목록의 같은 색 카드 쌍",
    "spans": "겹친 구간의 전체 길이",
    "canvas": "격자 칸마다 겹친 직사각형 수",
    "packs": "배낭에 담을 물건 고르기",
    "inverses": "나머지 연산의 곱셈 역원",
    "mirrors": "회문인 부분 문자열 수",
    "opcodes": "누산기 프로그램 반복 실행",
    "prefixes": "서로 다른 이진 접두사 수",
    "merges": "정렬된 이벤트 스트림 병합",
    "plots": "격자의 최대 빈 직사각형",
    "tickets": "티켓 번호별 소유자 조회",
    "screens": "이미지의 세로 구간 합",
    "junctions": "가중 그래프의 최소 신장 트리",
    "substrings": "겹치는 문자열 검색",
    "choices": "예산 안에 드는 부분집합 수",
    "bilinear": "정수 행렬 곱",
    "edits": "삽입과 삭제로 구하는 편집 거리",
    "tails": "위치별 최장 증가 부분 수열",
    "ancestors": "조상 찾기와 이진 점프",
    "ledger": "공유 거래 내역과 계좌 잔액",
    "tallies": "출입구별 누적 인원 조회",
    "pursuit": "네 순환 코스의 최소 출발 연료",
    "neighbors": "다음 출발편 찾기",
    "records": "연승 구간과 최장 연승",
    "epochs": "방문 기록의 반복 초기화",
    "radix": "32비트 정수 정렬",
    "writecalls": "표준 출력 버퍼 크기",
    "visitset": "서로 다른 방문 지점",
    "prefilled": "방문 비용과 표 초기화",
    "affine": "64비트 점화식 반복",
    "transpose": "행렬 전치",
    "paircounts": "같은 값의 원소 쌍",
    "readcalls": "표준 입력 버퍼 크기",
    "thresholds": "기준값 이하인 원소 수",
    "common": "최장 공통 부분 수열",
    "connectivity": "기지국 개통과 연결 여부",
    "cargoes": "화물 최대 동시 적재량",
    "sensors": "센서 시계열 평활",
    "paths": "격자 경로 수",
    "primes": "소수 세기",
    "rolling": "이동 구간 최댓값",
    "fractions": "두 팀의 합산 승률",
    "newton": "정사각형 타일 재사용",
    "skyline": "히스토그램 최대 직사각형",
    "divisor": "최대공약수",
    "tiles": "격자 구간합",
    "radius": "원 안의 점 쌍",
    "reach": "서로 다른 부분합",
    "echo": "직접 합성곱과 FFT",
    "bundles": "최소 비용 파일 병합",
    "closure": "방향 그래프 도달성",
    "border": "문자열 패턴 검색",
    "digits": "십진수 입력",
    "ranking": "역전 수",
    "islands": "격자 연결 요소",
    "range_min": "구간 최솟값",
    "walk": "인덱스 경계 검사",
    "orbit": "반복 이동과 이진 점프",
    "relay": "직전 탐색의 결과 재사용",
    "unroll": "반복문 펼치기",
    "scan": "조건부 합산",
    "lookup": "이진 탐색과 트리",
    "streak": "연속 구간 세기",
    "products": "배열 곱과 벡터화",
    "lead": "연승 점수",
    "pitch": "배열 접근 간격",
    "frontier": "최단 경로",
}


def observations(base, plus):
    """All four times are integers in half-nanoseconds, in fixed core order."""
    require(len(base) == len(plus) == len(replay.trial.CPUS), "missing CPU")
    result = []
    for a, b in zip(base, plus, strict=True):
        refs = a["references"]
        require(a["case"] == b["case"] and refs == b["references"] and len(refs) > 1,
                "unmatched timings")
        values = [replay.model.native.twice_median(refs[1:]), 2 * refs[0],
                  2 * a["estimates"][0], 2 * b["estimates"][0]]
        require(all(type(v) is int and 0 < v < 2**53 for v in values), "invalid timing")
        result.append(values)
    return result


def compact(panels, deadlines=limits.limits.LIMITS):
    """Store timings once. Keep the original orientation of each comparison."""
    result = {}
    for name, panel in panels.items():
        base, plus = (panel["arms"][k] for k in ("base", "plus"))
        a, b = base["timings"], plus["timings"]
        require(a.keys() == b.keys(), "unmatched builds")
        timings = {key: observations(a[key], b[key]) for key in a}
        pairs = {}
        axes = replay.AXES[name]
        for axis in (*axes, *(["builds"] if "builds" in plus else [])):
            rows = base[axis]["pairs"]
            require(plus[axis]["pairs"] == rows, "unmatched contrasts")
            require(all(i != j and i in timings and j in timings for i, j in rows),
                    "unknown trial case")
            pairs[axis] = rows
        result[name] = dict(label=LABELS[name], methods=axes[0], pairs=pairs, timings=timings)
        if "votes" in panel:
            require(panel["votes"].keys() == timings.keys(), "unmatched worker votes")
            for record in panel["votes"].values():
                require(len(record) == len(deadlines)
                        and all(len(pair) == len(replay.trial.CPUS)
                                and all(len(run) == 3 and all(type(v) is int and v in (0, 1) for v in run)
                                        for run in pair) for pair in record), "invalid worker votes")
            result[name]["votes"] = panel["votes"]
    return result


def worker_panels(source, specs, cells, values, deadlines):
    """Use the three finishes on each worker core and keep all eight deadline votes."""
    recorded = {}
    for i, spec in enumerate(specs):
        votes = []
        for ms in deadlines:
            cell = cells[i, ms]
            votes.append([[int(v == limits.votes.AC) for v in cell[f"cpu{cpu}"]] for cpu in replay.trial.CPUS])
        recorded[spec["problem"], spec["label"]] = votes
    require(values.keys() == recorded.keys(), "censored time at the viewer reference limit")
    panels = {}
    for name, panel in source.items():
        cases = {key: refs for (k, key), refs in values.items() if k == name}
        if not cases:
            continue
        require(cases.keys() <= panel["arms"]["plus"]["timings"].keys(), "unknown worker input")
        arms = {}
        for arm, source_arm in panel["arms"].items():
            timing = {key: [dict(row, references=refs) for row, refs in
                            zip(source_arm["timings"][key], pair, strict=True)]
                      for key, pair in cases.items()}
            groups = {k: dict(pairs=[(a, b) for a, b in source_arm[k]["pairs"] if a in cases and b in cases])
                      for k in (*replay.AXES[name], "builds")}
            arms[arm] = dict(timings=timing, **groups)
        panels[name] = dict(arms=arms, votes={key: recorded[name, key] for key in cases})
    return panels


def worker_study(source, batch):
    require(source["panels"].keys() == batch.studies.keys(), "incomplete worker source")
    specs = limits.registered(batch)
    runs = [limits.read(cpu, batch) for cpu in replay.trial.CPUS]
    cells = limits.vote_cells(runs, specs, deadlines=batch.deadlines)
    values = trial_worker.finish_times(runs, specs, max(batch.deadlines))
    panels = worker_panels(source["panels"], specs, cells, values, batch.deadlines)
    for name, panel in panels.items():
        study = batch.studies[name]
        raw = None
        if source["candidate"] == study.clients["plus"]:
            raw = replay.revision.read(study.archive)
            require(replay.model.fingerprint(raw) == study.digest, "different meter readings")
        for arm, worker_arm in panel["arms"].items():
            cases = worker_arm["timings"]
            source_arm = source["panels"][name]["arms"][arm]
            if raw is not None:
                costs = [row["cpu_ns"] for run in raw for row in run["rows"]
                         if row["case"] in cases and row["arm"] == arm]
                require(len(costs) == 4 * len(cases), "different metered repetitions")
            else:
                full = source_arm.get("meter_cpu_ns", {})
                require(source["candidate"] in CLIENTS
                        and full.keys() == source_arm["timings"].keys()
                        and sum(full.values()) == source_arm["cpu_ns"], "different replay costs")
                costs = [full[k] for k in cases]
            worker_arm["cpu_ns"] = sum(costs)
    return dict(candidate=source["candidate"], panels=panels,
                aggregate={k: replay.summary(panels, k) for k in ("base", "plus")})


def studies():
    transfer = trial_clock.score("transfer")
    extension = replay.transfer_score(replay.EXTENSION)
    return dict(worker=worker_study(transfer, limits.TRANSFER),
                worker_extra=worker_study(extension, limits.EXTENSION),
                transfer=transfer, extension=extension, development=trial_clock.score("development"))


def phase_studies(**flags):
    from . import phase_summary

    require(flags.keys() <= CAMPAIGNS.keys(), "unknown campaign")
    selected = [CAMPAIGNS[name] for name, enabled in flags.items() if enabled]
    require(len(selected) <= 1, "different clients")
    campaign = selected[0] if selected else phase_replay.PHASE
    trials, batches = phase_summary.studies(campaign)
    results = {"development": trials["development"]}
    # This later holdout remains separate from the original campaign totals.
    if campaign is phase_replay.WRITEBACK:
        results["density"] = replay.transfer_score(replay.DENSITY)
        results["worker_density"] = worker_study(results["density"], limits.DENSITY)
    for name, batch in batches.items():
        key = {"transfer": "worker", "extension": "worker_extra"}.get(name, "worker_" + name)
        results[name] = trials[name]
        results[key] = worker_study(trials[name], batch)
    return results


def covers(batch, candidate):
    """A batch must belong to the original measurements or the selected replay."""
    campaign = CLIENTS.get(candidate)
    return campaign is not None and (
        campaign.groups.get(batch.prefix) is batch.studies
        or all(study.clients["plus"] == candidate for study in batch.studies.values()))


def dispatch_html():
    """Read two clocks from each first Dispatch report, with one fixed price table."""
    from . import trial_dispatch, trial_projection

    frozen = replay.model.read_model()
    candidate = trial_dispatch.CLIENTS["plus"]
    runs, groups = trial_projection.paired_groups()
    require(groups.keys() == trial_dispatch.BATCHES.keys(), "incomplete Dispatch history")
    for group in groups.values():
        group["samples"] = trial_projection.samples(group, runs, "plus", frozen)
    groups = dict(groups, unseen=trial_projection.transfer(limits.UNSEEN, candidate, frozen))
    return projection_html(groups, trial_dispatch.BATCHES, candidate, "plus")


def installed_html(*, v15r1=False):
    """Use the selected installation's reports and its registered native comparisons."""
    from . import phase_summary

    if v15r1:
        from . import trial_v15r1
        groups, client = trial_v15r1.viewer_groups(), replay.model.R1_CLIENT
    else:
        from . import trial_package
        groups, client = trial_package.viewer_groups(), replay.model.NEW_CLIENT

    return projection_html(groups, phase_summary.HISTORY, client, "installed")


def projected_series(group, arm, *, clock=None):
    """Preserve the comparison pairs while converting all readings to the worker clock."""
    from . import trial_projection, worker_clock

    require(all(arm in panel["arms"] for panel in group["panels"].values()), "different projection source")
    times = trial_projection.project(group, arm, worker_clock.WORKER if clock is None else clock)
    return {name: dict(panel["arms"][arm], timings=times[name]["arms"]["projected"]["timings"])
            for name, panel in group["panels"].items()}


def sparse_html():
    """Compare frozen conversions using the same first installed report on each CPU."""
    from . import phase_summary, trial_prospective, trial_sparse

    def clocks(group):
        alternative = dict(group, samples=group["candidate_samples"])
        return projected_series(group, "installed"), projected_series(alternative, "installed", clock=trial_sparse.SPARSE)

    batches = {**trial_prospective.BATCHES, **phase_summary.HISTORY}
    return worker_html(trial_prospective.viewer_groups(), batches, clocks,
                       candidate=replay.model.R1_CLIENT, installed=True, sparse=True)


def rows_html():
    """Apply the same public conversion to the first report from each direct client."""
    from . import trial_projection, trial_rows

    runs, groups = trial_rows.paired_groups()
    frozen = replay.model.read_model()

    def clients(group):
        for arm in ("base", "plus"):
            samples = trial_projection.samples(group, runs, arm, frozen)
            yield projected_series(dict(group, samples=samples), arm)

    return worker_html(groups, trial_rows.BATCHES, clients, rows=True, control=trial_rows.CLIENTS["base"],
                       candidate=trial_rows.CLIENTS["plus"])


def projection_html(groups, history, candidate, arm):
    def clocks(group):
        projected = projected_series(group, arm)
        raw = {name: panel["arms"][arm] for name, panel in group["panels"].items()}
        return raw, projected

    batches = dict(history, unseen=limits.UNSEEN)
    flag = "installed" if arm == "installed" else "dispatch"
    return worker_html(groups, batches, clocks, candidate=candidate, **{flag: True})


def worker_html(groups, batches, series, **identity):
    from . import trial_startup

    require(groups.keys() == batches.keys(), "different projection batches")
    trial_startup.disjoint(groups.values())

    data = dict(**identity, cpus=replay.trial.CPUS, limits=limits.limits.LIMITS, worker_limits={})
    calibration = {limits.limits.LIMITS: "worker_calibration",
                   limits.worker.SUSTAINED_LIMITS: "worker_calibration_long"}
    for key, batch in batches.items():
        group = groups[key]
        require(group["deadlines"] == batch.deadlines and batch.deadlines in calibration,
                "different worker deadline grid")
        require(group["panels"].keys() == batch.studies.keys(), "different projection source")
        suite = "worker_" + key if key in ("density", "unseen", "prospective") else calibration[batch.deadlines]
        data["worker_limits"][suite] = batch.deadlines
        before, after = series(group)
        panels = {}
        for name, study in batch.studies.items():
            builds = dict(pairs=replay.build_pairs(study))
            panels[name] = dict(arms=dict(base=dict(before[name], builds=builds),
                                          plus=dict(after[name], builds=builds)))
        workers = worker_panels(panels, group["specs"], group["cells"], group["finishes"], batch.deadlines)
        data.setdefault(suite, {}).update(compact(workers, batch.deadlines))
    return render(data)


def html(transfer, development, *, extension=None, worker=None, worker_extra=None,
         holdout=None, worker_holdout=None, arithmetic=None, worker_arithmetic=None,
         sequences=None, worker_sequences=None, sustained=None, worker_sustained=None,
         complexity=None, worker_complexity=None, thresholds=None, worker_thresholds=None,
         affine=None, worker_affine=None, access=None, worker_access=None,
         transfers=None, worker_transfers=None, arrays=None, worker_arrays=None,
         records=None, worker_records=None, routes=None, worker_routes=None,
         queries=None, worker_queries=None, lineage=None, worker_lineage=None,
         strings=None, worker_strings=None, searches=None, worker_searches=None,
         workloads=None, worker_workloads=None, scans=None, worker_scans=None,
         structures=None, worker_structures=None, grids=None, worker_grids=None,
         challenges=None, worker_challenges=None, arrangements=None, worker_arrangements=None,
         density=None, worker_density=None):
    require(transfer["panels"].keys() == replay.TRANSFER.keys()
            and development["panels"].keys() == replay.STUDIES.keys(), "incomplete studies")
    if extension:
        require(extension["panels"].keys() == replay.EXTENSION.keys(), "incomplete extension")
    if holdout:
        require(holdout["panels"].keys() == replay.HOLDOUT.keys()
                and covers(limits.HOLDOUT, holdout["candidate"]),
                "incomplete holdout")
    if arithmetic:
        require(arithmetic["panels"].keys() == replay.ARITHMETIC.keys()
                and covers(limits.ARITHMETIC, arithmetic["candidate"]),
                "incomplete arithmetic")
    recent = ((limits.SEQUENCES, sequences, worker_sequences),
              (limits.SUSTAINED, sustained, worker_sustained),
              (limits.COMPLEXITY, complexity, worker_complexity),
              (limits.THRESHOLDS, thresholds, worker_thresholds),
              (limits.AFFINE, affine, worker_affine),
              (limits.ACCESS, access, worker_access),
              (limits.TRANSFERS, transfers, worker_transfers),
              (limits.ARRAYS, arrays, worker_arrays),
              (limits.RECORDS, records, worker_records),
              (limits.ROUTES, routes, worker_routes),
              (limits.QUERIES, queries, worker_queries),
              (limits.LINEAGE, lineage, worker_lineage),
              (limits.STRINGS, strings, worker_strings),
              (limits.SEARCHES, searches, worker_searches),
              (limits.WORKLOADS, workloads, worker_workloads),
              (limits.SCANS, scans, worker_scans),
              (limits.STRUCTURES, structures, worker_structures),
              (limits.GRIDS, grids, worker_grids),
              (limits.CHALLENGES, challenges, worker_challenges),
              (limits.ARRANGEMENTS, arrangements, worker_arrangements),
              (limits.DENSITY, density, worker_density))
    for batch, direct, _ in recent:
        if direct is not None:
            require(direct["panels"].keys() == batch.studies.keys()
                    and covers(batch, direct["candidate"]), "incomplete " + batch.prefix)
    for batch, direct, via_worker in ((limits.TRANSFER, transfer, worker), (limits.EXTENSION, extension, worker_extra),
                                      (limits.HOLDOUT, holdout, worker_holdout),
                                      (limits.ARITHMETIC, arithmetic, worker_arithmetic), *recent):
        if via_worker:
            # Some byte-oriented programs have no UTF-8 worker inputs.
            expected = {spec["problem"] for spec in limits.registered(batch)}
            require(direct and via_worker["panels"].keys() == expected <= direct["panels"].keys(),
                    "incomplete worker panels")
    suites = dict(worker_arithmetic=worker_arithmetic, arithmetic=arithmetic,
                  worker_holdout=worker_holdout, holdout=holdout, worker=worker, worker_extra=worker_extra,
                  transfer=transfer, extension=extension, development=development)
    data = dict(candidate=transfer["candidate"], cpus=replay.trial.CPUS, limits=limits.limits.LIMITS,
                worker_limits={})
    for batch, direct, via_worker in recent:
        key = "worker_" + batch.prefix
        suites[batch.prefix], suites[key] = direct, via_worker
        if batch.deadlines != data["limits"]:
            data["worker_limits"][key] = batch.deadlines
    for name, study in suites.items():
        if study is not None:
            require(study["candidate"] == data["candidate"], "different client")
            deadlines = data["worker_limits"].get(name, data["limits"])
            data[name] = compact(study["panels"], deadlines)
    return render(data)


def render(data):
    template = (replay.model.HERE / "trial_view.html").read_text(encoding="utf-8")
    marker = "__TRIAL_JSON__"
    require(template.count(marker) == 1, "invalid trial template")
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    warning = "실험용 계측기 결과이며 실제 채점에는 쓰지 않습니다."
    unseen_source = history_source = ""
    if data.get("sparse"):
        require(data.get("installed") and data.get("candidate") == replay.model.R1_CLIENT
                and not data.get("dispatch") and not data.get("rows"), "different sparse clock installation")
        labels = dict(title="워커 CPU 시간 환산식 비교", base="기존 환산식", plus="후보 환산식",
                      metric="후보 환산식", client="v15r1 설치본",
                      intro="같은 계측값으로 계산한 두 CPU 시간과 실제 채점 프로그램의 실행 시간을 비교합니다.",
                      note="후보 환산식은 주소를 드물게 관측했을 때 메모리 접근 비용을 보정합니다. "
                           "두 식 모두 기존 55문제로 계수를 정했고 보정 자료에도 전체 계수를 적용했습니다. "
                           "사전 등록한 3문제는 두 식을 확정한 뒤 실행했습니다.")
        unseen_source = "계측과 네이티브 실행에 같은 v15r1 워커를 사용했습니다."
        history_source = "v15r1 설치본으로 계측하고 이전 워커의 네이티브 실행과 비교했습니다."
    elif data.get("rows"):
        from . import trial_rows
        require(data.get("control") == trial_rows.CLIENTS["base"] and data.get("candidate") == trial_rows.CLIENTS["plus"]
                and not data.get("installed") and not data.get("dispatch"), "different row clients")
        labels = dict(title="행 번호 복사 추적과 CPU 시간", base="복사 추적 전", plus="복사 추적 후",
                      metric="복사 추적 후", client="복사 추적 후",
                      intro="두 계측기의 첫 측정값에 같은 워커 환산식을 적용했습니다.",
                      note="행 번호를 다른 레지스터로 복사하는 경로를 추적했을 때의 차이입니다. "
                           "55문제의 기존 자료로 환산식을 정하고 밀도 2문제와 새 3문제에는 그대로 적용했습니다.")
        unseen_source = "직접 계측한 두 추정치를 v15r1 워커의 네이티브 실행과 비교했습니다."
        history_source = "직접 계측한 두 추정치를 이전 워커의 네이티브 실행과 비교했습니다."
    elif data.get("dispatch") or data.get("installed"):
        labels = dict(base="Milan 원본", plus="워커 환산", metric="워커 환산",
                      intro="첫 계측값 하나로 Milan 원본과 워커 환산 시간을 구했습니다.")
        if data.get("installed"):
            warning = "설치본의 시간 추정치는 검증용이며 실제 채점에는 쓰지 않습니다."
            note = "워커 환산식은 기존 55문제의 Writeback 자료로 보정했습니다. 새 3문제는 보정에서 제외했습니다. "
            if data["candidate"] == replay.model.R1_CLIENT:
                client = "v15r1 설치본"
                unseen_source = "같은 v15r1 워커에서 계측값과 네이티브 실행 결과를 수집했습니다."
                history_source = "v15r1 추정치를 이전 워커의 네이티브 CPU 시간과 판정에 대조했습니다."
                note += "모든 문제를 v15r1 설치본으로 계측하고 같은 v15 가격표를 적용했습니다."
            else:
                require(data["candidate"] == replay.model.NEW_CLIENT, "different installed client")
                client = "v15 설치본"
                unseen_source = "Aonohako #342 워커의 v15 설치본으로 계측했습니다."
                history_source = "기존 워커의 v15 설치본으로 계측했습니다."
                note += "새 3문제는 Aonohako #342 워커에서, 기존 55문제는 이전 워커에서 같은 v15 설치본으로 계측했습니다."
            labels.update(title=f"Aonohako 워커의 {client}과 CPU 시간", client=client, note=note)
        else:
            labels.update(title="Dispatch 한 번과 워커 CPU 시간", client="Dispatch",
                          note="워커 환산식은 기존 55문제의 Writeback 자료로 보정했습니다. 새 3문제와 밀도 2문제는 보정에서 제외했습니다. "
                               "모든 문제에서 같은 Dispatch 계측기와 v15 가격표를 사용했습니다.")
    else:
        labels = dict(title="CPU 한 번과 Durante 한 번", base="기존 v15", plus="후보", metric="Durante 후보", client="후보",
                      intro="동일한 실행 파일과 입력을 두 코어에서 비교했습니다.",
                      note="각 차수의 새 문제는 그 차수의 계측기 후보를 고정한 뒤에 측정했습니다. 워커는 입력을 변환 없이 전달할 수 있는 경우만 포함합니다. "
                           "일반 실행은 C 실행기로 자식 프로세스의 CPU 시간을 쟀습니다. 워커와 일반 실행에 짝지은 계측값은 같습니다. "
                           "기존 v15와 후보 모두 같은 v15 가격표를 씁니다.")
    page = Template(template).substitute(labels, warning=warning, unseen_source=unseen_source, history_source=history_source)
    return page.replace(marker, payload.replace("<", r"\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="write a new standalone HTML file")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dispatch", action="store_true", help="compare Milan and worker clocks from one Dispatch run")
    group.add_argument("--rows", action="store_true", help="compare both direct row clients on one worker clock")
    group.add_argument("--row-history", action="store_true", help="compare row sampling changes and repeated deadlines")
    group.add_argument("--installed", action="store_true", help="compare both clocks from one installed v15 worker report")
    group.add_argument("--v15r1", action="store_true", help="compare both clocks from one installed v15r1 worker report")
    group.add_argument("--sparse", action="store_true", help="compare frozen clocks on prospective and prior v15r1 inputs")
    group.add_argument("--phase", action="store_true", help="use the memory client and its five new problems")
    group.add_argument("--arithmetic", action="store_true", help="include the two new arithmetic problems")
    group.add_argument("--feedback", action="store_true", help="include the longer worker runs")
    group.add_argument("--rotation", action="store_true", help="include the long integer recurrence")
    group.add_argument("--traffic", action="store_true", help="include output, visits and initialization")
    group.add_argument("--depth", action="store_true", help="include independent circuits and departure queries")
    group.add_argument("--writeback", action="store_true", help="include guarded and computed memory updates")
    group.add_argument("--branches", action="store_true", help="include the six new solver pairs")
    group.add_argument("--address", action="store_true", help="include merge queues and rectangle scans")
    group.add_argument("--layout", action="store_true", help="include image filters and ticket queries")
    group.add_argument("--traversal", action="store_true", help="include graphs, text, subset sums and matrices")
    group.add_argument("--recurrence", action="store_true", help="include edit distance and increasing subsequences")
    group.add_argument("--resident", action="store_true", help="include direct and lifted ancestor queries")
    group.add_argument("--cursors", action="store_true", help="include shared histories and prefix counts")
    group.add_argument("--overlap", action="store_true", help="include record comparisons and caching")
    group.add_argument("--footprint", action="store_true", help="include repeated clearing and integer sorting")
    args = parser.parse_args()
    choice = {key: value for key, value in vars(args).items() if key != "output" and value}
    if args.dispatch:
        text = dispatch_html()
    elif args.rows:
        text = rows_html()
    elif args.row_history:
        from . import row_view
        text = row_view.html()
    elif args.sparse:
        text = sparse_html()
    elif args.installed or args.v15r1:
        text = installed_html(v15r1=args.v15r1)
    else:
        text = html(**(phase_studies(**choice) if choice else studies()))
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(text)


if __name__ == "__main__":
    main()
